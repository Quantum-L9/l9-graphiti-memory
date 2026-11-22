# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f09_f10_runtime_initialization.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""A2-L1-06 / F09 / F10: one effective initialization, and total cleanup.

``build_runtime`` receives an initialized store from ``build_store`` and then
calls ``MemoryService.initialize()``, which initializes the store again. That
second call re-ran every DDL statement, including ``ALTER TABLE outbox_events
ADD COLUMN IF NOT EXISTS``, which takes an ACCESS EXCLUSIVE lock on the
outbox a live worker is using (F09). If it raised, nothing was closed (F10).
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import runtime as runtime_module
from l9_graphite_memory.adapters import SQLiteRecordStore
from l9_graphite_memory.errors import StoreError
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store


def test_postgres_repeat_initialize_takes_no_outbox_lock() -> None:
    from l9_graphite_memory.adapters import PostgresRecordStore

    first = make_postgres_store()
    first.initialize()
    holder = first._connection()
    holder_cursor = holder.cursor()
    # A live outbox writer: ROW EXCLUSIVE conflicts with the ACCESS EXCLUSIVE
    # lock any ALTER TABLE takes, even ADD COLUMN IF NOT EXISTS.
    holder_cursor.execute("LOCK TABLE outbox_events IN ROW EXCLUSIVE MODE")
    second = PostgresRecordStore(first.dsn, statement_timeout_ms=2_000)
    outcome: list[BaseException | None] = []

    def initialize_again() -> None:
        try:
            second.initialize()
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001 - asserted below
            outcome.append(exc)

    worker = threading.Thread(target=initialize_again)
    worker.start()
    worker.join(timeout=30)
    try:
        assert outcome == [None], outcome
        assert second.health()["healthy"] is True
    finally:
        holder.rollback()
        holder_cursor.close()
        second.close()
        first.close()


def test_sqlite_repeat_initialize_runs_no_ddl(tmp_path: Path) -> None:
    store = SQLiteRecordStore(tmp_path / "repeat.sqlite3")
    store.initialize()
    statements: list[str] = []
    store._connection().set_trace_callback(statements.append)
    try:
        store.initialize()
        written = [
            item
            for item in statements
            if item.lstrip().upper().startswith(("CREATE", "ALTER", "DROP", "INSERT", "UPDATE"))
        ]
        assert written == []
    finally:
        store._connection().set_trace_callback(None)
        store.close()


class _ClosingProbe:
    def __init__(self) -> None:
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


class _ActiveProbe:
    def __init__(self) -> None:
        self.closed = 0

    async def close(self) -> None:
        self.closed += 1


class _CountingStore(SQLiteRecordStore):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        super().close()


def _compose(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, fail_at: str
) -> tuple[_CountingStore, _ClosingProbe, _ActiveProbe]:
    store = _CountingStore(tmp_path / "runtime.sqlite3")
    graph = _ClosingProbe()
    active = _ActiveProbe()

    def build_store(settings: Any) -> _CountingStore:
        store.initialize()
        return store

    def build_active_memory(settings: Any, **kwargs: Any) -> _ActiveProbe:
        if fail_at == "active_memory":
            raise RuntimeError("active memory composition failed")
        return active

    class FailingService(MemoryService):
        def initialize(self) -> None:
            if fail_at == "service_initialize":
                raise StoreError("second initialization failed")
            super().initialize()

    def build_graph_service(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("graph service composition failed")

    monkeypatch.setattr(runtime_module, "build_store", build_store)
    monkeypatch.setattr(runtime_module, "build_graph_intelligence", lambda settings: graph)
    monkeypatch.setattr(runtime_module, "build_active_memory", build_active_memory)
    monkeypatch.setattr(runtime_module, "MemoryService", FailingService)
    if fail_at == "graph_service":
        monkeypatch.setattr(runtime_module, "build_graph_service", build_graph_service)
    return store, graph, active


@pytest.mark.parametrize("fail_at", ("service_initialize", "graph_service"))
def test_build_runtime_failure_releases_every_opened_resource(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fail_at: str
) -> None:
    store, graph, active = _compose(monkeypatch, tmp_path, fail_at=fail_at)
    with pytest.raises((StoreError, RuntimeError)):
        runtime_module.build_runtime()
    assert store.close_calls == 1
    assert graph.closed == 1
    assert active.closed == 1


def test_build_runtime_failure_before_active_memory_releases_store_and_graph(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store, graph, active = _compose(monkeypatch, tmp_path, fail_at="active_memory")
    with pytest.raises(RuntimeError, match="active memory"):
        runtime_module.build_runtime()
    assert store.close_calls == 1
    assert graph.closed == 1
    assert active.closed == 0


def test_build_runtime_success_initializes_schema_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store, _graph, _active = _compose(monkeypatch, tmp_path, fail_at="none")
    statements: list[str] = []
    original = SQLiteRecordStore._connection

    def traced(self: SQLiteRecordStore) -> sqlite3.Connection:
        connection = original(self)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(SQLiteRecordStore, "_connection", traced)
    built = runtime_module.build_runtime()
    try:
        ddl = [item for item in statements if item.lstrip().upper().startswith(("CREATE", "ALTER"))]
        created = [item for item in ddl if "CREATE TABLE IF NOT EXISTS memory_records" in item]
        assert len(created) == 1, "schema DDL must run once across build_runtime"
        assert built.service.store is store
    finally:
        built.close()
