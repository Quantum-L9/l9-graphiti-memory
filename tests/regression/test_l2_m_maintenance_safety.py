# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l2_m_maintenance_safety.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""Layer 2 lane M: maintenance must not retire, abort, or merge unsafely.

M-01  automatic supersede retired a distilled sentence because a sibling
      sentence of the same document shared its subject and predicate (ADR-071
      amendment, decision D2).
M-02  an exception outside the three caught error types aborted the run after
      earlier actions had committed, and no run receipt was persisted.
M-03  consolidation carried only the newest source's consent, so records held
      under different consent grants were silently merged.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    ConsentGrant,
    EvidenceKind,
    EvidenceRef,
    MaintenanceOperation,
    MaintenanceRequest,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
)
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.extraction.atomic import DeterministicAtomicExtractor
from l9_graphite_memory.extraction.distiller import SourceDistiller
from l9_graphite_memory.maintenance import MaintenanceService
from l9_graphite_memory.ports import Clock
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_store

BASE = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)
NAMESPACE = "repo-a"
DOC_A = "a" * 64
DOC_B = "b" * 64


class FrozenClock(Clock):
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, **delta: float) -> None:
        self._now = self._now + timedelta(**delta)


@pytest.fixture(params=("memory", "sqlite"))
def store(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield store
    store.close()


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(BASE)


@pytest.fixture
def service(store, clock) -> MemoryService:
    service = MemoryService(store, NullProjection(), clock=clock)
    service.initialize()
    return service


@pytest.fixture
def maintenance(service) -> MaintenanceService:
    return MaintenanceService(service)


@pytest.fixture
def writer() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="agent",
        tenant_id="tenant-a",
        read_namespaces=(NAMESPACE,),
        write_namespaces=(NAMESPACE,),
    )


@pytest.fixture
def maintainer() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="nightly-maintenance",
        tenant_id="tenant-a",
        read_namespaces=(NAMESPACE,),
        maintain_namespaces=(NAMESPACE,),
    )


def _assertion_write(
    service: MemoryService,
    principal: MemoryPrincipal,
    content: str,
    obj: str,
    *,
    valid_from: datetime,
    source_digest: str | None = None,
    extraction_method: str = "direct",
    source_id: str = "s",
):
    return service.write(
        principal,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            content=content,
            assertion=MemoryAssertion(subject="the deployment", predicate="is", object=obj),
            provenance=Provenance(
                source="observer",
                source_id=source_id,
                source_digest=source_digest,
                extraction_method=extraction_method,
            ),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.OBSERVATION,
                    description=f"observed by {source_id}",
                    source_id=source_id,
                ),
            ),
            valid_from=valid_from,
        ),
    )


def _run(maintenance, maintainer, **kwargs):
    return maintenance.run(maintainer, MaintenanceRequest(namespace=NAMESPACE, **kwargs))


def _state(store, record_id) -> MemoryState:
    record = store.get_record(record_id)
    assert record is not None
    return record.state


# -- M-01 -------------------------------------------------------------------


def test_m01_distilled_sibling_sentences_are_not_auto_superseded(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """The reported reproduction: two sentences of one document survive maintenance."""

    receipt = SourceDistiller(service).distill_text(
        writer,
        "The deployment is scheduled for Monday.\nThe deployment is complete.",
        source_id="notes.md",
        namespace=NAMESPACE,
    )
    record_ids = [item.record_id for item in receipt.write_receipts]
    assert len(record_ids) == 2 and all(record_ids)
    # Both are structured assertions on the same subject and predicate, which
    # is exactly the shape the supersede rule keys on.
    records = [store.get_record(record_id) for record_id in record_ids]
    assert {(r.assertion.subject, r.assertion.predicate) for r in records} == {
        ("The deployment", "is")
    }

    clock.advance(hours=1)
    run = _run(maintenance, maintainer)

    assert not [a for a in run.actions if a.operation is MaintenanceOperation.SUPERSEDE]
    for record_id in record_ids:
        assert _state(store, record_id) is MemoryState.ACTIVE


def test_m01_same_source_document_is_never_auto_superseded(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """D2(a): explicit times do not matter when both records share a source digest."""

    earlier = _assertion_write(
        service,
        writer,
        "the deployment is pending",
        "pending",
        valid_from=BASE - timedelta(days=2),
        source_digest=DOC_A,
    )
    later = _assertion_write(
        service,
        writer,
        "the deployment is complete",
        "complete",
        valid_from=BASE - timedelta(days=1),
        source_digest=DOC_A,
    )

    clock.advance(hours=1)
    run = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))

    assert not run.actions
    assert _state(store, earlier.record_id) is MemoryState.ACTIVE
    assert _state(store, later.record_id) is MemoryState.ACTIVE


def test_m01_deterministic_extractions_from_different_documents_are_not_superseded(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """D2(b): a deterministic-extractor assertion carries no stated valid_from."""

    method = DeterministicAtomicExtractor.name
    earlier = _assertion_write(
        service,
        writer,
        "the deployment is pending",
        "pending",
        valid_from=BASE - timedelta(days=2),
        source_digest=DOC_A,
        extraction_method=method,
    )
    later = _assertion_write(
        service,
        writer,
        "the deployment is complete",
        "complete",
        valid_from=BASE - timedelta(days=1),
        source_digest=DOC_B,
        extraction_method=method,
    )

    clock.advance(hours=1)
    run = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))

    assert not run.actions
    assert _state(store, earlier.record_id) is MemoryState.ACTIVE
    assert _state(store, later.record_id) is MemoryState.ACTIVE


def test_m01_deterministic_lineage_survives_dedupe_then_supersede(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """A dedupe-derived record keeps its sources' extractor lineage (D1 + D2)."""

    distiller = SourceDistiller(service)
    text = "The deployment is scheduled for Monday."
    first = distiller.distill_text(writer, text, source_id="v1", namespace=NAMESPACE)
    # Same sentence from a revised source: a new idempotency key, so a second
    # record with identical content -- the D1 duplicate dedupe must merge.
    second = distiller.distill_text(writer, text + "\n", source_id="v2", namespace=NAMESPACE)
    later = SourceDistiller(service).distill_text(
        writer, "The deployment is complete.", source_id="v3", namespace=NAMESPACE
    )
    ids = [
        first.write_receipts[0].record_id,
        second.write_receipts[0].record_id,
        later.write_receipts[0].record_id,
    ]
    assert all(ids) and len(set(ids)) == 3

    clock.advance(hours=1)
    run = _run(
        maintenance,
        maintainer,
        operations=(MaintenanceOperation.DEDUPE, MaintenanceOperation.SUPERSEDE),
    )
    dedupes = [a for a in run.applied_actions if a.operation is MaintenanceOperation.DEDUPE]
    assert len(dedupes) == 1
    derived = dedupes[0].result_record_id
    assert derived is not None

    clock.advance(hours=1)
    second_run = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))
    assert not second_run.actions
    assert _state(store, derived) is MemoryState.ACTIVE
    assert _state(store, ids[2]) is MemoryState.ACTIVE


def test_m01_agent_facts_with_explicit_times_still_auto_supersede(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """D2 keeps today's behaviour for explicitly timed, independent agent facts."""

    earlier = _assertion_write(
        service,
        writer,
        "the deployment is pending",
        "pending",
        valid_from=BASE - timedelta(days=2),
        source_id="agent-1",
    )
    later = _assertion_write(
        service,
        writer,
        "the deployment is complete",
        "complete",
        valid_from=BASE - timedelta(days=1),
        source_id="agent-2",
    )

    clock.advance(hours=1)
    run = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))

    supersedes = [a for a in run.applied_actions if a.operation is MaintenanceOperation.SUPERSEDE]
    assert len(supersedes) == 1
    assert supersedes[0].superseded_record_ids == (earlier.record_id,)
    assert _state(store, earlier.record_id) is MemoryState.SUPERSEDED
    assert _state(store, later.record_id) is MemoryState.ACTIVE


# -- M-02 -------------------------------------------------------------------


def test_m02_unexpected_exception_is_a_recorded_failure_not_an_abort(
    service, store, maintenance, writer, maintainer, clock, monkeypatch
) -> None:
    """A non-domain exception fails one action; the run receipt is still saved."""

    write_kwargs = {"source_id": "x"}
    for content in ("identical content", "identical content"):
        service.write(
            writer,
            MemoryWriteRequest(
                namespace=NAMESPACE,
                content=content,
                provenance=Provenance(source="observer", **write_kwargs),
                valid_from=BASE,
            ),
        )
    _assertion_write(
        service,
        writer,
        "the deployment is pending",
        "pending",
        valid_from=BASE - timedelta(days=2),
        source_id="agent-1",
    )
    _assertion_write(
        service,
        writer,
        "the deployment is complete",
        "complete",
        valid_from=BASE - timedelta(days=1),
        source_id="agent-2",
    )

    def explode(*_args, **_kwargs):
        raise ProjectionError("projection backend unavailable")

    monkeypatch.setattr(service, "transition_lifecycle", explode)

    clock.advance(hours=1)
    run = _run(
        maintenance,
        maintainer,
        operations=(MaintenanceOperation.DEDUPE, MaintenanceOperation.SUPERSEDE),
    )

    assert run.status is OperationStatus.PARTIAL
    assert any("projection backend unavailable" in failure for failure in run.failures)
    # The dedupe committed before the failure and is reported as applied.
    assert [a.operation for a in run.applied_actions] == [MaintenanceOperation.DEDUPE]
    # The ledger holds the run, so the applied digest is not replanned...
    applied = store.find_maintenance_action_digests("tenant-a", NAMESPACE)
    assert run.applied_actions[0].action_digest in applied
    # ...and the failed supersede is planned again once the fault clears.
    monkeypatch.undo()
    clock.advance(hours=1)
    retry = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))
    assert [a.operation for a in retry.applied_actions] == [MaintenanceOperation.SUPERSEDE]


def test_m02_receipt_is_persisted_even_when_every_action_fails(
    service, store, maintenance, writer, maintainer, clock, monkeypatch
) -> None:
    _assertion_write(
        service,
        writer,
        "the deployment is pending",
        "pending",
        valid_from=BASE - timedelta(days=2),
        source_id="agent-1",
    )
    _assertion_write(
        service,
        writer,
        "the deployment is complete",
        "complete",
        valid_from=BASE - timedelta(days=1),
        source_id="agent-2",
    )

    def explode(*_args, **_kwargs):
        raise ValueError("unexpected")

    monkeypatch.setattr(service, "transition_lifecycle", explode)
    saved = []
    original = store.save_maintenance_run

    def spy(receipt):
        saved.append(receipt)
        return original(receipt)

    monkeypatch.setattr(store, "save_maintenance_run", spy)

    clock.advance(hours=1)
    run = _run(maintenance, maintainer, operations=(MaintenanceOperation.SUPERSEDE,))

    assert run.status is OperationStatus.PARTIAL
    assert run.failures and "unexpected" in run.failures[0]
    assert [item.run_id for item in saved] == [run.run_id]


# -- M-03 -------------------------------------------------------------------


def _consent(source: str) -> ConsentGrant:
    return ConsentGrant(
        subject_id="user-1",
        namespace=NAMESPACE,
        purpose=f"remember preferences ({source})",
        evidence=EvidenceRef(
            kind=EvidenceKind.EXPLICIT,
            description="user granted consent",
            source_id=source,
        ),
        granted_at=BASE - timedelta(days=1),
    )


def _preference(service, principal, consent: ConsentGrant, source_id: str):
    receipt = service.write(
        principal,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            memory_class=MemoryClass.PREFERENCE,
            content="user-1 prefers concise answers",
            assertion=MemoryAssertion(
                subject="user-1", predicate="prefers", object="concise answers"
            ),
            provenance=Provenance(source="test", source_id=source_id),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.EXPLICIT,
                    description="explicit preference",
                    source_id=source_id,
                ),
            ),
            valid_from=BASE,
            consent=consent,
        ),
    )
    assert receipt.record_id is not None, receipt
    return receipt


def test_m03_records_under_different_consent_are_not_consolidated(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    first = _preference(service, writer, _consent("form-1"), "m-1")
    second = _preference(service, writer, _consent("form-2"), "m-2")

    clock.advance(hours=1)
    run = _run(
        maintenance,
        maintainer,
        operations=(MaintenanceOperation.DEDUPE, MaintenanceOperation.REFINE),
    )

    assert not run.applied_actions
    refused = [a for a in run.actions if a.details.get("outcome") == "consent_mismatch"]
    assert len(refused) == 1
    assert set(refused[0].source_record_ids) == {first.record_id, second.record_id}
    assert refused[0].superseded_record_ids == ()
    assert set(run.escalated_record_ids) == {first.record_id, second.record_id}
    assert _state(store, first.record_id) is MemoryState.ACTIVE
    assert _state(store, second.record_id) is MemoryState.ACTIVE

    # Unapplied: reported again on the next run until a person decides.
    clock.advance(hours=1)
    again = _run(
        maintenance,
        maintainer,
        operations=(MaintenanceOperation.DEDUPE, MaintenanceOperation.REFINE),
    )
    assert [a.details.get("outcome") for a in again.actions] == ["consent_mismatch"]


def test_m03_records_under_identical_consent_still_merge(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """D1 must keep working: identical duplicates with identical consent merge."""

    consent = _consent("form-1")
    first = _preference(service, writer, consent, "m-1")
    second = _preference(service, writer, consent, "m-2")

    clock.advance(hours=1)
    run = _run(maintenance, maintainer, operations=(MaintenanceOperation.DEDUPE,))

    assert [a.operation for a in run.applied_actions] == [MaintenanceOperation.DEDUPE]
    derived = store.get_record(run.applied_actions[0].result_record_id)
    assert derived is not None and derived.consent == consent
    assert _state(store, first.record_id) is MemoryState.SUPERSEDED
    assert _state(store, second.record_id) is MemoryState.SUPERSEDED
