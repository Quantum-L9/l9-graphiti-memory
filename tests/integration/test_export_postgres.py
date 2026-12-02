# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/integration/test_export_postgres.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""MEM-STATE-01 M-F on the production backend: a sealed export over PostgreSQL.

The unit and security suites run the in-memory and SQLite stores; this case
proves the same bundle contract on the shared production store (ADR-072),
including the deletion redaction the PostgreSQL store persists.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    DeletionRequest,
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.export_bundle import ExportRequest, verify_export_bundle
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store

ADMIN = MemoryPrincipal(
    principal_id="exporter",
    tenant_id="tenant-pg",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
    maintain_namespaces=("repo-a",),
    roles=("admin",),
    is_admin=True,
)
EVIDENCE = (EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),)


@pytest.fixture
def service() -> MemoryService:
    store = make_postgres_store()
    service = MemoryService(store, NullProjection())
    service.initialize()
    yield service
    store.close()


def _write(service: MemoryService, content: str):
    receipt = service.write(
        ADMIN,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.SEMANTIC,
            content=content,
            provenance=Provenance(source="test"),
            evidence=EVIDENCE,
        ),
    )
    assert receipt.record_id is not None
    return receipt.record_id


def test_export_seals_and_verifies_on_postgres(service: MemoryService) -> None:
    first = _write(service, "first record")
    second = _write(service, "second record")
    bundle = service.export_bundle(ADMIN, ExportRequest(namespaces=("repo-a",)))
    assert {record.record_id for record in bundle.records} == {first, second}
    assert verify_export_bundle(bundle)
    tampered = bundle.model_copy(
        update={"records": (bundle.records[0].model_copy(update={"content": "edited"}),)}
    )
    assert not verify_export_bundle(tampered)


def test_verified_deletion_wins_over_as_of_on_postgres(service: MemoryService) -> None:
    record_id = _write(service, "to be deleted")
    before = datetime.now(timezone.utc)
    service.delete(
        ADMIN,
        DeletionRequest(
            record_id=record_id,
            reason="subject request",
            verification_reference="ticket-1",
        ),
    )
    current = service.export_bundle(ADMIN, ExportRequest(namespaces=("repo-a",)))
    assert current.record_count == 0
    assert current.exclusions.deleted == 1
    past = service.export_bundle(
        ADMIN, ExportRequest(namespaces=("repo-a",), as_of=before)
    )
    assert past.record_count == 0
    assert past.exclusions.deleted == 1
