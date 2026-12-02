"""Store contract of ``list_record_page`` (MEM-STATE-01 M-C2), on every store.

``memory.list`` walks records in ascending ``(recorded_at, record_id)`` order
with an exclusive keyset cursor. These cases pin the store half: identical
pages on the in-memory, SQLite and PostgreSQL stores for one record set, ties
on ``recorded_at`` broken by ``record_id`` text, every filter inside the
store's own predicate, and a cursor that neither repeats nor skips a record
while other writers insert.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryRecord,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
    WriteReceipt,
)
from l9_graphite_memory.contracts.listing import ListPosition, ListSelectors, list_order_key
from l9_graphite_memory.ports.service_capability import SERVICE_WRITE_CAPABILITY
from l9_graphite_memory.services import MemoryService
from tests.conftest import POSTGRES_DSN_ENV, STORE_BACKENDS, make_store

BASE = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
TENANT = "tenant-a"
#: The template written through the service lives here, outside every listing.
TEMPLATE_NAMESPACE = "repo-template"


@dataclass
class World:
    service: MemoryService
    template: MemoryRecord
    receipt: WriteReceipt

    def commit(self, **changes: Any) -> MemoryRecord:
        """Commit a copy of the template with exact coordinates, ids and selectors."""

        record_id = changes.pop("record_id", None) or uuid4()
        author = changes.pop("provenance", None)
        if author is not None:
            changes["provenance"] = self.template.provenance.model_copy(
                update={"source_agent_id": author}
            )
        recorded_at = changes.pop("recorded_at")
        record = self.template.model_copy(
            update={
                "record_id": record_id,
                "namespace": changes.pop("namespace", "repo-a"),
                "idempotency_key": f"list:{record_id}",
                "temporal": self.template.temporal.model_copy(
                    update={"recorded_at": recorded_at, "valid_from": recorded_at}
                ),
                **changes,
            }
        )
        self.service.store.commit_write(
            SERVICE_WRITE_CAPABILITY,
            record,
            self.receipt.model_copy(
                update={
                    "receipt_id": uuid4(),
                    "record_id": record.record_id,
                    "namespace": record.namespace,
                    "idempotency_key": record.idempotency_key,
                }
            ),
        )
        return record

    def walk(self, *, limit: int, **filters: Any) -> list[list[UUID]]:
        """Every page of one listing, following ``has_more`` to the end."""

        pages: list[list[UUID]] = []
        after: ListPosition | None = None
        while True:
            page = self.page(after=after, limit=limit, **filters)
            pages.append([record.record_id for record in page.records])
            if not page.has_more:
                return pages
            assert page.records, "has_more with an empty page would never end"
            after = ListPosition.of(page.records[-1])

    def page(self, *, after: ListPosition | None, limit: int, **filters: Any):
        return self.service.store.list_record_page(
            filters.get("tenant_id", TENANT),
            filters.get("namespaces", ("repo-a", "repo-b")),
            states=filters.get("states", (MemoryState.ACTIVE,)),
            selectors=_selectors(filters),
            after=after,
            limit=limit,
        )


@pytest.fixture
def make_world(tmp_path: Path, admin_principal, request: pytest.FixtureRequest):
    def build(backend: str) -> World:
        store = make_store(backend, tmp_path / backend)
        service = MemoryService(store, NullProjection())
        service.initialize()
        request.addfinalizer(store.close)
        receipt = service.write(
            admin_principal,
            MemoryWriteRequest(
                namespace=TEMPLATE_NAMESPACE,
                memory_class=MemoryClass.SEMANTIC,
                content="list template",
                provenance=Provenance(source="test"),
                evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
            ),
        )
        template = store.get_record(receipt.record_id)
        assert template is not None
        return World(service=service, template=template, receipt=receipt)

    return build


def _id(index: int) -> UUID:
    return UUID(int=index * 0x1111_1111_1111_1111_1111_1111_1111)


def _seed(world: World) -> list[MemoryRecord]:
    """One fixed record set: shared instants, namespaces, classes, tags, states, tenants."""

    specs: list[dict[str, Any]] = [
        # Three records share one instant; record_id text breaks the tie.
        {"record_id": _id(3), "recorded_at": BASE, "tags": ("a",)},
        {"record_id": _id(1), "recorded_at": BASE, "tags": ("a", "b")},
        {"record_id": _id(2), "recorded_at": BASE},
        {
            "record_id": _id(4),
            "recorded_at": BASE + timedelta(microseconds=1),
            "provenance": "agent-x",
        },
        {"record_id": _id(5), "recorded_at": BASE + timedelta(seconds=1), "namespace": "repo-b"},
        {
            "record_id": _id(6),
            "recorded_at": BASE + timedelta(seconds=2),
            "memory_class": MemoryClass.DECISION,
            "tags": ("b",),
        },
        {"record_id": _id(7), "recorded_at": BASE + timedelta(seconds=3), "tags": ("a",)},
        {
            "record_id": _id(8),
            "recorded_at": BASE + timedelta(seconds=4),
            "state": MemoryState.SUPERSEDED,
        },
        {
            "record_id": _id(9),
            "recorded_at": BASE + timedelta(seconds=5),
            "state": MemoryState.QUARANTINED,
        },
        {"record_id": _id(10), "recorded_at": BASE + timedelta(seconds=6), "namespace": "repo-c"},
        {
            "record_id": _id(11),
            "recorded_at": BASE + timedelta(seconds=7),
            "tenant_id": "tenant-b",
        },
        {
            "record_id": _id(12),
            "recorded_at": BASE + timedelta(days=1),
            "tags": ("a",),
            "provenance": "agent-x",
        },
    ]
    return [world.commit(**spec) for spec in specs]


_SELECTOR_KEYS = ("memory_classes", "tags", "author", "recorded_after", "idempotency_key")


def _selectors(filters: dict[str, Any]) -> ListSelectors:
    return ListSelectors(**{key: filters[key] for key in _SELECTOR_KEYS if key in filters})


def _expected(records: list[MemoryRecord], **filters: Any) -> list[UUID]:
    namespaces = set(filters.get("namespaces", ("repo-a", "repo-b")))
    states = set(filters.get("states", (MemoryState.ACTIVE,)))
    selectors = _selectors(filters)
    matching = [
        record
        for record in records
        if record.tenant_id == filters.get("tenant_id", TENANT)
        and record.namespace in namespaces
        and record.state in states
        and selectors.admits(record)
    ]
    return [record.record_id for record in sorted(matching, key=list_order_key)]


FILTER_CASES: list[dict[str, Any]] = [
    {},
    {"namespaces": ("repo-a",)},
    {"namespaces": ("repo-a", "repo-b", "repo-c")},
    {"tags": ("a",)},
    {"tags": ("a", "b")},
    {"memory_classes": (MemoryClass.DECISION,)},
    {"states": (MemoryState.ACTIVE, MemoryState.SUPERSEDED)},
    {"states": (MemoryState.ACTIVE, MemoryState.QUARANTINED)},
    {"tenant_id": "tenant-b", "namespaces": ("repo-a",)},
    # M-C1 selectors, as search applies them.
    {"author": "agent-x"},
    {"author": "agent-x", "tags": ("a",)},
    {"author": "nobody"},
    {"recorded_after": BASE},
    {"recorded_after": BASE + timedelta(seconds=2), "namespaces": ("repo-a",)},
    {"idempotency_key": f"list:{_id(6)}"},
    {"idempotency_key": f"list:{_id(6)}", "memory_classes": (MemoryClass.SEMANTIC,)},
]


@pytest.mark.parametrize("backend", STORE_BACKENDS)
@pytest.mark.parametrize("filters", FILTER_CASES, ids=lambda case: ",".join(case) or "default")
@pytest.mark.parametrize("limit", [1, 2, 3, 50])
def test_every_page_matches_the_reference_order(
    make_world, backend: str, filters: dict[str, Any], limit: int
) -> None:
    world = make_world(backend)
    records = _seed(world)
    pages = world.walk(limit=limit, **filters)
    expected = _expected(records, **filters)
    assert [record_id for page in pages for record_id in page] == expected
    assert all(len(page) <= limit for page in pages)
    # The last page is the only short one, and an exact multiple ends with an
    # empty proof page only when has_more said so (it never does here).
    assert all(len(page) == limit for page in pages[:-1])


def test_identical_pages_on_every_store(make_world) -> None:
    """The same record set yields the same pages on every configured store."""

    walks: dict[str, list[list[UUID]]] = {}
    unavailable: set[str] = set()
    for backend in STORE_BACKENDS:
        try:
            world = make_world(backend)
        except pytest.skip.Exception as exc:
            # A store that is configured but cannot be built is a real
            # failure. A store that is simply not configured narrows the
            # matrix through the declared skip below. ``CI`` is not the
            # signal: Organization CI (Core) runs this phase without the
            # PostgreSQL service and with the repository's local profile
            # (Repo.mk), while the release validate job sets the DSN and
            # fails here if the store is unavailable.
            if os.environ.get(POSTGRES_DSN_ENV, "").strip():
                pytest.fail(f"{backend} store is configured but unavailable: {exc}")
            unavailable.add(backend)
            continue
        _seed(world)
        walks[backend] = world.walk(limit=2, tags=("a",))
    assert {"memory", "sqlite"} <= set(walks)
    reference = walks["memory"]
    assert reference == [[_id(1), _id(3)], [_id(7), _id(12)]]
    for backend, walk in walks.items():
        assert walk == reference, backend
    if unavailable:
        # Report the narrowed matrix as a visible skip, after the stores that
        # are present have been compared. The reason keeps the DSN prefix so
        # the declared local skip (SKIP-101) covers it in V-001.
        pytest.skip(
            f"{POSTGRES_DSN_ENV} is not set; compared "
            + ", ".join(sorted(walks))
            + "; the shared-backend matrix requires a PostgreSQL test database"
        )


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_ties_on_recorded_at_break_by_record_id_text(make_world, backend: str) -> None:
    world = make_world(backend)
    _seed(world)
    first = world.page(after=None, limit=3)
    assert [record.record_id for record in first.records] == [_id(1), _id(2), _id(3)]
    assert first.has_more is True
    # A position inside the tie resumes inside it, exclusively.
    resumed = world.page(after=ListPosition.of(first.records[0]), limit=2)
    assert [record.record_id for record in resumed.records] == [_id(2), _id(3)]


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_the_cursor_is_stable_while_others_insert(make_world, backend: str) -> None:
    """No record that existed when the walk began is repeated or skipped."""

    world = make_world(backend)
    original = _seed(world)
    before = set(_expected(original))
    seen: list[UUID] = []
    after: ListPosition | None = None
    inserted: list[UUID] = []
    step = 0
    while True:
        page = world.page(after=after, limit=2)
        seen.extend(record.record_id for record in page.records)
        # A concurrent writer commits between the first pages: a newer record,
        # plus one at the very instant of the last record already listed. It
        # then stops, so the walk -- which reaches every newer record -- ends.
        if page.records and step < 3:
            last = page.records[-1]
            newer = world.commit(recorded_at=BASE + timedelta(days=2, seconds=step))
            same_instant = world.commit(
                recorded_at=last.temporal.recorded_at,
                record_id=UUID(int=(1 << 128) - 1 - step),
            )
            inserted.extend([newer.record_id, same_instant.record_id])
        step += 1
        if not page.has_more:
            break
        after = ListPosition.of(page.records[-1])
        assert step < 100, "the walk must terminate"
    assert len(seen) == len(set(seen)), "a record was listed twice"
    assert before <= set(seen), "a record that existed at the start was skipped"
    assert set(seen) <= before | set(inserted)


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_an_empty_listing_and_an_exact_page(make_world, backend: str) -> None:
    world = make_world(backend)
    empty = world.page(after=None, limit=5, namespaces=("repo-none",))
    assert empty.records == () and empty.has_more is False
    a = world.commit(recorded_at=BASE)
    b = world.commit(recorded_at=BASE + timedelta(seconds=1))
    exact = world.page(after=None, limit=2)
    assert [record.record_id for record in exact.records] == [a.record_id, b.record_id]
    assert exact.has_more is False
