"""Release-blocking: ``memory.list`` stays inside its grants (MEM-STATE-01 M-C2).

An enumeration is the widest read the service offers, so it must never cross
a tenant, read a namespace without a grant, show a quarantined record to a
non-administrator, or list a deleted record at all. A cursor carries only a
position, so it cannot widen any of that either.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import UUID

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
from l9_graphite_memory.contracts.listing import InvalidListCursor, MemoryListRequest
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.services import MemoryService
from tests.conformance.test_store_list_page import BASE, World, _id, _seed
from tests.conftest import STORE_BACKENDS, make_store

READER = MemoryPrincipal(
    principal_id="reader",
    tenant_id="tenant-a",
    read_namespaces=("repo-a", "repo-b", "repo-c"),
    write_namespaces=(),
)
NARROW = MemoryPrincipal(
    principal_id="narrow",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=(),
)
ADMIN = MemoryPrincipal(
    principal_id="admin",
    tenant_id="tenant-a",
    read_namespaces=("*",),
    write_namespaces=("*",),
    promote_namespaces=("*",),
    is_admin=True,
)
FOREIGN = MemoryPrincipal(
    principal_id="foreign",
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
            content="list template",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    template = store.get_record(receipt.record_id)
    assert template is not None
    built = World(service=service, template=template, receipt=receipt)
    _seed(built)
    return built


def _walk(service: MemoryService, principal: MemoryPrincipal, **fields) -> list[UUID]:
    seen: list[UUID] = []
    cursor: str | None = None
    while True:
        receipt = service.list_page(principal, MemoryListRequest(limit=2, cursor=cursor, **fields))
        seen.extend(record.record_id for record in receipt.records)
        if receipt.next_cursor is None:
            return seen
        cursor = receipt.next_cursor


def test_a_walk_never_leaves_the_principals_tenant(world: World) -> None:
    listed = _walk(world.service, READER, namespaces=("repo-a", "repo-b", "repo-c"))
    assert _id(11) not in listed  # the tenant-b record in repo-a
    records = [world.service.store.get_record(record_id) for record_id in listed]
    assert {record.tenant_id for record in records if record} == {"tenant-a"}

    # The other tenant, holding a grant for the same namespace name, sees only its own.
    assert _walk(world.service, FOREIGN, namespaces=("repo-a",)) == [_id(11)]


def test_an_administrator_is_confined_to_its_own_tenant_too(world: World) -> None:
    listed = _walk(world.service, ADMIN, namespaces=("repo-a",), include_quarantined=True)
    assert _id(11) not in listed
    assert _id(9) in listed  # its own quarantined record


def test_every_namespace_needs_a_read_grant(world: World) -> None:
    with pytest.raises(AuthorizationError):
        world.service.list_page(NARROW, MemoryListRequest(namespaces=("repo-a", "repo-b")))
    with pytest.raises(AuthorizationError):
        world.service.list_page(NARROW, MemoryListRequest(namespaces=("repo-template",)))


def test_quarantine_is_administrator_only(world: World) -> None:
    default = _walk(world.service, READER, namespaces=("repo-a",))
    assert _id(9) not in default
    with pytest.raises(AuthorizationError, match="administrator"):
        world.service.list_page(
            READER, MemoryListRequest(namespaces=("repo-a",), include_quarantined=True)
        )
    assert _id(9) in _walk(world.service, ADMIN, namespaces=("repo-a",), include_quarantined=True)


def test_deleted_records_are_never_listed(world: World) -> None:
    for state in (MemoryState.DELETION_PENDING, MemoryState.DELETED):
        world.commit(
            recorded_at=BASE + timedelta(hours=1),
            state=state,
            record_id=UUID(int=0xDE1 if state is MemoryState.DELETED else 0xDE0),
        )
    for principal in (READER, ADMIN):
        listed = _walk(
            world.service,
            principal,
            namespaces=("repo-a",),
            include_superseded=True,
            include_archived=True,
            include_quarantined=principal.is_admin,
        )
        assert UUID(int=0xDE0) not in listed and UUID(int=0xDE1) not in listed


def test_a_cursor_cannot_change_the_filters_it_was_issued_for(world: World) -> None:
    first = world.service.list_page(READER, MemoryListRequest(namespaces=("repo-a",), limit=1))
    assert first.next_cursor is not None
    with pytest.raises(InvalidListCursor):
        world.service.list_page(
            READER,
            MemoryListRequest(namespaces=("repo-a", "repo-b"), limit=1, cursor=first.next_cursor),
        )
    with pytest.raises(InvalidListCursor):
        world.service.list_page(
            READER, MemoryListRequest(namespaces=("repo-a",), cursor="not-a-cursor")
        )


def test_a_foreign_cursor_reveals_nothing_of_its_tenant(world: World) -> None:
    """A cursor is a position only: replayed by another tenant it reads that tenant's records."""

    foreign = world.service.list_page(FOREIGN, MemoryListRequest(namespaces=("repo-a",), limit=1))
    assert [record.record_id for record in foreign.records] == [_id(11)]
    own_first = world.service.list_page(READER, MemoryListRequest(namespaces=("repo-a",), limit=1))
    assert own_first.next_cursor is not None
    replayed = world.service.list_page(
        FOREIGN, MemoryListRequest(namespaces=("repo-a",), cursor=own_first.next_cursor)
    )
    assert {record.tenant_id for record in replayed.records} <= {"tenant-b"}
