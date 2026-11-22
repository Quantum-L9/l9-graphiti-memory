# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f09_f10_runtime_initialization.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""A2-L1-06 / F09 / F10: one initialization owner, and total cleanup.

``build_runtime`` received an initialized store from ``build_store`` and then
called ``MemoryService.initialize()``, which initialized the store again and
re-ran every DDL statement, including the outbox ``ALTER TABLE`` a live worker
contends with (F09). A failure after the store was acquired closed nothing, or
only the store (F10).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import runtime as runtime_module
from l9_graphite_memory.adapters import SQLiteRecordStore
from l9_graphite_memory.services import MemoryService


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
        self.initialize_calls = 0

    def initialize(self) -> None:
        self.initialize_calls += 1
        super().initialize()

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
        store.initialize()  # the factory is the initialization owner
        return store

    def build_active_memory(settings: Any, **kwargs: Any) -> _ActiveProbe:
        if fail_at == "active_memory":
            raise RuntimeError("active memory composition failed")
        return active

    class ComposedService(MemoryService):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            if fail_at == "service":
                raise RuntimeError("service composition failed")
            super().__init__(*args, **kwargs)

    def build_graph_service(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("graph service composition failed")

    monkeypatch.setattr(runtime_module, "build_store", build_store)
    monkeypatch.setattr(runtime_module, "build_graph_intelligence", lambda settings: graph)
    monkeypatch.setattr(runtime_module, "build_active_memory", build_active_memory)
    monkeypatch.setattr(runtime_module, "MemoryService", ComposedService)
    if fail_at == "graph_service":
        monkeypatch.setattr(runtime_module, "build_graph_service", build_graph_service)
    return store, graph, active


@pytest.mark.parametrize("fail_at", ("service", "graph_service"))
def test_build_runtime_failure_releases_every_opened_resource(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fail_at: str
) -> None:
    store, graph, active = _compose(monkeypatch, tmp_path, fail_at=fail_at)
    with pytest.raises(RuntimeError, match="composition failed"):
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


def test_build_runtime_initializes_the_store_once(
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
        assert store.initialize_calls == 1
        created = [
            item for item in statements if "CREATE TABLE IF NOT EXISTS memory_records" in item
        ]
        assert len(created) == 1, "schema DDL must run once across build_runtime"
        assert built.service.store is store
        assert store.health()["healthy"] is True
    finally:
        built.close()
