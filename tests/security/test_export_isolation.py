# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/security/test_export_isolation.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""Release-blocking: an export stays inside its grants (MEM-STATE-01 M-F).

An export is a bulk read: it must never cross a tenant, read a namespace
without a READ grant, include a quarantined record, or return a record that
was not recorded at the requested ``as_of``. The store matrix runs the
in-memory, SQLite and (when ``L9_MEMORY_TEST_POSTGRES_DSN`` is set) PostgreSQL
stores against the same seeded world as the ``memory.list`` isolation suite.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.export_bundle import ExportRequest, verify_export_bundle
from l9_graphite_memory.services import MemoryService
from tests.conformance.test_store_list_page import BASE, World, _id, _seed
from tests.conftest import STORE_BACKENDS, make_store

ADMIN = MemoryPrincipal(
    principal_id="admin",
    tenant_id="tenant-a",
    read_namespaces=("*",),
    write_namespaces=("*",),
    promote_namespaces=("*",),
    is_admin=True,
)
READER = MemoryPrincipal(
    principal_id="exporter",
    tenant_id="tenant-a",
    read_namespaces=("repo-a", "repo-b", "repo-c"),
    write_namespaces=(),
)
NARROW = MemoryPrincipal(
    principal_id="narrow-exporter",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=(),
)
FOREIGN = MemoryPrincipal(
    principal_id="foreign-exporter",
    tenant_id="tenant-b",
    read_namespaces=("repo-a",),
    write_namespaces=(),
)


@pytest.fixture(params=STORE_BACKENDS)
def world(request: pytest.FixtureRequest, tmp_path: Path) -> World:
    store = make_store(request.param, tmp_path / request.param)
    service = MemoryService(store, NullProjection())
    service.initialize()
    request.addfinalizer(store.close)
    receipt = service.write(
        ADMIN,
        MemoryWriteRequest(
            namespace="repo-template",
            memory_class=MemoryClass.SEMANTIC,
            content="export template",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    template = store.get_record(receipt.record_id)
    assert template is not None
    built = World(service=service, template=template, receipt=receipt)
    _seed(built)
    return built


def test_export_names_only_the_principal_tenant(world: World) -> None:
    bundle = world.service.export_bundle(
        READER, ExportRequest(namespaces=("repo-a", "repo-b", "repo-c"))
    )
    assert bundle.tenant_id == "tenant-a"
    ids = {record.record_id for record in bundle.records}
    assert _id(11) not in ids  # the tenant-b record in repo-a
    assert verify_export_bundle(bundle)


def test_foreign_tenant_sees_only_its_own_record(world: World) -> None:
    bundle = world.service.export_bundle(FOREIGN, ExportRequest(namespaces=("repo-a",)))
    assert {record.record_id for record in bundle.records} == {_id(11)}


def test_export_excludes_quarantined_and_counts_it(world: World) -> None:
    bundle = world.service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    ids = {record.record_id for record in bundle.records}
    assert _id(9) not in ids
    assert bundle.exclusions.quarantined == 1
    assert all(
        record.state_at_as_of is not MemoryState.QUARANTINED for record in bundle.records
    )


def test_export_includes_superseded_live_history(world: World) -> None:
    # Superseded is live history at as_of: an export reconstructs it, unlike
    # a list, which shows it only when asked.
    bundle = world.service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    superseded = [
        record
        for record in bundle.records
        if record.state_at_as_of is MemoryState.SUPERSEDED
    ]
    assert [record.record_id for record in superseded] == [_id(8)]


def test_export_requires_every_namespace_grant(world: World) -> None:
    with pytest.raises(AuthorizationError):
        world.service.export_bundle(NARROW, ExportRequest(namespaces=("repo-a", "repo-b")))


def test_as_of_before_the_world_is_empty(world: World) -> None:
    bundle = world.service.export_bundle(
        READER,
        ExportRequest(namespaces=("repo-a", "repo-b", "repo-c"), as_of=BASE - timedelta(seconds=1)),
    )
    assert bundle.record_count == 0
    # Eleven tenant-a records were recorded after that instant (the twelfth
    # belongs to tenant-b and is never enumerated for this principal).
    assert bundle.exclusions.recorded_after == 11
