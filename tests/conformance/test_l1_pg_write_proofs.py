# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/test_l1_pg_write_proofs.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-11-22

"""Layer-1 write guarantees, proven on the shared PostgreSQL backend.

Invariant 3 (canonical persistence is atomic and evidence-bearing) and ADR-008
(an explicit idempotency key names one operation) had no PostgreSQL proof of
the paths that matter under concurrency and failure. Every case drives the
production write path, ``MemoryService``, against a real PostgreSQL schema, and
reads the resulting state back with SQL so that nothing in the service can
mask what the store actually holds:

(a) a commit that fails partway leaves no record, receipt, status or outbox row;
(b) two independent clients racing one explicit key admit exactly one record;
(c) a retry of a committed explicit-key write is DUPLICATE and changes nothing
    but the evidence ledger;
(d) every committed row survives closing and reopening the store.
"""

from __future__ import annotations

import threading
import uuid
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.errors import StoreError
from l9_graphite_memory.ports import ProjectionHit
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store, run_concurrently

# Every table a canonical write touches. A partial commit would leave a row in
# at least one of them.
_WRITE_TABLES = (
    "memory_records",
    "operation_receipts",
    "memory_status_events",
    "outbox_events",
    "memory_source_selectors",
)


class _DeliveringProjection:
    """A projection target that delivers, so writes enqueue outbox events."""

    name = "l1-proof-projection"

    def health(self) -> dict[str, Any]:
        return {"healthy": True}

    def project(self, record) -> dict[str, Any]:
        return {"projected": True, "locator": f"episode-{record.record_id}"}

    def search(
        self, query: str, namespaces: tuple[str, ...], *, limit: int, tenant_id: str
    ) -> list[ProjectionHit]:
        return []


@pytest.fixture
def writer() -> MemoryPrincipal:
    # MAINTAIN as well as WRITE: superseding a record is a maintenance act
    # (operator decision F06, 2026-11-22), and these cases supersede.
    return MemoryPrincipal(
        principal_id="l1-proof",
        tenant_id="tenant-a",
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
        maintain_namespaces=("repo-a",),
    )


@pytest.fixture
def schema() -> str:
    return f"l9_l1_{uuid.uuid4().hex}"


@pytest.fixture
def clients(schema: str):
    """Independent store clients of one schema, closed after the case."""

    opened: list[Any] = []

    def open_client():
        store = make_postgres_store(schema)
        opened.append(store)
        return store

    yield open_client
    for store in opened:
        store.close()


def _service(store) -> MemoryService:
    service = MemoryService(store, _DeliveringProjection())
    service.initialize()
    return service


def _request(
    content: str,
    *,
    idempotency_key: str | None = None,
    supersedes: tuple[UUID, ...] = (),
) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace="repo-a",
        memory_class=MemoryClass.SEMANTIC,
        content=content,
        provenance=Provenance(source="l1-pg-proof"),
        evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="l1 proof"),),
        idempotency_key=idempotency_key,
        supersedes=supersedes,
    )


def _counts(store) -> dict[str, int]:
    counts: dict[str, int] = {}
    from psycopg2 import sql

    with store._cursor() as cursor:
        for table in _WRITE_TABLES:
            count_rows = sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))
            cursor.execute(count_rows)
            counts[table] = int(cursor.fetchone()["n"])
    return counts


def _ids(store, table: str, column: str) -> set[str]:
    from psycopg2 import sql

    select_ids = sql.SQL("SELECT {} AS id FROM {}").format(
        sql.Identifier(column), sql.Identifier(table)
    )
    with store._cursor() as cursor:
        cursor.execute(select_ids)
        return {str(row["id"]) for row in cursor.fetchall()}


def _receipt_statuses(store) -> list[str]:
    with store._cursor() as cursor:
        cursor.execute("SELECT status FROM operation_receipts ORDER BY created_at")
        return [str(row["status"]) for row in cursor.fetchall()]


# -- (a) atomic rollback --------------------------------------------------------


def test_commit_failing_partway_leaves_no_partial_state(
    clients, writer: MemoryPrincipal, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A supersession whose expected prior state moved commits nothing at all.

    The service reads the prior record (ACTIVE), and a rival agent on a second
    client supersedes it before the service commits. The losing commit inserts
    its record, receipt and the new record's status event, then reaches the
    prior record's status event, whose expected previous state no longer holds.
    That failure must roll back every row the commit had already written.
    """

    store = clients()
    service = _service(store)
    rival = _service(clients())
    prior = service.write(writer, _request("prior truth"))
    assert prior.status is WriteStatus.ADMITTED

    # The service reads the prior through the tenant-scoped read (F13).
    read_prior = store.get_record_for_tenant
    raced: dict[str, Any] = {}

    def read_then_race(tenant_id: str, record_id: UUID):
        seen = read_prior(tenant_id, record_id)
        if record_id == prior.record_id and not raced:
            raced["receipt"] = rival.write(
                writer, _request("rival successor", supersedes=(prior.record_id,))
            )
            raced["counts"] = _counts(store)
        return seen

    monkeypatch.setattr(store, "get_record_for_tenant", read_then_race)
    with pytest.raises(StoreError, match="status transition expected active but found superseded"):
        service.write(writer, _request("losing successor", supersedes=(prior.record_id,)))
    monkeypatch.undo()

    # The rival's commit is the only change since the race; the loser left
    # no row in any table a write touches.
    assert raced["receipt"].status is WriteStatus.SUPERSEDED
    assert _counts(store) == raced["counts"]
    with store._cursor() as cursor:
        cursor.execute(
            "SELECT count(*) AS n FROM memory_records WHERE content = %s", ("losing successor",)
        )
        assert cursor.fetchone()["n"] == 0
    superseded = store.get_record(prior.record_id)
    assert superseded is not None
    assert superseded.state is MemoryState.SUPERSEDED
    successor = store.get_record(raced["receipt"].record_id)
    assert successor is not None
    assert successor.state is MemoryState.ACTIVE


# -- (b) IdempotencyConflict reconciliation ------------------------------------


def test_concurrent_clients_racing_one_explicit_key_admit_one_record(
    clients, writer: MemoryPrincipal, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both lookups miss, both commit; the unique index decides, both see it.

    Each service's duplicate lookup is held until both have run, so both are
    guaranteed to miss and both reach ``commit_write``. The loser's insert
    blocks on the winner's uncommitted key, then fails the unique constraint;
    the service reconciles that ``IdempotencyConflict`` into a DUPLICATE
    receipt naming the winner's record.
    """

    stores = [clients(), clients()]
    services = [_service(store) for store in stores]
    key = f"l1-race-{uuid.uuid4().hex}"
    both_looked = threading.Barrier(len(stores))
    first_lookups: list[object] = []
    lock = threading.Lock()

    for store in stores:
        lookup = store.find_by_idempotency
        held = threading.Event()

        def hold_first_lookup(*args, _lookup=lookup, _held=held):
            found = _lookup(*args)
            if not _held.is_set():
                _held.set()
                with lock:
                    first_lookups.append(found)
                both_looked.wait(30)
            return found

        monkeypatch.setattr(store, "find_by_idempotency", hold_first_lookup)

    receipts = run_concurrently(
        [
            lambda service=service: service.write(
                writer, _request("raced fact", idempotency_key=key)
            )
            for service in services
        ],
        timeout=60,
    )
    monkeypatch.undo()

    # The race was real: neither lookup saw the other's record.
    assert first_lookups == [None, None]
    assert sorted(receipt.status.value for receipt in receipts) == ["admitted", "duplicate"]
    record_ids = {receipt.record_id for receipt in receipts}
    assert len(record_ids) == 1
    (record_id,) = record_ids
    with stores[0]._cursor() as cursor:
        cursor.execute(
            "SELECT count(*) AS n FROM memory_records WHERE idempotency_key = %s", (key,)
        )
        assert cursor.fetchone()["n"] == 1
    # Both callers observe the one record, each through its own client.
    for service in services:
        observed = service.get(writer, record_id)
        assert observed is not None
        assert observed.content == "raced fact"
    assert _counts(stores[0])["memory_records"] == 1


# -- (c) lost-ack replay --------------------------------------------------------


def test_retry_after_a_lost_ack_is_duplicate_and_changes_no_state(
    clients, writer: MemoryPrincipal
) -> None:
    """A committed write whose acknowledgement was lost is retried safely.

    The caller cannot tell a lost acknowledgement from a failed write, so it
    retries the same operation -- here from a fresh client, as a restarted
    agent would. The retry must name the original record and add no record,
    status event, outbox event or selector. It does add one DUPLICATE receipt:
    canonical persistence is evidence-bearing (invariant 3), so the replay
    itself is recorded.
    """

    key = f"l1-replay-{uuid.uuid4().hex}"
    original = _service(clients()).write(writer, _request("acked once", idempotency_key=key))
    assert original.status is WriteStatus.ADMITTED

    retrying = clients()
    before = _counts(retrying)
    replay = _service(retrying).write(writer, _request("acked once", idempotency_key=key))
    after = _counts(retrying)

    assert replay.status is WriteStatus.DUPLICATE
    assert replay.record_id == original.record_id
    assert replay.outbox_event_ids == ()
    assert {table: after[table] - before[table] for table in _WRITE_TABLES} == {
        "memory_records": 0,
        "operation_receipts": 1,
        "memory_status_events": 0,
        "outbox_events": 0,
        "memory_source_selectors": 0,
    }
    assert _receipt_statuses(retrying) == ["admitted", "duplicate"]


# -- (d) durability -------------------------------------------------------------


def test_committed_state_survives_closing_and_reopening_the_store(
    schema: str, writer: MemoryPrincipal
) -> None:
    store = make_postgres_store(schema)
    try:
        service = _service(store)
        first = service.write(writer, _request("durable first", idempotency_key="l1-durable-1"))
        second = service.write(writer, _request("durable second"))
        successor = service.write(
            writer, _request("durable successor", supersedes=(first.record_id,))
        )
        receipts = [first, second, successor]
        assert [receipt.status for receipt in receipts] == [
            WriteStatus.ADMITTED,
            WriteStatus.ADMITTED,
            WriteStatus.SUPERSEDED,
        ]
        assert all(receipt.outbox_event_ids for receipt in receipts)
        counts = _counts(store)
        receipt_ids = _ids(store, "operation_receipts", "receipt_id")
        outbox_ids = _ids(store, "outbox_events", "event_id")
        status_ids = _ids(store, "memory_status_events", "event_id")
    finally:
        store.close()

    reopened = make_postgres_store(schema)
    try:
        # Startup initialization runs again over existing state and must not
        # disturb it.
        restarted = _service(reopened)
        assert _counts(reopened) == counts
        assert {str(receipt.receipt_id) for receipt in receipts} <= receipt_ids
        assert _ids(reopened, "operation_receipts", "receipt_id") == receipt_ids
        expected_outbox = {str(event_id) for r in receipts for event_id in r.outbox_event_ids}
        assert expected_outbox <= outbox_ids
        assert _ids(reopened, "outbox_events", "event_id") == outbox_ids
        assert _ids(reopened, "memory_status_events", "event_id") == status_ids

        states = {
            first.record_id: MemoryState.SUPERSEDED,
            second.record_id: MemoryState.ACTIVE,
            successor.record_id: MemoryState.ACTIVE,
        }
        for record_id, state in states.items():
            record = restarted.get(writer, record_id)
            assert record is not None
            assert record.state is state
        replay = restarted.write(writer, _request("durable first", idempotency_key="l1-durable-1"))
        assert replay.status is WriteStatus.DUPLICATE
        assert replay.record_id == first.record_id
    finally:
        reopened.close()
