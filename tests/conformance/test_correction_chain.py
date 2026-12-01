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
from l9_graphite_memory.services.corrections import corrects_tag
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
