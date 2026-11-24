# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_svc3_evidence_tenant_read.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-24

"""Layer-1 repair, lane SVC-3: the last F13 call site, graph evidence linking.

``CanonicalEvidenceLinker.admit`` decides whether a provider candidate id is an
admitted canonical record in the caller's scope. It reads through the store's
tenant-scoped read, so tenant-b's record id is refused for tenant-a, never
returns tenant-b's payload, and keeps the established exclusion contract: the
foreign candidate is unsupported while valid same-tenant evidence in the same
provider result survives. Runs on the in-memory, SQLite and (when
``L9_MEMORY_TEST_POSTGRES_DSN`` is set) PostgreSQL stores.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.graph.contracts import (
    GraphOperation,
    GraphProviderNode,
    GraphProviderResult,
)
from l9_graphite_memory.graph.evidence import CanonicalEvidenceLinker, EvidenceScope
from l9_graphite_memory.graph.scope import graph_group_id
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store

NAMESPACE = "shared"


@pytest.fixture(params=STORE_BACKENDS)
def store(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield store
    store.close()


def _write(store, tenant: str, content: str) -> UUID:
    service = MemoryService(store, NullProjection())
    principal = MemoryPrincipal(
        principal_id=f"{tenant}-agent",
        tenant_id=tenant,
        read_namespaces=(NAMESPACE,),
        write_namespaces=(NAMESPACE,),
    )
    receipt = service.write(
        principal,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            memory_class=MemoryClass.OBSERVATION,
            content=content,
            provenance=Provenance(source="l1-svc3", source_id="case"),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.OBSERVATION,
                    description="observed in the layer-1 SVC-3 suite",
                    source_id="case",
                ),
            ),
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED and receipt.record_id is not None
    return receipt.record_id


def _scope() -> EvidenceScope:
    return EvidenceScope(
        tenant_id="tenant-a",
        namespaces=frozenset({NAMESPACE}),
        group_ids=frozenset({graph_group_id("tenant-a", NAMESPACE)}),
    )


def _node(record_id: UUID, name: str) -> GraphProviderNode:
    return GraphProviderNode(
        entity_uuid=uuid4(),
        group_id=graph_group_id("tenant-a", NAMESPACE),
        name=name,
        supporting_episode_ids=(record_id,),
    )


@pytest.fixture
def identity_reads(store, monkeypatch) -> list[UUID]:
    """Ids read through the identity-only primitive (delegates to the real store)."""

    seen: list[UUID] = []
    real = store.get_record

    def probe(record_id: UUID):
        seen.append(record_id)
        return real(record_id)

    monkeypatch.setattr(store, "get_record", probe)
    return seen


def test_foreign_record_id_is_refused_for_tenant_a(store, identity_reads) -> None:
    foreign = _write(store, "tenant-b", "tenant-b secret in the shared namespace")

    assert CanonicalEvidenceLinker(store).admit(foreign, _scope(), {}) is False
    assert foreign not in identity_reads


def test_foreign_support_is_excluded_without_dropping_valid_evidence(store, identity_reads) -> None:
    own = _write(store, "tenant-a", "falcon depends on osprey")
    foreign = _write(store, "tenant-b", "tenant-b secret in the shared namespace")

    linked = CanonicalEvidenceLinker(store).link(
        GraphProviderResult(
            operation=GraphOperation.NEIGHBORHOOD,
            nodes=(_node(own, "falcon"), _node(foreign, "ghost")),
        ),
        _scope(),
    )

    assert linked.rehydration_error is None
    assert linked.supporting_record_ids == [own]
    assert str(foreign) not in str(linked.results) + str(linked.unsupported)
    assert foreign not in identity_reads
    assert identity_reads == []
