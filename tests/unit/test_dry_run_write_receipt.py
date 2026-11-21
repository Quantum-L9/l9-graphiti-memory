# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_dry_run_write_receipt.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-21

"""A dry-run write receipt says it committed nothing.

``status`` is the admission verdict a real write would get, so a dry run of an
admissible candidate reads ``admitted``. Before 3.1.0 nothing else on the
receipt distinguished it from a committed write; a hosted caller probing grants
with ``dry_run`` could not tell from the receipt alone that nothing was stored.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.adapters import NullProjection, build_store
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.memory_service import DRY_RUN_WARNING


@pytest.fixture
def service(tmp_path):
    settings = MemorySettings(
        store_backend="sqlite", data_dir=tmp_path, database_path=tmp_path / "m.sqlite3"
    )
    store = build_store(settings)
    service = MemoryService(store, NullProjection())
    service.initialize()
    yield service
    store.close()


@pytest.fixture
def principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="agent",
        tenant_id="tenant-a",
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
    )


def _request(namespace: str, *, dry_run: bool) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=namespace,
        content="the dry run names itself",
        provenance=Provenance(source="test"),
        evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),),
        dry_run=dry_run,
    )


def test_admitted_dry_run_carries_the_warning_and_stores_nothing(service, principal) -> None:
    receipt = service.write(principal, _request("repo-a", dry_run=True))
    assert receipt.status is WriteStatus.ADMITTED
    assert DRY_RUN_WARNING in receipt.warnings
    assert receipt.record_id is not None
    assert service.store.get_record(receipt.record_id) is None


def test_rejected_dry_run_carries_the_warning(service, principal) -> None:
    receipt = service.write(principal, _request("repo-b", dry_run=True))
    assert receipt.status is WriteStatus.REJECTED
    assert DRY_RUN_WARNING in receipt.warnings


def test_committed_write_has_no_dry_run_warning(service, principal) -> None:
    receipt = service.write(principal, _request("repo-a", dry_run=False))
    assert receipt.status is WriteStatus.ADMITTED
    assert DRY_RUN_WARNING not in receipt.warnings
    assert receipt.record_id is not None
    assert service.store.get_record(receipt.record_id) is not None
