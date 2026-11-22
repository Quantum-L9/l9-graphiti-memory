# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f03_schema_version.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""F03: initialize() must read the recorded schema version and refuse a newer one.

Before ADR-109 both SQL stores wrote their own version with ``ON CONFLICT DO
NOTHING`` / ``INSERT OR IGNORE`` and never read the ledger, so a version-9
release ran its DDL and backfills over a schema a version-10 release owned.
The column audit also found that PostgreSQL schemas older than 7 keep a
``phase_locks`` table without ``tenant_id``; SQLite already drops it.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.adapters import postgres_store as postgres_module
from l9_graphite_memory.adapters import sqlite_store as sqlite_module
from l9_graphite_memory.contracts import MemoryPrincipal, PhaseLockRequest
from l9_graphite_memory.errors import StoreError
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store


def _make(backend: str, tmp_path: Path) -> Any:
    if backend == "sqlite":
        return SQLiteRecordStore(tmp_path / "versioned.sqlite3")
    return make_postgres_store()


def _supported(backend: str) -> int:
    module = sqlite_module if backend == "sqlite" else postgres_module
    return int(module._SCHEMA_VERSION)


def _execute(store: Any, statement: str, params: tuple[Any, ...] = ()) -> list[Any]:
    if isinstance(store, SQLiteRecordStore):
        connection = sqlite3.connect(store.path)
        try:
            rows = connection.execute(statement.replace("%s", "?"), params).fetchall()
            connection.commit()
            return rows
        finally:
            connection.close()
    connection = store._connection()
    with connection.cursor() as cursor:
        cursor.execute(statement, params)
        rows = cursor.fetchall() if cursor.description else []
    connection.commit()
    return rows


def _table_count(store: Any) -> int:
    if isinstance(store, SQLiteRecordStore):
        return len(_execute(store, "SELECT name FROM sqlite_master WHERE type = 'table'"))
    return len(
        _execute(
            store,
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()",
        )
    )


@pytest.mark.parametrize("backend", ("sqlite", "postgres"))
def test_newer_recorded_schema_is_refused_before_any_ddl(backend: str, tmp_path: Path) -> None:
    store = _make(backend, tmp_path)
    newer = _supported(backend) + 1
    try:
        _execute(
            store,
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)",
        )
        _execute(
            store,
            "INSERT INTO schema_migrations(version, applied_at) VALUES (%s, %s)",
            (newer, datetime.now(timezone.utc).isoformat()),
        )
        with pytest.raises(StoreError, match=f"schema version {newer} is newer"):
            store.initialize()
        # Nothing was created or recorded by the refused release.
        assert _table_count(store) == 1
        versions = sorted(
            row[0] for row in _execute(store, "SELECT version FROM schema_migrations")
        )
        assert versions == [newer]
    finally:
        store.close()


@pytest.mark.parametrize("backend", ("sqlite", "postgres"))
def test_current_and_older_recorded_versions_initialize(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    store = _make(backend, tmp_path)
    try:
        store.initialize()
        store.initialize()
        _execute(store, "DELETE FROM schema_migrations")
        _execute(
            store,
            "INSERT INTO schema_migrations(version, applied_at) VALUES (%s, %s)",
            (_supported(backend) - 1, datetime.now(timezone.utc).isoformat()),
        )
        store.initialize()
        versions = sorted(
            row[0] for row in _execute(store, "SELECT version FROM schema_migrations")
        )
        assert versions == [_supported(backend) - 1, _supported(backend)]
    finally:
        store.close()


def test_postgres_pre_tenant_phase_lock_table_is_migrated(principal: MemoryPrincipal) -> None:
    """Schema < 7 phase_locks had no tenant_id; a lock must be grantable after upgrade."""

    store = make_postgres_store()
    try:
        _execute(
            store,
            """
            CREATE TABLE phase_locks (
                lock_id TEXT PRIMARY KEY,
                namespace TEXT NOT NULL,
                task_signature TEXT NOT NULL,
                granted BOOLEAN NOT NULL,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                receipt_json TEXT NOT NULL,
                UNIQUE(namespace, task_signature)
            )
            """,
        )
        service = MemoryService(store, NullProjection())
        service.initialize()
        columns = {
            row[0]
            for row in _execute(
                store,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'phase_locks'",
            )
        }
        assert "tenant_id" in columns
        receipt = service.phase_lock(
            principal, PhaseLockRequest(namespace="repo-a", task_signature="task-after-upgrade")
        )
        assert receipt.granted
    finally:
        store.close()
