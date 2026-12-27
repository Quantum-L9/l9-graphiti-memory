# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_hydrate_never_serves_corrected_without_correction.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-27

"""Hydrate serves a corrected record only behind its correction (ADR-008).

Search ranks an active correction above the record it corrects. The budget
allocator re-sorted the hits by class and score, so a more relevant wrong
record was served first and its correction could be dropped for budget.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    HydrationRequest,
    HydrationResult,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.retrieval.deadline import DeadlineExceeded
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import corrects_tag
from tests.conftest import STORE_BACKENDS, make_store

TASK = "adapter tests import mode prepend"
WRONG = "adapter tests import mode prepend"
SHORT = "adapter import mode is importlib"
#: About 170 estimated tokens: over the smallest budget hydrate accepts (128).
LONG = "adapter import mode is importlib. " + "The project file sets it once for every suite. " * 12

WRITER = MemoryPrincipal(
    principal_id="writer",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
)


@pytest.fixture(params=STORE_BACKENDS)
def service(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield MemoryService(store, NullProjection())
    store.close()


def _write(
    service: MemoryService,
    content: str,
    *,
    corrects: tuple[UUID, ...] = (),
    memory_class: MemoryClass = MemoryClass.INSIGHT,
) -> UUID:
    receipt = service.write(
        WRITER,
        MemoryWriteRequest(
            namespace="repo-a",
            content=content,
            memory_class=memory_class,
            references=corrects,
            tags=tuple(corrects_tag(item) for item in corrects),
            provenance=Provenance(source="test"),
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED, receipt
    assert receipt.record_id is not None
    return receipt.record_id


def _hydrate(service: MemoryService, **kwargs) -> HydrationResult:
    return service.hydrate(WRITER, HydrationRequest(task=TASK, namespaces=("repo-a",), **kwargs))


def _served(result: HydrationResult) -> list[UUID]:
    return [item for section in result.sections for item in section.record_ids]


def _dropped(result: HydrationResult) -> list[UUID]:
    return [item for section in result.sections for item in section.dropped_record_ids]


def test_the_correction_is_served_before_a_more_relevant_wrong_record(service) -> None:
    wrong = _write(service, WRONG)
    correction = _write(service, SHORT, corrects=(wrong,))
    hits = service.search(WRITER, MemorySearchRequest(query=TASK, namespaces=("repo-a",))).hits
    scores = {hit.record.record_id: hit.score for hit in hits}
    assert scores[wrong] > scores[correction]  # the case the re-sort got wrong

    result = _hydrate(service)

    assert _served(result) == [correction, wrong]
    assert any(
        warning.startswith(f"superseded-pending: record {wrong} ") for warning in result.warnings
    )


def test_a_wrong_record_is_withheld_when_its_correction_does_not_fit(service) -> None:
    wrong = _write(service, WRONG)
    correction = _write(service, LONG, corrects=(wrong,))

    result = _hydrate(service, token_budget=128)

    assert _served(result) == []
    assert set(_dropped(result)) == {wrong, correction}
    assert any(
        warning.startswith(f"withheld: record {wrong} is corrected by {correction}")
        for warning in result.warnings
    )


def test_a_wrong_record_is_withheld_when_its_correction_is_outside_the_request(service) -> None:
    wrong = _write(service, WRONG)
    correction = _write(service, SHORT, corrects=(wrong,), memory_class=MemoryClass.DECISION)

    result = _hydrate(service, memory_classes=(MemoryClass.INSIGHT,))

    assert _served(result) == []
    assert _dropped(result) == [wrong]
    assert any(str(correction) in warning for warning in result.warnings)
    assert not any("token budget" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    ("wrong_class", "correction_class", "both_served"),
    [
        (MemoryClass.INSIGHT, MemoryClass.DECISION, True),
        # Sections come in class order, so this correction would be read second.
        (MemoryClass.DECISION, MemoryClass.INSIGHT, False),
    ],
)
def test_across_classes_the_correction_is_read_first(
    service, wrong_class, correction_class, both_served
) -> None:
    wrong = _write(service, WRONG, memory_class=wrong_class)
    correction = _write(service, SHORT, corrects=(wrong,), memory_class=correction_class)

    assert _served(_hydrate(service)) == ([correction, wrong] if both_served else [correction])


def test_a_chain_is_served_from_its_head(service) -> None:
    first = _write(service, WRONG)
    second = _write(service, "adapter tests import mode append", corrects=(first,))
    head = _write(service, SHORT, corrects=(second, first))

    assert _served(_hydrate(service)) == [head, second, first]


def test_a_chain_whose_head_does_not_fit_serves_none_of_it(service) -> None:
    first = _write(service, WRONG)
    second = _write(service, "adapter tests import mode append", corrects=(first,))
    head = _write(service, LONG, corrects=(second,))
    other = _write(service, "adapter tests run from the root")

    result = _hydrate(service, token_budget=128)

    assert _served(result) == [other]
    assert set(_dropped(result)) == {first, second, head}


def test_a_read_of_an_earlier_time_still_serves_the_record(service) -> None:
    wrong = _write(service, WRONG)
    before = datetime.now(timezone.utc)
    _write(service, SHORT, corrects=(wrong,))

    result = _hydrate(service, valid_at=before)

    assert _served(result) == [wrong]
    assert any(
        warning.startswith(f"superseded-pending: record {wrong} ") for warning in result.warnings
    )


def test_a_deadline_during_the_correction_lookup_is_not_an_error(service, monkeypatch) -> None:
    wrong = _write(service, WRONG)
    _write(service, SHORT, corrects=(wrong,), memory_class=MemoryClass.DECISION)

    def out_of_time(*_args) -> None:
        raise DeadlineExceeded("store query")

    monkeypatch.setattr(service.store, "get_record_for_tenant", out_of_time)
    result = _hydrate(service, memory_classes=(MemoryClass.INSIGHT,))

    assert _served(result) == []
    assert _dropped(result) == [wrong]
