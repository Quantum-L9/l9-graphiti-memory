# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_a2_l1_05_outbox_lease_migration.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""A2-L1-05: a pre-lease outbox table must migrate, not abort initialization.

``idx_outbox_lease`` names ``lease_expires_at``; it used to be created before
the ``ADD COLUMN`` that introduces that column, so any database whose outbox
table predated leasing failed ``initialize()`` with
``column "lease_expires_at" does not exist`` (SQLite: ``no such column``).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    OutboxEvent,
    Provenance,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store

# The schema version recorded by a database old enough to predate the lease
# columns. Which exact release added leasing is not recoverable from this
# repository's shallow history; any version below the current one exercises
# the migration path, and 1 is the oldest the ledger can hold.
_PRE_LEASE_VERSION = 1


def _execute(store: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    if isinstance(store, SQLiteRecordStore):
        connection = sqlite3.connect(store.path)
        try:
            for statement, params in statements:
                connection.execute(statement.replace("%s", "?"), params)
            connection.commit()
        finally:
            connection.close()
        return
    connection = store._connection()
    with connection.cursor() as cursor:
        for statement, params in statements:
            cursor.execute(statement, params)
    connection.commit()


def _make(backend: str, tmp_path: Path) -> Any:
    if backend == "sqlite":
        return SQLiteRecordStore(tmp_path / "pre-lease.sqlite3")
    return make_postgres_store()


def _reopen(backend: str, store: Any) -> Any:
    if backend == "sqlite":
        return SQLiteRecordStore(store.path)
    from l9_graphite_memory.adapters import PostgresRecordStore

    return PostgresRecordStore(store.dsn)


@pytest.mark.parametrize("backend", ("sqlite", "postgres"))
def test_pre_lease_outbox_table_migrates_and_keeps_data(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    store = _make(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    receipt = service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.SEMANTIC,
            content="survives the lease migration",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    assert receipt.record_id is not None
    pending = OutboxEvent(
        event_id=uuid4(),
        event_type="memory.project",
        aggregate_id=receipt.record_id,
        namespace="repo-a",
        payload={},
    )
    now = datetime.now(timezone.utc)
    # Rewind the outbox to its pre-lease shape and the ledger to an old
    # version, then add one pending event in that shape.
    _execute(
        store,
        [
            ("DROP INDEX IF EXISTS idx_outbox_lease", ()),
            ("ALTER TABLE outbox_events DROP COLUMN lease_id", ()),
            ("ALTER TABLE outbox_events DROP COLUMN lease_owner", ()),
            ("ALTER TABLE outbox_events DROP COLUMN lease_expires_at", ()),
            ("DELETE FROM schema_migrations", ()),
            (
                "INSERT INTO schema_migrations(version, applied_at) VALUES (%s, %s)",
                (_PRE_LEASE_VERSION, now.isoformat()),
            ),
            (
                (
                    "INSERT INTO outbox_events(event_id, event_type, aggregate_id, namespace, "
                    "status, attempts, next_attempt_at, last_error, created_at, delivered_at, "
                    "event_json) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                ),
                (
                    str(pending.event_id),
                    pending.event_type,
                    str(pending.aggregate_id),
                    pending.namespace,
                    pending.status.value,
                    0,
                    now.isoformat(),
                    None,
                    now.isoformat(),
                    None,
                    pending.model_dump_json(),
                ),
            ),
        ],
    )
    store.close()

    migrated = _reopen(backend, store)
    try:
        migrated.initialize()
        migrated.initialize()  # idempotent on the migrated schema
        assert migrated.get_record(receipt.record_id).content == "survives the lease migration"
        assert migrated.outbox_backlog() == 1
    finally:
        migrated.close()

    reopened = _reopen(backend, store)
    try:
        reopened.initialize()
        assert reopened.get_record(receipt.record_id) is not None
        claimed = reopened.claim_outbox(limit=10, now=datetime.now(timezone.utc))
        assert [event.event_id for event in claimed] == [pending.event_id]
        assert claimed[0].lease_id is not None
    finally:
        reopened.close()


@pytest.mark.parametrize("backend", ("sqlite", "postgres"))
def test_fresh_schema_initializes(backend: str, tmp_path: Path) -> None:
    store = _make(backend, tmp_path)
    try:
        store.initialize()
        assert store.outbox_backlog() == 0
    finally:
        store.close()
