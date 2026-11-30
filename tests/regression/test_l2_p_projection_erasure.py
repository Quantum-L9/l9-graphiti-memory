# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l2_p_projection_erasure.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-24

"""Layer 2 lane P: projection erasure integrity (ADR-074 amendment 2026-11-24).

P-01 a copy delivered while its record left ACTIVE is an obligation, never an
orphan; P-02 one aggregate is never claimed by two claimers at once; P-03 an
episode that is not ingested yet is a pending removal, never a dead or a
reported erasure. Every case runs on the in-memory, SQLite and PostgreSQL
stores; each fails at 12effc6 and passes at the fix.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import GraphitiProjection
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    DeletionRequest,
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    OutboxStatus,
    Provenance,
)
from l9_graphite_memory.ports import RecordStore
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.outbox_worker import OutboxWorker
from tests.conftest import STORE_BACKENDS, make_postgres_store, make_store, run_concurrently

NAMESPACE = "repo-a"
WRITER = MemoryPrincipal(
    principal_id="writer",
    tenant_id="tenant-a",
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)
ADMIN = MemoryPrincipal(
    principal_id="admin",
    tenant_id="tenant-a",
    read_namespaces=("*",),
    write_namespaces=("*",),
    promote_namespaces=("*",),
    maintain_namespaces=("*",),
    is_admin=True,
)
TOOLS = ["add_memory", "get_episodes", "delete_episode", "search_memory_facts", "search_nodes"]


class Clock:
    def __init__(self) -> None:
        self.current = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float = 3_600) -> None:
        self.current += timedelta(seconds=seconds)


class QueuedGraphiti:
    """Graphiti as the official MCP server behaves: writes are only queued.

    ``add_memory`` answers with the queued-success text and no uuid, so the
    projection locates the episode by name (ADR-091). An episode becomes
    visible to ``get_episodes`` only after ``hidden_listings`` listings of its
    group, modelling asynchronous ingestion.
    """

    name = "queued-graphiti"

    def __init__(self, *, hidden_listings: int = 0) -> None:
        self.hidden_listings = hidden_listings
        self.episodes: dict[str, dict[str, Any]] = {}
        self.listings = 0
        self.deleted: list[str] = []
        self.listing_error: str | None = None
        self.on_write: Any = None

    def health(self) -> dict[str, Any]:
        return {"healthy": True}

    def list_tools(self) -> list[str]:
        return list(TOOLS)

    def write(self, body: str, group_id: str, kind: str = "observation", **kwargs: Any) -> Any:
        name = str(kwargs["name"])
        uuid = str(uuid4())
        self.episodes[uuid] = {"uuid": uuid, "name": name, "group_id": group_id}
        if self.on_write is not None:
            hook, self.on_write = self.on_write, None
            hook()
        return {"message": f"Episode '{name}' queued for processing in group '{group_id}'"}

    def search(self, query: str, group_id: str, limit: int = 10) -> list[dict[str, Any]]:
        return []

    def held(self, record_id: UUID) -> list[str]:
        return [u for u, e in self.episodes.items() if e["name"] == f"memory:{record_id}"]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = arguments or {}
        if name == "get_episodes":
            if self.listing_error is not None:
                return {"error": self.listing_error}
            self.listings += 1
            if self.listings <= self.hidden_listings:
                return {"episodes": []}
            groups = set(arguments["group_ids"])
            return {"episodes": [e for e in self.episodes.values() if e["group_id"] in groups]}
        if name == "delete_episode":
            uuid = str(arguments["uuid"])
            self.episodes.pop(uuid, None)
            self.deleted.append(uuid)
            return {"message": "deleted"}
        if name in {"search_memory_facts", "search_nodes"}:
            return {"facts": [], "nodes": []}
        raise KeyError(name)


class Stack:
    def __init__(
        self, store: RecordStore, transport: QueuedGraphiti, *, max_attempts: int = 3
    ) -> None:
        self.store = store
        self.transport = transport
        self.clock = Clock()
        projection = GraphitiProjection(transport)
        self.service = MemoryService(store, projection, clock=self.clock)
        self.service.initialize()
        self.worker = OutboxWorker(
            store,
            projection,
            MemorySettings(outbox_max_attempts=max_attempts),
            clock=self.clock,
            worker_id="l2-p",
            service=self.service,
        )

    def write(self, content: str = "falcon migration plan") -> UUID:
        receipt = self.service.write(
            WRITER,
            MemoryWriteRequest(
                namespace=NAMESPACE, content=content, provenance=Provenance(source="l2-p")
            ),
        )
        assert receipt.record_id is not None
        return receipt.record_id

    def delete(self, record_id: UUID) -> None:
        self.service.delete(
            ADMIN,
            DeletionRequest(
                record_id=record_id, reason="subject request", verification_reference="r"
            ),
        )

    def run(self) -> dict[str, int]:
        result = self.worker.run_once()
        self.clock.advance()
        return result

    def state(self, record_id: UUID) -> MemoryState:
        record = self.store.get_record(record_id)
        assert record is not None
        return record.state


@pytest.fixture(params=STORE_BACKENDS)
def store(request: pytest.FixtureRequest, tmp_path: Path):
    built = make_store(request.param, tmp_path)
    built.initialize()
    yield built
    close = getattr(built, "close", None)
    if close is not None:
        close()


# --- P-01 -------------------------------------------------------------------


def test_l2_p01_delete_during_project_leaves_no_orphan(store: RecordStore) -> None:
    """Delete lands while the provider queues the copy; ingestion lags 4 listings."""

    stack = Stack(store, QueuedGraphiti(hidden_listings=4))
    record_id = stack.write()
    stack.transport.on_write = lambda: stack.delete(record_id)

    stack.run()  # project: queued copy, record already DELETION_PENDING
    assert stack.transport.held(record_id), "the provider accepted the queued copy"
    assert stack.state(record_id) is MemoryState.DELETION_PENDING
    assert stack.store.get_projection_link(record_id, "graphiti") is not None

    pending_runs = 0
    for _ in range(12):
        if not stack.transport.held(record_id):
            break
        # While the provider still holds the copy, the deletion is not
        # complete and the copy is still owed its removal.
        assert stack.state(record_id) is MemoryState.DELETION_PENDING
        assert stack.store.get_projection_link(record_id, "graphiti") is not None
        stack.run()
        pending_runs += 1
    assert pending_runs >= 2, "ingestion lag was exercised"
    for _ in range(4):
        stack.run()
    assert stack.transport.held(record_id) == []
    assert len(stack.transport.deleted) == 1
    assert stack.store.get_projection_link(record_id, "graphiti") is None
    assert stack.state(record_id) is MemoryState.DELETED
    assert stack.store.outbox_backlog() == 0


def test_l2_p01_archive_during_project_withdraws_the_queued_copy(store: RecordStore) -> None:
    stack = Stack(store, QueuedGraphiti(hidden_listings=2))
    record_id = stack.write()
    stack.transport.on_write = lambda: stack.service.transition_lifecycle(
        ADMIN,
        NAMESPACE,
        record_ids=(record_id,),
        new_state=MemoryState.ARCHIVED,
        reason="stale",
    )
    stack.run()
    assert stack.state(record_id) is MemoryState.ARCHIVED
    assert stack.transport.held(record_id), "the queued copy is not listed yet"
    assert stack.store.get_projection_link(record_id, "graphiti") is not None
    for _ in range(8):
        stack.run()
    assert stack.transport.held(record_id) == []
    assert len(stack.transport.deleted) == 1
    assert stack.store.get_projection_link(record_id, "graphiti") is None
    assert stack.store.outbox_backlog() == 0


# --- P-02 -------------------------------------------------------------------


def _project_and_erase_queued(store: RecordStore) -> tuple[Stack, UUID]:
    stack = Stack(store, QueuedGraphiti())
    record_id = stack.write()
    stack.delete(record_id)  # project and erase events, both PENDING
    return stack, record_id


def test_l2_p02_second_claimer_never_takes_a_busy_aggregate(store: RecordStore) -> None:
    stack, record_id = _project_and_erase_queued(store)
    now = stack.clock.now()
    first = store.claim_outbox(limit=1, now=now, lease_seconds=300, lease_owner="worker-a")
    assert [event.event_type for event in first] == ["memory.record.project"]
    second = store.claim_outbox(limit=10, now=now, lease_seconds=300, lease_owner="worker-b")
    assert second == [], "the erase must wait for the in-flight project event"

    store.update_outbox(
        first[0].event_id,
        status=OutboxStatus.DELIVERED,
        attempts=1,
        next_attempt_at=now,
        last_error=None,
        delivered_at=now,
        lease_id=first[0].lease_id,
    )
    third = store.claim_outbox(limit=10, now=now, lease_seconds=300, lease_owner="worker-b")
    assert [event.event_type for event in third] == ["memory.record.erase"]
    assert all(event.aggregate_id == record_id for event in third)


def test_l2_p02_expired_lease_frees_the_aggregate(store: RecordStore) -> None:
    stack, _record_id = _project_and_erase_queued(store)
    now = stack.clock.now()
    store.claim_outbox(limit=1, now=now, lease_seconds=60, lease_owner="worker-a")
    later = now + timedelta(seconds=61)
    recovered = store.claim_outbox(limit=10, now=later, lease_seconds=60, lease_owner="worker-b")
    assert sorted(event.event_type for event in recovered) == [
        "memory.record.erase",
        "memory.record.project",
    ]


def test_l2_p02_one_claimer_may_take_both_events_in_order(store: RecordStore) -> None:
    stack, _record_id = _project_and_erase_queued(store)
    claimed = store.claim_outbox(
        limit=10, now=stack.clock.now(), lease_seconds=300, lease_owner="worker-a"
    )
    assert [event.event_type for event in claimed] == [
        "memory.record.project",
        "memory.record.erase",
    ]


@pytest.mark.parametrize("backend", ("sqlite", "postgres"))
def test_l2_p02_concurrent_claimers_never_split_an_aggregate(tmp_path: Path, backend: str) -> None:
    """Two store clients claim one event each at the same instant, many times."""

    if backend == "postgres":
        schema = f"l9_test_{uuid4().hex}"
        first = make_postgres_store(schema)
        second = make_postgres_store(schema)
    else:
        from l9_graphite_memory.adapters import SQLiteRecordStore

        first = SQLiteRecordStore(tmp_path / "shared.sqlite3")
        second = SQLiteRecordStore(tmp_path / "shared.sqlite3")
    try:
        first.initialize()
        second.initialize()
        stack = Stack(first, QueuedGraphiti())
        aggregates = []
        for index in range(12):
            record_id = stack.write(f"falcon plan {index}")
            stack.delete(record_id)
            aggregates.append(record_id)
        now = stack.clock.now()
        owners: dict[UUID, set[str]] = {}
        lock = threading.Lock()
        for _ in range(len(aggregates) * 2):

            def claim(client: RecordStore, owner: str) -> int:
                events = client.claim_outbox(limit=1, now=now, lease_seconds=300, lease_owner=owner)
                with lock:
                    for event in events:
                        owners.setdefault(event.aggregate_id, set()).add(owner)
                return len(events)

            run_concurrently(
                [lambda: claim(first, "worker-a"), lambda: claim(second, "worker-b")],
                timeout=30,
            )
        split = {aggregate: who for aggregate, who in owners.items() if len(who) > 1}
        assert split == {}, f"aggregates claimed by two workers at once: {split}"
        assert set(owners) == set(aggregates)
    finally:
        second.close()
        first.close()


# --- P-03 -------------------------------------------------------------------


def _deleted_with_link(store: RecordStore, *, hidden_listings: int) -> tuple[Stack, UUID]:
    transport = QueuedGraphiti()
    stack = Stack(store, transport, max_attempts=3)
    record_id = stack.write()
    stack.run()  # project: link installed on a queued (name-located) copy
    assert stack.store.get_projection_link(record_id, "graphiti") is not None
    transport.listings = 0
    transport.hidden_listings = hidden_listings
    stack.delete(record_id)
    return stack, record_id


def test_l2_p03_pending_ingest_outlives_max_attempts_and_erases_once(store: RecordStore) -> None:
    stack, record_id = _deleted_with_link(store, hidden_listings=7)
    for _ in range(7):
        result = stack.run()
        assert result["dead"] == 0, "a not-yet-ingested episode must never dead-letter"
        assert stack.state(record_id) is MemoryState.DELETION_PENDING
        assert stack.store.get_projection_link(record_id, "graphiti") is not None
    assert stack.store.outbox_backlog() == 1
    stack.run()
    assert stack.transport.held(record_id) == []
    assert len(stack.transport.deleted) == 1
    assert stack.state(record_id) is MemoryState.DELETED
    for _ in range(3):
        stack.run()
    assert len(stack.transport.deleted) == 1, "the episode is deleted exactly once"


def test_l2_p03_missing_episode_before_max_attempts_stays_a_retry(store: RecordStore) -> None:
    stack, record_id = _deleted_with_link(store, hidden_listings=1)
    result = stack.run()
    assert (result["retried"], result["dead"], result["delivered"]) == (1, 0, 0)
    assert stack.state(record_id) is MemoryState.DELETION_PENDING


def test_l2_p03_truncated_listing_never_reports_erased(store: RecordStore) -> None:
    stack, record_id = _deleted_with_link(store, hidden_listings=0)
    group = next(iter(stack.transport.episodes.values()))["group_id"]
    for index in range(1_000):
        uuid = f"filler-{index}"
        stack.transport.episodes[uuid] = {"uuid": uuid, "name": f"other:{index}", "group_id": group}
    outcomes = [stack.run() for _ in range(4)]
    assert sum(item["delivered"] for item in outcomes) == 0
    assert sum(item["dead"] for item in outcomes) == 1, "a truncated listing is a real failure"
    assert stack.transport.deleted == []
    assert stack.state(record_id) is MemoryState.DELETION_PENDING
    assert stack.store.get_projection_link(record_id, "graphiti") is not None


def test_l2_p03_provider_error_never_marks_delivered(store: RecordStore) -> None:
    stack, record_id = _deleted_with_link(store, hidden_listings=0)
    stack.transport.listing_error = "graph unavailable"
    outcomes = [stack.run() for _ in range(4)]
    assert sum(item["delivered"] for item in outcomes) == 0
    assert stack.state(record_id) is MemoryState.DELETION_PENDING
    assert stack.store.get_projection_link(record_id, "graphiti") is not None
    stack.transport.listing_error = None
    stack.run()
    assert stack.state(record_id) is MemoryState.DELETION_PENDING, "a dead erase is not erased"


def test_l2_p03_overdue_pending_ingest_warns_past_max_attempts(
    store: RecordStore, caplog: pytest.LogCaptureFixture
) -> None:
    stack, record_id = _deleted_with_link(store, hidden_listings=10**6)
    with caplog.at_level(logging.WARNING, logger="l9.memory.outbox"):
        warned_at: list[int] = []
        for attempt in range(1, 6):
            caplog.clear()
            result = stack.run()
            assert result["dead"] == 0
            overdue = [
                r for r in caplog.records if r.getMessage() == "projection_pending_ingest_overdue"
            ]
            if overdue:
                warned_at.append(attempt)
                fields = overdue[0].__dict__
                assert fields["record_id"] == str(record_id)
                assert fields["target_identity"] == "graphiti"
                assert fields["attempts"] == attempt
    # outbox_max_attempts is 3: no warning before it, one on every retry from it.
    assert warned_at == [3, 4, 5]
    assert stack.state(record_id) is MemoryState.DELETION_PENDING
    assert stack.store.get_projection_link(record_id, "graphiti") is not None


# --- P-01 under lease expiry (review finding on #193) -----------------------


def _expire_and_redeliver(stack: Stack, record_id: UUID) -> None:
    """While worker A is inside the provider call, its lease lapses and B finishes."""

    def race() -> None:
        stack.clock.advance(400)  # past the 300 s default lease
        stack.delete(record_id)
        other = OutboxWorker(
            stack.store,
            stack.worker.projections,
            MemorySettings(outbox_max_attempts=3),
            clock=stack.clock,
            worker_id="l2-p-b",
            service=stack.service,
        )
        for _ in range(3):
            other.run_once()
        # B redelivered the project event and completed the deletion: no
        # link was ever recorded, so B's erase had nothing to wait for.
        assert stack.state(record_id) is MemoryState.DELETED

    stack.transport.on_write = race


@pytest.mark.parametrize("hidden", [0, 10**6])
def test_l2_p01_expired_claimant_never_resurrects_a_link(
    store: RecordStore, caplog: pytest.LogCaptureFixture, hidden: int
) -> None:
    stack = Stack(store, QueuedGraphiti(hidden_listings=hidden))
    record_id = stack.write()
    _expire_and_redeliver(stack, record_id)
    with caplog.at_level(logging.ERROR, logger="l9.memory.outbox"):
        result = stack.worker.run_once()
    assert result["lease_lost"] == 1
    assert stack.state(record_id) is MemoryState.DELETED
    assert stack.store.get_projection_link(record_id, "graphiti") is None
    assert any(r.getMessage() == "projection_post_race_lease_expired" for r in caplog.records)
    if hidden == 0:
        # The expired claimant still removes the copy it delivered.
        assert stack.transport.held(record_id) == []
