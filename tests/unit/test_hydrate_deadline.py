# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_hydrate_deadline.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.3.0
#   updated: 2026-12-01

"""M-G hydrate extension: deadline, per-class sections, dropped ids, attribution.

An expired deadline yields ``OperationStatus.DEFERRED`` with what was served and
the ids that were not, never an empty success (L9-UNKNOWN-001). A request
without ``deadline_ms`` is unchanged.
"""

from __future__ import annotations

import time
from datetime import datetime

import pytest
from pydantic import ValidationError

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
)
from l9_graphite_memory.retrieval import deadline as deadline_module
from l9_graphite_memory.retrieval.deadline import DeadlineExceeded, current_deadline
from l9_graphite_memory.services import MemoryService

NAMESPACE = "shared"


class _SlowStore(InMemoryRecordStore):
    """A store whose search takes ``delay`` seconds but honours the deadline.

    Like the real stores (Postgres statement timeout, SQLite progress handler),
    it stops as soon as the active deadline passes instead of running on.
    """

    def __init__(self, delay: float) -> None:
        super().__init__()
        self.delay = delay

    def search_record_window(self, tenant_id, request, namespaces):  # type: ignore[no-untyped-def]
        finish = time.monotonic() + self.delay
        while time.monotonic() < finish:
            deadline = current_deadline()
            if deadline is not None and deadline.expired():
                raise DeadlineExceeded("store query")
            time.sleep(0.005)
        return super().search_record_window(tenant_id, request, namespaces)


def _principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="tenant-a-agent",
        tenant_id="tenant-a",
        read_namespaces=(NAMESPACE,),
        write_namespaces=(NAMESPACE,),
        maintain_namespaces=(NAMESPACE,),
    )


def _service(store: InMemoryRecordStore | None = None) -> MemoryService:
    service = MemoryService(store or InMemoryRecordStore(), NullProjection())
    service.initialize()
    return service


def _write(
    service: MemoryService,
    content: str,
    *,
    memory_class: MemoryClass = MemoryClass.SEMANTIC,
    agent: str | None = "agent-one",
):
    return service.write(
        _principal(),
        MemoryWriteRequest(
            namespace=NAMESPACE,
            content=content,
            memory_class=memory_class,
            provenance=Provenance(source="m-g-test", source_agent_id=agent),
        ),
    ).record_id


# ---------------------------------------------------------------------------
# Deadline
# ---------------------------------------------------------------------------


def test_a_slow_store_yields_deferred_inside_the_deadline() -> None:
    store = _SlowStore(delay=2.0)
    service = _service(store)
    _write(service, "falcon migration note")
    started = time.monotonic()
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="falcon", namespaces=(NAMESPACE,), deadline_ms=100),
    )
    elapsed = time.monotonic() - started
    assert result.status is OperationStatus.DEFERRED
    assert elapsed < 1.0, f"hydrate ran {elapsed:.2f}s past a 100 ms deadline"
    assert result.deadline_ms == 100
    # Nothing was served, and the result says so: never an empty success.
    assert all(not section.record_ids for section in result.sections)
    assert any("deadline of 100 ms expired" in warning for warning in result.warnings)


def test_without_a_deadline_the_same_store_completes() -> None:
    store = _SlowStore(delay=0.05)
    service = _service(store)
    record_id = _write(service, "falcon migration note")
    result = service.hydrate(_principal(), HydrationRequest(task="falcon", namespaces=(NAMESPACE,)))
    assert result.status is OperationStatus.COMPLETE
    assert result.deadline_ms is None
    assert [rid for section in result.sections for rid in section.record_ids] == [record_id]
    assert result.warnings == ()


def test_deadline_expiring_mid_allocation_serves_part_and_names_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service()
    ids = [_write(service, f"falcon note {index}") for index in range(4)]
    # Expire after the second per-record check: the first served records stay
    # served, every later one is named as dropped.
    calls = {"n": 0}
    real = deadline_module.deadline_expired

    def expire_after_two() -> bool:
        if current_deadline() is None:
            return real()
        calls["n"] += 1
        return calls["n"] > 2

    monkeypatch.setattr("l9_graphite_memory.retrieval.budget.deadline_expired", expire_after_two)
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="falcon", namespaces=(NAMESPACE,), deadline_ms=60_000),
    )
    assert result.status is OperationStatus.DEFERRED
    (section,) = result.sections
    assert len(section.record_ids) == 2
    assert len(section.dropped_record_ids) == 2
    assert set(section.record_ids) | set(section.dropped_record_ids) == set(ids)
    assert any("2 matching record(s) reached were not served" in w for w in result.warnings)


def test_a_generous_deadline_is_not_deferred() -> None:
    service = _service()
    _write(service, "falcon note")
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="falcon", namespaces=(NAMESPACE,), deadline_ms=60_000),
    )
    assert result.status is OperationStatus.COMPLETE
    assert result.deadline_ms == 60_000


def test_deadline_bounds_are_validated() -> None:
    for bad in (0, 120_001):
        with pytest.raises(ValidationError):
            HydrationRequest(task="t", deadline_ms=bad)


# ---------------------------------------------------------------------------
# Sections, dropped ids, attribution
# ---------------------------------------------------------------------------


def test_sections_restrict_the_search_and_every_requested_class_is_returned() -> None:
    service = _service()
    decision = _write(service, "falcon decision text", memory_class=MemoryClass.DECISION)
    _write(service, "falcon semantic text", memory_class=MemoryClass.SEMANTIC)
    result = service.hydrate(
        _principal(),
        HydrationRequest(
            task="falcon",
            namespaces=(NAMESPACE,),
            sections=(MemoryClass.DECISION, MemoryClass.CONSTRAINT),
        ),
    )
    by_class = {section.memory_class: section for section in result.sections}
    assert set(by_class) == {MemoryClass.DECISION, MemoryClass.CONSTRAINT}
    assert by_class[MemoryClass.DECISION].record_ids == (decision,)
    # Requested but empty: present, explicit, nothing served or dropped.
    empty = by_class[MemoryClass.CONSTRAINT]
    assert empty.record_ids == () and empty.dropped_record_ids == () and empty.content == ""


def test_sections_must_be_a_subset_of_memory_classes() -> None:
    with pytest.raises(ValidationError, match="subset of memory_classes"):
        HydrationRequest(
            task="t",
            memory_classes=(MemoryClass.DECISION,),
            sections=(MemoryClass.SEMANTIC,),
        )
    request = HydrationRequest(
        task="t",
        memory_classes=(MemoryClass.DECISION, MemoryClass.SEMANTIC),
        sections=(MemoryClass.DECISION, MemoryClass.DECISION),
    )
    assert request.sections == (MemoryClass.DECISION,)
    assert request.search_memory_classes() == (MemoryClass.DECISION,)


def test_budget_drops_are_named_per_section() -> None:
    service = _service()
    short = _write(service, "falcon short note", memory_class=MemoryClass.DECISION)
    longs = [_write(service, f"falcon long note {index} " + "padding " * 300) for index in range(2)]
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="falcon", namespaces=(NAMESPACE,), token_budget=128),
    )
    by_class = {section.memory_class: section for section in result.sections}
    assert by_class[MemoryClass.DECISION].record_ids == (short,)
    semantic = by_class[MemoryClass.SEMANTIC]
    assert semantic.record_ids == ()
    assert set(semantic.dropped_record_ids) == set(longs)
    assert result.status is OperationStatus.COMPLETE


def test_each_served_record_is_attributed() -> None:
    service = _service()
    record_id = _write(service, "falcon note", agent="agent-two")
    result = service.hydrate(_principal(), HydrationRequest(task="falcon", namespaces=(NAMESPACE,)))
    (section,) = result.sections
    (attribution,) = section.attributions
    record = service.get(_principal(), record_id)
    assert record is not None
    assert attribution.record_id == record_id
    assert attribution.author == "agent-two"
    assert attribution.recorded_at == record.temporal.recorded_at
    assert isinstance(attribution.recorded_at, datetime)
    assert attribution.effective_trust == pytest.approx(record.provenance.source_trust)
