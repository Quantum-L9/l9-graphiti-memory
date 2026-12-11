# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_row_read_isolation.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.6
#   updated: 2026-12-08

"""Per-row read isolation (MEM-I8b, CTO answer MEM-Q15).

A stored row that ``SchemaRegistry.read_record`` refuses must not fail the whole
list, search window or snapshot read of its namespace, and must never be
dropped silently. The witnesses drive the SQLite store and, where
``L9_MEMORY_TEST_POSTGRES_DSN`` is set, the PostgreSQL store (the existing
shared-backend pattern; it skips loudly otherwise).

A refused row is made the way it exists in the wild: a valid record is written
through the service, then its stored ``record_json`` is replaced with a legacy
payload the upcaster refuses (no event time and no persisted timestamp,
ADR-029 amendment 2026-12-08). Every indexed column stays as written.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.admission.normalization import canonical_json, sha256_text
from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryPrincipal,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    OperationStatus,
    PhaseLockRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.contracts.listing import MemoryListRequest, RefusedRow
from l9_graphite_memory.ports.phase_lock import snapshot_digest
from l9_graphite_memory.ports.record_store import refused_rows
from l9_graphite_memory.retrieval.planner import REFUSED_ROWS_STORE_KEY
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store

NAMESPACE = "repo-a"
TENANT = "tenant-a"
GOOD = 3
PRINCIPAL = MemoryPrincipal(
    principal_id="writer",
    tenant_id=TENANT,
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)
#: A legacy v1 payload with no event time and no persisted timestamp: refused.
UNREADABLE = {"content": "an untimed legacy fact", "namespace": NAMESPACE}


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[str, Any]]:
    if request.param == "sqlite":
        store: Any = SQLiteRecordStore(tmp_path / "canonical.sqlite3")
    else:
        store = make_postgres_store()
    try:
        yield request.param, store
    finally:
        store.close()


def _replace_record_json(kind: str, store: Any, record_id: UUID, payload: dict[str, Any]) -> None:
    text = json.dumps(payload)
    if kind == "sqlite":
        connection = store._connection()
        connection.execute(
            "UPDATE memory_records SET record_json = ? WHERE record_id = ?", (text, str(record_id))
        )
        connection.commit()
    else:
        connection = store._connection()
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE memory_records SET record_json = %s WHERE record_id = %s",
                (text, str(record_id)),
            )
        connection.commit()


def _service(store: Any) -> MemoryService:
    service = MemoryService(store, NullProjection())
    service.initialize()
    return service


def _write(service: MemoryService, content: str) -> UUID:
    receipt = service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE, content=content, provenance=Provenance(source="isolation")
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED and receipt.record_id is not None
    return receipt.record_id


def _namespace_with_one_refused(kind: str, store: Any) -> tuple[MemoryService, list[UUID], UUID]:
    service = _service(store)
    good = [_write(service, f"the falcon release note number {index}") for index in range(GOOD)]
    # It holds the query term, so the store's lexical pre-filter keeps it a
    # candidate of the "falcon" search window (ADR-039 amendment 2026-12-11).
    refused = _write(service, "this falcon row will become unreadable")
    _replace_record_json(kind, store, refused, UNREADABLE)
    return service, good, refused


def _expected_refused(refused_id: UUID, payload: dict[str, Any]) -> RefusedRow:
    return RefusedRow.of(str(refused_id), json.dumps(payload))


# -- a refused row never fails the namespace read, and is never dropped -----


def test_list_records_returns_the_good_rows_and_reports_the_refusal(backend) -> None:
    kind, store = backend
    _, good, refused_id = _namespace_with_one_refused(kind, store)
    records = store.list_records(TENANT, NAMESPACE, limit=None)
    assert {record.record_id for record in records} == set(good)
    assert refused_rows(records) == (_expected_refused(refused_id, UNREADABLE),)


def test_list_page_returns_the_good_rows_and_reports_partial(backend) -> None:
    kind, store = backend
    service, good, refused_id = _namespace_with_one_refused(kind, store)
    receipt = service.list_page(PRINCIPAL, MemoryListRequest(namespaces=(NAMESPACE,), limit=50))
    assert {record.record_id for record in receipt.records} == set(good)
    assert receipt.status is OperationStatus.PARTIAL
    page = store.list_record_page(TENANT, (NAMESPACE,), states=(MemoryState.ACTIVE,), limit=50)
    assert page.refused == (_expected_refused(refused_id, UNREADABLE),)


def test_a_clean_list_page_stays_complete(backend) -> None:
    _, store = backend
    service = _service(store)
    _write(service, "a single readable fact")
    receipt = service.list_page(PRINCIPAL, MemoryListRequest(namespaces=(NAMESPACE,), limit=50))
    assert receipt.status is OperationStatus.COMPLETE


def test_the_search_window_returns_the_good_rows_and_reports_the_refusal(backend) -> None:
    kind, store = backend
    _, good, refused_id = _namespace_with_one_refused(kind, store)
    window = store.search_record_window(
        TENANT, MemorySearchRequest(query="falcon", namespaces=(NAMESPACE,)), (NAMESPACE,)
    )
    assert {record.record_id for record in window.records} == set(good)
    assert window.refused == (_expected_refused(refused_id, UNREADABLE),)


# -- the snapshot digest ------------------------------------------------------


def _pre_change_snapshot_digest(records: list[MemoryRecord]) -> str:
    """``ports.phase_lock.snapshot_digest`` exactly as it was before MEM-I8b."""

    return sha256_text(
        canonical_json(
            [
                {
                    "record_id": str(record.record_id),
                    "digest": record.normalized_digest,
                    "state": record.state.value,
                    "valid_from": record.temporal.valid_from,
                    "valid_to": record.temporal.valid_to,
                    "recorded_at": record.temporal.recorded_at,
                }
                for record in sorted(records, key=lambda item: str(item.record_id))
            ]
        )
    )


def test_the_digest_is_byte_identical_with_no_refused_rows(backend) -> None:
    _, store = backend
    service = _service(store)
    for index in range(GOOD):
        _write(service, f"a readable fact {index}")
    records = store.list_records(TENANT, NAMESPACE, states=(MemoryState.ACTIVE,), limit=None)
    assert refused_rows(records) == ()
    assert snapshot_digest(records) == _pre_change_snapshot_digest(list(records))
    assert snapshot_digest(records, ()) == _pre_change_snapshot_digest(list(records))
    report = service.conflicts(PRINCIPAL, NAMESPACE)
    assert report.snapshot_digest == _pre_change_snapshot_digest(list(records))


def test_the_digest_covers_the_refused_row_and_changes_with_it(backend) -> None:
    kind, store = backend
    service, _, refused_id = _namespace_with_one_refused(kind, store)
    before = service.conflicts(PRINCIPAL, NAMESPACE).snapshot_digest
    readable = store.list_records(TENANT, NAMESPACE, states=(MemoryState.ACTIVE,), limit=None)
    # The refused row is part of the digest: without it the value differs.
    assert before != _pre_change_snapshot_digest(list(readable))

    _replace_record_json(kind, store, refused_id, {**UNREADABLE, "content": "a different body"})
    after = service.conflicts(PRINCIPAL, NAMESPACE).snapshot_digest
    assert after != before


def test_a_governed_write_beside_an_unchanged_refused_row_is_not_namespace_moved(
    backend,
) -> None:
    kind, store = backend
    service, _, _ = _namespace_with_one_refused(kind, store)
    signature = "mem-i8b-governed-write"
    lock = service.phase_lock(
        PRINCIPAL, PhaseLockRequest(namespace=NAMESPACE, task_signature=signature)
    )
    assert lock.granted
    receipt = service.write_governed(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            content="a governed fact written beside a refused row",
            provenance=Provenance(source="isolation"),
        ),
        task_signature=signature,
    )
    assert receipt.status is WriteStatus.ADMITTED


def test_a_governed_write_after_the_refused_row_changed_is_refused(backend) -> None:
    kind, store = backend
    service, _, refused_id = _namespace_with_one_refused(kind, store)
    signature = "mem-i8b-governed-moved"
    lock = service.phase_lock(
        PRINCIPAL, PhaseLockRequest(namespace=NAMESPACE, task_signature=signature)
    )
    assert lock.granted
    _replace_record_json(kind, store, refused_id, {**UNREADABLE, "content": "changed underneath"})
    with pytest.raises(Exception, match="snapshot|phase-lock|changed"):
        service.write_governed(
            PRINCIPAL,
            MemoryWriteRequest(
                namespace=NAMESPACE,
                content="a governed fact after the namespace moved",
                provenance=Provenance(source="isolation"),
            ),
            task_signature=signature,
        )


# -- search and hydrate report the refusal through existing fields (MEM-Q20) --


def test_search_returns_the_good_rows_and_names_the_refused_id(backend) -> None:
    kind, store = backend
    service, good, refused_id = _namespace_with_one_refused(kind, store)
    receipt = service.search(
        PRINCIPAL, MemorySearchRequest(query="falcon", namespaces=(NAMESPACE,))
    )
    assert receipt.status is OperationStatus.PARTIAL
    assert {hit.record.record_id for hit in receipt.hits} == set(good)
    assert receipt.stores_failed[REFUSED_ROWS_STORE_KEY] == (
        f"1 unreadable stored row(s): {refused_id}"
    )
    assert store.name in receipt.stores_succeeded
    assert store.name not in receipt.stores_failed


def test_a_clean_search_stays_complete(backend) -> None:
    _, store = backend
    service = _service(store)
    _write(service, "a falcon fact that reads")
    receipt = service.search(
        PRINCIPAL, MemorySearchRequest(query="falcon", namespaces=(NAMESPACE,))
    )
    assert receipt.status is OperationStatus.COMPLETE
    assert REFUSED_ROWS_STORE_KEY not in receipt.stores_failed


def test_hydrate_is_partial_and_warns_about_the_refused_row(backend) -> None:
    kind, store = backend
    service, _, refused_id = _namespace_with_one_refused(kind, store)
    result = service.hydrate(PRINCIPAL, HydrationRequest(task="falcon", namespaces=(NAMESPACE,)))
    assert result.status is OperationStatus.PARTIAL
    assert f"canonical store: 1 unreadable stored row(s): {refused_id}" in result.warnings
