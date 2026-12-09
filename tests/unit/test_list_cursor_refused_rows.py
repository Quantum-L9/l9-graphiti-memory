"""``memory.list`` cursors advance past a refused row (MEM-I9 follow-on).

A page whose rows the schema registry refuses still yields a cursor for its
last scanned row, so a listing neither stalls on a fully-refused page nor
re-reads a trailing refused row. Without this, ``list_page`` minted the cursor
from the last *decoded* record, which is missing on a fully-refused page and
stalls one row short when the trailing row is refused.

The witnesses drive the SQLite store and, where ``L9_MEMORY_TEST_POSTGRES_DSN``
is set, the PostgreSQL store (the existing shared-backend pattern; it skips
loudly otherwise). The in-memory store holds only decoded records, so its case
pins that it sets the same scanned position from the last record of the page.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory.adapters import (
    InMemoryRecordStore,
    NullProjection,
    SQLiteRecordStore,
)
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.contracts.listing import (
    ListPosition,
    MemoryListRequest,
    encode_list_cursor,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store

NAMESPACE = "repo-a"
TENANT = "tenant-a"
PRINCIPAL = MemoryPrincipal(
    principal_id="lister",
    tenant_id=TENANT,
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)
#: A legacy v1 payload with no event time and no persisted timestamp: refused.
UNREADABLE = {"content": "an untimed legacy fact", "namespace": NAMESPACE}


class _SteppedClock:
    """A deterministic clock so every write lands a distinct ``recorded_at``."""

    def __init__(self) -> None:
        self._now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        now = self._now
        self._now += timedelta(seconds=1)
        return now


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[str, Any]]:
    if request.param == "sqlite":
        store: Any = SQLiteRecordStore(tmp_path / "cursor.sqlite3")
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
    service = MemoryService(store, NullProjection(), clock=_SteppedClock())
    service.initialize()
    return service


def _write(service: MemoryService, content: str) -> UUID:
    receipt = service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE, content=content, provenance=Provenance(source="cursor")
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED and receipt.record_id is not None
    return receipt.record_id


# -- a fully-refused page still advances -------------------------------------


def test_a_fully_refused_page_returns_a_cursor_and_the_next_page_reads_on(
    backend,
) -> None:
    kind, store = backend
    service = _service(store)
    refused_ids = [_write(service, f"refused row {index}") for index in range(2)]
    decodable = _write(service, "the readable third row")
    for refused_id in refused_ids:
        _replace_record_json(kind, store, refused_id, UNREADABLE)

    first = service.list_page(PRINCIPAL, MemoryListRequest(namespaces=(NAMESPACE,), limit=2))
    assert first.records == ()
    assert first.status is OperationStatus.PARTIAL
    assert first.next_cursor is not None

    second = service.list_page(
        PRINCIPAL,
        MemoryListRequest(namespaces=(NAMESPACE,), limit=2, cursor=first.next_cursor),
    )
    assert [record.record_id for record in second.records] == [decodable]
    assert second.status is OperationStatus.COMPLETE


def test_a_trailing_refused_row_is_not_repeated_on_the_next_page(backend) -> None:
    kind, store = backend
    service = _service(store)
    first_id = _write(service, "the readable first row")
    refused_id = _write(service, "the refused middle row")
    last_id = _write(service, "the readable last row")
    _replace_record_json(kind, store, refused_id, UNREADABLE)

    first = service.list_page(PRINCIPAL, MemoryListRequest(namespaces=(NAMESPACE,), limit=2))
    assert [record.record_id for record in first.records] == [first_id]
    assert first.status is OperationStatus.PARTIAL
    assert first.next_cursor is not None

    second = service.list_page(
        PRINCIPAL,
        MemoryListRequest(namespaces=(NAMESPACE,), limit=2, cursor=first.next_cursor),
    )
    # The refused middle row was the page's last scanned row, so the next page
    # resumes after it: the row is neither repeated nor silently re-scanned.
    assert [record.record_id for record in second.records] == [last_id]
    assert second.status is OperationStatus.COMPLETE


# -- no refused rows: the cursor is unchanged ---------------------------------


def test_no_refused_rows_mint_the_same_cursor_as_main(backend) -> None:
    _, store = backend
    service = _service(store)
    ids = [_write(service, f"clean row {index}") for index in range(3)]
    request = MemoryListRequest(namespaces=(NAMESPACE,), limit=2)

    first = service.list_page(PRINCIPAL, request)
    assert [record.record_id for record in first.records] == ids[:2]
    assert first.status is OperationStatus.COMPLETE
    expected = encode_list_cursor(
        ListPosition.of(first.records[-1]), filter_digest=request.filter_digest()
    )
    assert first.next_cursor == expected

    page = store.list_record_page(TENANT, (NAMESPACE,), states=(MemoryState.ACTIVE,), limit=2)
    assert page.scanned_position == ListPosition.of(page.records[-1])


# -- the in-memory store sets the scanned position too ------------------------


def test_the_in_memory_store_sets_the_scanned_position() -> None:
    store = InMemoryRecordStore()
    service = _service(store)
    ids = [_write(service, f"memory row {index}") for index in range(2)]

    page = store.list_record_page(TENANT, (NAMESPACE,), states=(MemoryState.ACTIVE,), limit=1)
    assert [record.record_id for record in page.records] == [ids[0]]
    assert page.has_more is True
    assert page.scanned_position == ListPosition.of(page.records[-1])
