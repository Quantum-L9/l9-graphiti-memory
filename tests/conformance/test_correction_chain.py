"""M-E correction chains agree on every store backend (MEM-STATE-01 M-E).

One scenario is replayed on ``memory``, ``sqlite`` and ``postgres``: a stable
key ``decision:deploy-day`` with an original decision, a correction of it, and
a later correction of the correction. Each backend must store the same chain:
the same references, the same ``corrects:`` tags, every record still active
(a correction retires nothing), and the same recorded order.

The read side of M-E (head lookup, ``superseded-pending`` ranking, ``as_of``)
is asserted against this same scenario once those read surfaces exist.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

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
    WriteStatus,
)
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import corrects_tag, pending_corrections
from tests.conftest import STORE_BACKENDS, make_store

STABLE_KEY = "decision:deploy-day"


class SteppingClock:
    """Each read of the clock is one minute later, so recorded order is total."""

    def __init__(self) -> None:
        self.current = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def now(self) -> datetime:
        self.current += timedelta(minutes=1)
        return self.current


def _writer() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="writer",
        tenant_id="tenant-a",
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
    )


def _decision(content: str, *, corrects: UUID | None = None) -> MemoryWriteRequest:
    tags: tuple[str, ...] = (STABLE_KEY,)
    references: tuple[UUID, ...] = ()
    if corrects is not None:
        tags = (*tags, corrects_tag(corrects))
        references = (corrects,)
    return MemoryWriteRequest(
        namespace="repo-a",
        memory_class=MemoryClass.DECISION,
        content=content,
        provenance=Provenance(
            source="correction-chain", source_id="case", extraction_method="chain/v1"
        ),
        evidence=(
            EvidenceRef(
                kind=EvidenceKind.OBSERVATION,
                description="decided in the correction-chain conformance case",
                source_id="case",
            ),
        ),
        tags=tags,
        references=references,
    )


def _build_chain(service: MemoryService) -> tuple[UUID, UUID, UUID]:
    writer = _writer()
    ids = []
    previous: UUID | None = None
    for content in ("deploys run on friday", "deploys run on monday", "deploys run on tuesday"):
        receipt = service.write(writer, _decision(content, corrects=previous))
        assert receipt.status is WriteStatus.ADMITTED, receipt
        assert receipt.superseded_record_ids == ()
        assert receipt.record_id is not None
        previous = receipt.record_id
        ids.append(receipt.record_id)
    return ids[0], ids[1], ids[2]


def _chain_shape(backend: str, tmp_path: Path) -> list[tuple[str, tuple[int, ...], str, str]]:
    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        service = MemoryService(store, NullProjection(), clock=SteppingClock())
        ids = _build_chain(service)
        position = {record_id: index for index, record_id in enumerate(ids)}
        shape = []
        for record_id in ids:
            record = store.get_record_for_tenant("tenant-a", record_id)
            assert record is not None
            corrects = sorted(tag for tag in record.tags if tag.startswith("corrects:"))
            assert corrects == [corrects_tag(ref) for ref in record.references]
            shape.append(
                (
                    record.content,
                    tuple(position[ref] for ref in record.references),
                    record.state.value,
                    record.temporal.recorded_at.isoformat(),
                )
            )
        return shape
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_chain_is_stored_identically(tmp_path: Path, backend: str) -> None:
    shape = _chain_shape(backend, tmp_path)
    assert [content for content, *_ in shape] == [
        "deploys run on friday",
        "deploys run on monday",
        "deploys run on tuesday",
    ]
    assert [refs for _, refs, *_ in shape] == [(), (0,), (1,)]
    assert {state for _, _, state, _ in shape} == {MemoryState.ACTIVE.value}
    recorded = [stamp for *_, stamp in shape]
    assert recorded == sorted(recorded) and len(set(recorded)) == 3


def test_every_backend_stores_the_same_chain(tmp_path: Path) -> None:
    """Pairwise agreement across every backend this run can open (one skip exits)."""

    shapes = {backend: _chain_shape(backend, tmp_path / backend) for backend in STORE_BACKENDS}
    reference = shapes["memory"]
    for backend, shape in shapes.items():
        assert shape == reference, backend


# -- reverse lookup: records referencing an id (port method) ------------------


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_reverse_lookup_agrees_on_every_backend(tmp_path: Path, backend: str) -> None:
    from l9_graphite_memory.ports.record_store import REFERENCE_LOOKUP_MAX_IDS

    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        service = MemoryService(store, NullProjection(), clock=SteppingClock())
        original, first, second = _build_chain(service)

        def contents(ids: tuple[UUID, ...], **kwargs: object) -> list[str]:
            return [
                record.content
                for record in store.list_referencing_records("tenant-a", "repo-a", ids, **kwargs)
            ]

        assert contents((original,)) == ["deploys run on monday"]
        assert contents((first,)) == ["deploys run on tuesday"]
        assert contents((second,)) == []
        # Batched, most recently recorded first, bounded by ``limit``.
        assert contents((original, first)) == ["deploys run on tuesday", "deploys run on monday"]
        assert contents((original, first), limit=1) == ["deploys run on tuesday"]
        assert contents(()) == []
        # Tenant and namespace are part of the predicate.
        assert store.list_referencing_records("tenant-b", "repo-a", (original,)) == []
        assert store.list_referencing_records("tenant-a", "repo-b", (original,)) == []
        with pytest.raises(ValueError, match="at most"):
            store.list_referencing_records(
                "tenant-a", "repo-a", tuple(uuid4() for _ in range(REFERENCE_LOOKUP_MAX_IDS + 1))
            )
    finally:
        store.close()


# -- read side: superseded-pending ranking, head lookup, hydrate marks ---------


def _read_side(backend: str, tmp_path: Path) -> dict[str, object]:
    from l9_graphite_memory.contracts import HydrationRequest, MemorySearchRequest

    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        service = MemoryService(store, NullProjection(), clock=SteppingClock())
        ids = _build_chain(service)
        name = dict(zip(ids, ("friday", "monday", "tuesday"), strict=True))
        reader = _writer()
        receipt = service.search(
            reader,
            MemorySearchRequest(query="deploy", namespaces=("repo-a",), tags=(STABLE_KEY,)),
        )
        order = [name[hit.record.record_id] for hit in receipt.hits]
        marks = {
            name[hit.record.record_id]: [name[item] for item in pending_corrections(hit.matched_by)]
            for hit in receipt.hits
        }
        stamps = [store.get_record(record_id).temporal.recorded_at for record_id in ids]
        heads = [
            service.current_view(reader, "repo-a", STABLE_KEY),
            service.current_view(reader, "repo-a", STABLE_KEY, recorded_before=stamps[1]),
            service.current_view(reader, "repo-a", STABLE_KEY, recorded_before=stamps[0]),
            service.current_view(
                reader, "repo-a", STABLE_KEY, recorded_before=stamps[0] - timedelta(seconds=1)
            ),
        ]
        hydrated = service.hydrate(
            reader,
            HydrationRequest(task="deploy day", namespaces=("repo-a",), tags=(STABLE_KEY,)),
        )
        pending_in_sections = sorted(
            name[record_id]
            for record_id in ids
            if any(
                warning.startswith(f"superseded-pending: record {record_id} ")
                for warning in hydrated.warnings
            )
        )
        return {
            "order": order,
            "marks": marks,
            "heads": [None if head is None else name[head.record_id] for head in heads],
            "hydrate_pending": pending_in_sections,
        }
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_read_side_of_the_chain(tmp_path: Path, backend: str) -> None:
    observed = _read_side(backend, tmp_path)
    # Each correction ranks above the record it corrects.
    assert observed["order"] == ["tuesday", "monday", "friday"]
    assert observed["marks"] == {"tuesday": [], "monday": ["tuesday"], "friday": ["monday"]}
    # The head now, and as the chain stood when each version was recorded.
    assert observed["heads"] == ["tuesday", "monday", "friday", None]
    assert observed["hydrate_pending"] == ["friday", "monday"]


def test_read_side_agrees_on_every_backend(tmp_path: Path) -> None:
    observed = {backend: _read_side(backend, tmp_path / backend) for backend in STORE_BACKENDS}
    reference = observed["memory"]
    for backend, value in observed.items():
        assert value == reference, backend


def test_current_view_refuses_a_key_that_is_not_stable(tmp_path: Path) -> None:
    store = make_store("memory", tmp_path)
    store.initialize()
    service = MemoryService(store, NullProjection())
    for key in ("deploy-day", "decision:", "note:deploy-day"):
        with pytest.raises(ValueError, match="decision:<id> or constraint:<id>"):
            service.current_view(_writer(), "repo-a", key)


# -- as-of read agrees on every store, including after a retirement (D41) -----


def _as_of_view(backend: str, tmp_path: Path) -> dict[str, object]:
    from l9_graphite_memory.contracts import MemorySearchRequest

    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        service = MemoryService(store, NullProjection(), clock=SteppingClock())
        writer = _writer()
        maintainer = MemoryPrincipal(
            principal_id="maintainer",
            tenant_id="tenant-a",
            read_namespaces=("repo-a",),
            write_namespaces=("repo-a",),
            maintain_namespaces=("repo-a",),
        )
        first = service.write(writer, _decision("deploys run on friday"))
        assert first.record_id is not None
        a = first.record_id
        second = service.write(writer, _decision("deploys run on monday", corrects=a))
        assert second.record_id is not None
        b = second.record_id
        t1 = store.get_record(b).temporal.recorded_at
        # Maintenance retires B by superseding it with C (MAINTAIN, F06).
        retired = service.write(
            maintainer,
            _decision("deploys are paused").model_copy(update={"supersedes": (b,)}),
        )
        assert retired.superseded_record_ids == (b,)
        c = retired.record_id
        name = {a: "A", b: "B", c: "C"}

        def read(**selectors: object) -> dict[str, object]:
            receipt = service.search(
                writer,
                MemorySearchRequest(
                    query="deploy", namespaces=("repo-a",), tags=(STABLE_KEY,), **selectors
                ),
            )
            return {
                "canonicalization": receipt.selector_canonicalization,
                "order": [name[hit.record.record_id] for hit in receipt.hits],
                "pending": {
                    name[hit.record.record_id]: [
                        name[item] for item in pending_corrections(hit.matched_by)
                    ]
                    for hit in receipt.hits
                },
            }

        head_now = service.current_view(writer, "repo-a", STABLE_KEY)
        head_then = service.current_view(writer, "repo-a", STABLE_KEY, as_of=t1)
        return {
            "as_of_t1": read(as_of=t1),
            "now": read(),
            "head_then": None if head_then is None else name[head_then.record_id],
            "head_now": None if head_now is None else name[head_now.record_id],
        }
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_as_of_reads_the_chain_as_it_stood_after_a_retirement(tmp_path: Path, backend: str) -> None:
    view = _as_of_view(backend, tmp_path)
    # As of t1, B stood (retired only later) and corrected A.
    assert view["as_of_t1"] == {
        "canonicalization": "memory.search-selectors/v3",
        "order": ["B", "A"],
        "pending": {"B": [], "A": ["B"]},
    }
    assert view["head_then"] == "B"
    # Now B is retired: it is not returned, and it no longer marks A.
    assert view["now"]["canonicalization"] == "memory.search-selectors/v1"
    assert view["now"]["pending"] == {"C": [], "A": []}
    assert view["head_now"] == "C"


def test_as_of_agrees_on_every_backend(tmp_path: Path) -> None:
    views = {backend: _as_of_view(backend, tmp_path / backend) for backend in STORE_BACKENDS}
    reference = views["memory"]
    for backend, view in views.items():
        assert view == reference, backend


# -- F1: as-of keys on the state *at* T, so an archived record still reads ----


def _archive_view(backend: str, tmp_path: Path) -> dict[str, object]:
    from l9_graphite_memory.contracts import MemorySearchRequest

    store = make_store(backend, tmp_path)
    store.initialize()
    try:
        service = MemoryService(store, NullProjection(), clock=SteppingClock())
        writer = _writer()
        maintainer = MemoryPrincipal(
            principal_id="maintainer",
            tenant_id="tenant-a",
            read_namespaces=("repo-a",),
            write_namespaces=("repo-a",),
            maintain_namespaces=("repo-a",),
        )
        admin = MemoryPrincipal(
            principal_id="admin",
            tenant_id="tenant-a",
            read_namespaces=("*",),
            write_namespaces=("*",),
            is_admin=True,
        )
        a = service.write(writer, _decision("deploys run on friday")).record_id
        b = service.write(writer, _decision("deploys run on monday", corrects=a)).record_id
        assert a is not None and b is not None
        t1 = store.get_record(b).temporal.recorded_at
        # D-MAINT retirement archives B: ACTIVE -> ARCHIVED, superseded_at stays unset.
        service.transition_lifecycle(
            maintainer, "repo-a", record_ids=(b,), new_state=MemoryState.ARCHIVED, reason="retired"
        )
        archived = store.get_record(b)
        assert archived.state is MemoryState.ARCHIVED
        assert archived.temporal.superseded_at is None
        t2 = service.clock.now()
        # Governance restores B; the as-of read at t2 still sees it archived then.
        service.transition_lifecycle(
            admin, "repo-a", record_ids=(b,), new_state=MemoryState.ACTIVE, reason="restored"
        )
        name = {a: "A", b: "B"}

        def read(at: object) -> dict[str, object]:
            receipt = service.search(
                writer,
                MemorySearchRequest(
                    query="deploy", namespaces=("repo-a",), tags=(STABLE_KEY,), as_of=at
                ),
            )
            return {
                "order": [name[hit.record.record_id] for hit in receipt.hits],
                "pending": {
                    name[hit.record.record_id]: [
                        name[item] for item in pending_corrections(hit.matched_by)
                    ]
                    for hit in receipt.hits
                },
            }

        head = service.current_view(writer, "repo-a", STABLE_KEY, as_of=t1)
        return {
            "t1": read(t1),
            "t2": read(t2),
            "head_t1": None if head is None else name[head.record_id],
        }
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_as_of_returns_a_record_archived_since(tmp_path: Path, backend: str) -> None:
    view = _archive_view(backend, tmp_path)
    # As of t1 B stood and corrected A, though B was archived (and restored) later.
    assert view["t1"] == {"order": ["B", "A"], "pending": {"B": [], "A": ["B"]}}
    assert view["head_t1"] == "B"
    # As of t2 B was archived: it is not returned and marks nothing.
    assert view["t2"] == {"order": ["A"], "pending": {"A": []}}


def test_as_of_after_an_archive_agrees_on_every_backend(tmp_path: Path) -> None:
    views = {backend: _archive_view(backend, tmp_path / backend) for backend in STORE_BACKENDS}
    reference = views["memory"]
    for backend, view in views.items():
        assert view == reference, backend
