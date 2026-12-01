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


# ---------------------------------------------------------------------------
# Only the deadline defers: a real failure after expiry stays a failure
# ---------------------------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class _BrokenAfterExpiryStore(InMemoryRecordStore):
    """Search outlives the deadline, then fails for a reason that is not it."""

    def __init__(self, clock: _Clock) -> None:
        super().__init__()
        self.clock = clock

    def search_record_window(self, tenant_id, request, namespaces):  # type: ignore[no-untyped-def]
        self.clock.now += 10.0  # the deadline passes while the read runs...
        raise RuntimeError("connection lost")  # ...and the read fails on its own


def _search_request(query: str = "falcon"):
    from l9_graphite_memory.contracts import MemorySearchRequest

    return MemorySearchRequest(query=query, namespaces=(NAMESPACE,))


# A relationship question, so the classifier routes it to graph search.
_GRAPH_QUERY = "who is the owner of the falcon service"


def test_a_store_failure_after_expiry_stays_failed_with_its_own_error() -> None:
    from l9_graphite_memory.contracts.temporal import utc_now
    from l9_graphite_memory.retrieval.deadline import Deadline, active_deadline

    clock = _Clock()
    store = _BrokenAfterExpiryStore(clock)
    service = _service(store)
    with active_deadline(Deadline.after_ms(50, clock=clock)):
        receipt = service.retrieval.search(
            "tenant-a", _search_request(), (NAMESPACE,), now=utc_now()
        )
    assert receipt.status is OperationStatus.FAILED
    assert receipt.stores_failed[store.name] == "connection lost"


class _SleepsThenBreaksStore(InMemoryRecordStore):
    """Search runs past the real deadline, then fails for its own reason."""

    def search_record_window(self, tenant_id, request, namespaces):  # type: ignore[no-untyped-def]
        time.sleep(0.1)  # past a 50 ms deadline on the real clock
        raise RuntimeError("connection lost")


def test_hydrate_reports_a_post_expiry_store_failure_as_failed_not_deferred() -> None:
    service = _service(_SleepsThenBreaksStore())
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="falcon", namespaces=(NAMESPACE,), deadline_ms=50),
    )
    assert result.status is OperationStatus.FAILED
    assert not any("deadline" in warning for warning in result.warnings)


class _PinnedProjection:
    """One graph hit for a chosen record; reading it is where the test fails."""

    name = "pinned"
    capabilities: tuple[str, ...] = ("graph-search",)

    def __init__(self, clock: _Clock) -> None:
        from l9_graphite_memory.contracts import RetirementMode

        self.retirement_mode = RetirementMode.WITHDRAW
        self.clock = clock
        self.record_id = None

    def health(self):  # type: ignore[no-untyped-def]
        return {"healthy": True}

    def project(self, record):  # type: ignore[no-untyped-def]
        return {"locator": str(record.record_id)}

    def retire(self, record_id, namespace, *, locator=None, reason=""):  # type: ignore[no-untyped-def]
        return {"retired": True, "erased": False}

    def erase(self, record_id, namespace, *, locator=None):  # type: ignore[no-untyped-def]
        return {"erased": True}

    def search_strategy(self, strategy, query, namespaces, *, limit, tenant_id):  # type: ignore[no-untyped-def]
        from l9_graphite_memory.ports import ProjectionHit

        self.clock.now += 10.0  # the deadline passes after the hit is found
        return [ProjectionHit(record_id=self.record_id, score=0.9, excerpt="graph")]

    def search(self, query, namespaces, *, limit, tenant_id):  # type: ignore[no-untyped-def]
        return self.search_strategy(
            "graph-search", query, namespaces, limit=limit, tenant_id=tenant_id
        )


def _projection_service(clock: _Clock, read_error: Exception):
    store = InMemoryRecordStore()
    projection = _PinnedProjection(clock)
    service = MemoryService(store, projection)
    service.initialize()
    record_id = _write(service, "falcon graph note")
    projection.record_id = record_id

    def fail_read(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise read_error

    def window_moved_past(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        # The recency window no longer holds the record, so the planner must
        # read the projection hit from the store: the read under test.
        from l9_graphite_memory.ports.record_store import SearchCandidateWindow

        return SearchCandidateWindow(records=(), window=20, truncated=True)

    store.search_record_window = window_moved_past  # type: ignore[method-assign]
    store.get_record_for_tenant = fail_read  # type: ignore[method-assign]
    return service


def test_a_projection_read_failure_after_expiry_keeps_its_own_error() -> None:
    from l9_graphite_memory.contracts.temporal import utc_now
    from l9_graphite_memory.retrieval.deadline import Deadline, active_deadline

    clock = _Clock()
    service = _projection_service(clock, RuntimeError("connection lost"))
    with (
        active_deadline(Deadline.after_ms(50, clock=clock)),
        pytest.raises(RuntimeError, match="connection lost"),
    ):
        service.retrieval.search(
            "tenant-a", _search_request(_GRAPH_QUERY), (NAMESPACE,), now=utc_now()
        )


def test_a_projection_read_stopped_by_the_deadline_is_deferred() -> None:
    from l9_graphite_memory.contracts.temporal import utc_now
    from l9_graphite_memory.retrieval.deadline import Deadline, active_deadline

    clock = _Clock()
    service = _projection_service(clock, DeadlineExceeded("postgres query"))
    with active_deadline(Deadline.after_ms(50, clock=clock)):
        receipt = service.retrieval.search(
            "tenant-a", _search_request(_GRAPH_QUERY), (NAMESPACE,), now=utc_now()
        )
    assert receipt.status is OperationStatus.DEFERRED


def test_only_deadline_interrupts_are_recognized() -> None:
    import sqlite3

    from l9_graphite_memory.retrieval.deadline import (
        Deadline,
        active_deadline,
        is_deadline_interrupt,
    )

    class _PgError(Exception):
        def __init__(self, pgcode: str) -> None:
            super().__init__(pgcode)
            self.pgcode = pgcode

    interrupted = sqlite3.OperationalError("interrupted")
    canceled = _PgError("57014")
    assert is_deadline_interrupt(DeadlineExceeded("x"))
    # Without an active deadline nothing else counts as the deadline.
    assert not is_deadline_interrupt(interrupted)
    assert not is_deadline_interrupt(canceled)
    with active_deadline(Deadline.after_ms(1_000)):
        assert is_deadline_interrupt(interrupted)
        assert is_deadline_interrupt(canceled)
        assert not is_deadline_interrupt(sqlite3.OperationalError("database is locked"))
        assert not is_deadline_interrupt(_PgError("08006"))  # connection failure
        assert not is_deadline_interrupt(RuntimeError("connection lost"))
