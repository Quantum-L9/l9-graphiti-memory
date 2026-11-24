# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f05_complete_deletion_capability.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-24

"""F05: verified-deletion completion is a canonical mutation and carries the capability.

ADR-036's 2026-09-04 amendment says the service capability covers every
canonical mutation, but ``RecordStore.complete_deletion`` moved a record from
DELETION_PENDING to DELETED and appended to the lifecycle ledger without one,
and the outbox worker called it directly. The ADR-036 amendment of 2026-11-24
classifies every store mutator; this module enforces that classification.
"""

from __future__ import annotations

import ast
import inspect
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from l9_graphite_memory.adapters import (
    InMemoryRecordStore,
    NullProjection,
    PostgresRecordStore,
    SQLiteRecordStore,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.ports.record_store import RecordStore
from l9_graphite_memory.services import MemoryService, OutboxWorker
from tests.conftest import STORE_BACKENDS, make_store

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Mutate canonical memory state, a receipt, or the lifecycle ledger: they take
#: the service write capability and only the control plane may call them.
CANONICAL_MUTATORS = frozenset(
    {
        "commit_write",
        "commit_deletion",
        "complete_deletion",
        "commit_archive",
        "commit_lifecycle",
        "transition_state",
        "commit_conflict_links",
        "commit_source_invalidation",
        "commit_projection_rebuild",
        "commit_legacy_projection_release",
        "commit_graph_cutover",
        "save_phase_lock",
    }
)
#: Record derived-projection, delivery, or operation bookkeeping; none changes
#: a record's content, lifecycle state, or the lifecycle ledger.
BOOKKEEPING_MUTATORS = frozenset(
    {
        "save_projection_link",
        "save_projection_link_if_active",
        "delete_projection_link",
        "save_projection_retirement",
        "save_maintenance_run",
        "update_outbox",
        "claim_outbox",
    }
)
_READ_PREFIXES = ("get_", "list_", "find_", "search_")
_NON_MUTATORS = frozenset({"initialize", "close", "health", "stats", "outbox_backlog"})
_ADAPTERS = (InMemoryRecordStore, SQLiteRecordStore, PostgresRecordStore)


def _protocol_methods() -> set[str]:
    return {
        name
        for name, value in vars(RecordStore).items()
        if callable(value) and not name.startswith("_")
    }


def _first_parameter(owner: type, name: str) -> str | None:
    parameters = list(inspect.signature(getattr(owner, name)).parameters)
    return parameters[1] if len(parameters) > 1 else None


def test_every_store_mutator_is_classified() -> None:
    mutators = {
        name
        for name in _protocol_methods()
        if not name.startswith(_READ_PREFIXES) and name not in _NON_MUTATORS
    }
    assert not CANONICAL_MUTATORS & BOOKKEEPING_MUTATORS
    assert mutators == CANONICAL_MUTATORS | BOOKKEEPING_MUTATORS, (
        "an unclassified store mutator: classify it in the ADR-036 amendment "
        f"and here: {sorted(mutators ^ (CANONICAL_MUTATORS | BOOKKEEPING_MUTATORS))}"
    )


@pytest.mark.parametrize("owner", (RecordStore, *_ADAPTERS), ids=lambda item: item.__name__)
def test_canonical_mutators_take_the_capability_first(owner: type) -> None:
    for name in sorted(CANONICAL_MUTATORS):
        assert _first_parameter(owner, name) == "capability", f"{owner.__name__}.{name}"
    for name in sorted(BOOKKEEPING_MUTATORS):
        assert _first_parameter(owner, name) != "capability", f"{owner.__name__}.{name}"


def test_scanner_guards_every_canonical_mutator(tmp_path: Path) -> None:
    import importlib.util
    import sys

    name = "check_memory_write_bypass_f05"
    spec = importlib.util.spec_from_file_location(
        name, REPO_ROOT / "tools" / "assurance" / "check_memory_write_bypass.py"
    )
    assert spec is not None and spec.loader is not None
    scanner = importlib.util.module_from_spec(spec)
    sys.modules[name] = scanner
    try:
        spec.loader.exec_module(scanner)
    finally:
        sys.modules.pop(name, None)
    guarded = set(scanner._GUARDED_STORE_METHODS)
    # transition_state has its own caller rule (the adapters implement it).
    assert CANONICAL_MUTATORS - {"transition_state"} <= guarded

    probe = tmp_path / "src" / "l9_graphite_memory" / "services" / "probe_bypass.py"
    probe.parent.mkdir(parents=True)
    probe.write_text("def f(store):\n    store.complete_deletion(None, 1, 2)\n", encoding="utf-8")
    violations = scanner.scan_file(probe, tmp_path)
    assert [item.rule for item in violations] == ["direct-store-commit"]

    # The adapter exception covers this one name inside the store adapters only.
    adapter = tmp_path / "src" / "l9_graphite_memory" / "adapters" / "in_memory_store.py"
    adapter.parent.mkdir(parents=True)
    adapter.write_text(
        "def f(self, capability):\n"
        "    self.complete_deletion(capability, 1, 2)\n"
        "    self.commit_write(capability, None, 3)\n",
        encoding="utf-8",
    )
    assert [item.rule for item in scanner.scan_file(adapter, tmp_path)] == ["direct-store-commit"]


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_complete_deletion_without_the_capability_is_rejected(backend: str, tmp_path: Path) -> None:
    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        for forged in (None, object()):
            with pytest.raises(PermissionError, match="ADR-036"):
                store.complete_deletion(
                    forged,  # type: ignore[arg-type]
                    uuid4(),
                    uuid4(),
                    completed_at=datetime.now(timezone.utc),
                )
    finally:
        store.close()


def test_outbox_worker_completes_through_the_control_plane(tmp_path: Path) -> None:
    store = InMemoryRecordStore()
    store.initialize()
    worker = OutboxWorker(store, NullProjection(), MemorySettings())
    assert isinstance(worker.service, MemoryService)
    assert worker.service.store is store
    other = MemoryService(InMemoryRecordStore(), NullProjection())
    with pytest.raises(ValueError, match="worker's own store"):
        OutboxWorker(store, NullProjection(), MemorySettings(), service=other)

    source = (REPO_ROOT / "src/l9_graphite_memory/services/outbox_worker.py").read_text(
        encoding="utf-8"
    )
    calls = {
        node.func.attr
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert "complete_deletion" not in calls
    assert "complete_verified_deletion" in calls
