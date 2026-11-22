# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/test_l1_sto_f13_tenant_scoped_read.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""F13: every store offers a tenant-scoped record read.

``get_record(record_id)`` is identity-only, so confinement depended on every
caller re-checking the tenant afterwards. ``get_record_for_tenant`` puts the
tenant into the store's own predicate: another tenant's record reads exactly
like a missing one.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store


def _writer(tenant: str) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id=f"writer-{tenant}",
        tenant_id=tenant,
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
        promote_namespaces=("repo-a",),
    )


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_tenant_scoped_read_confines_to_the_tenant(backend: str, tmp_path: Path) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    try:
        ids = {}
        for tenant in ("tenant-a", "tenant-b"):
            receipt = service.write(
                _writer(tenant),
                MemoryWriteRequest(
                    namespace="repo-a",
                    memory_class=MemoryClass.SEMANTIC,
                    content=f"fact owned by {tenant}",
                    provenance=Provenance(source="test"),
                    evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
                ),
            )
            assert receipt.record_id is not None
            ids[tenant] = receipt.record_id

        own = store.get_record_for_tenant("tenant-a", ids["tenant-a"])
        assert own is not None and own.content == "fact owned by tenant-a"
        assert store.get_record_for_tenant("tenant-a", ids["tenant-b"]) is None
        assert store.get_record_for_tenant("tenant-b", ids["tenant-a"]) is None
        assert store.get_record_for_tenant("tenant-a", uuid4()) is None
        # The identity-only primitive is kept for tenant-less system readers.
        unscoped = store.get_record(ids["tenant-b"])
        assert unscoped is not None and unscoped.tenant_id == "tenant-b"
    finally:
        store.close()
