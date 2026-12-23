# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l2_smi_curation_integrity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-21

"""Layer 2 lane SMI: curation must keep repository scope and evidence honest.

Source-grounded probes required by the State–Memory Integration mandate (M4)
before organization-wide curation is relied on. Since ADR-111 every repository
writes one organization namespace and carries its identity in
``provenance.repository``, so curation that ignores that field can merge or
retire facts about different repositories.

SMI-D1  dedupe grouped by (class, digest) only: identical words written for two
        repositories merged, and the derived record carried no repository.
SMI-D2  supersede grouped by (subject, predicate) only: repository B's later fact
        retired repository A's different fact.
SMI-D2r refine grouped by (subject, predicate, object) only: corroboration from
        two repositories merged into one unscoped record.
SMI-D3  the distill idempotency key ignored the repository, so the same text
        distilled for a second repository wrote nothing.
SMI-D4  promotion counted ``len(supporting_record_ids)``: one id three times, or
        the promoted record itself, qualified as three supporters.
SMI-D5  ``test_success_count`` was a caller integer nothing verified.
SMI-D9  an apply run whose every real action failed reported APPLIED when any
        held, deferred or consent-refused action was also reported.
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
    MaintenanceStatus,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    PromotionRequest,
    Provenance,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.extraction.distiller import SourceDistiller
from l9_graphite_memory.maintenance import MaintenanceService
from l9_graphite_memory.ports import Clock
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_store

BASE = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)
NAMESPACE = "quantum-l9"
REPO_A = "Quantum-L9/repo-a"
REPO_B = "Quantum-L9/repo-b"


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
        promote_namespaces=(NAMESPACE,),
    )


@pytest.fixture
def maintainer() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="nightly-maintenance",
        tenant_id="tenant-a",
        read_namespaces=(NAMESPACE,),
        maintain_namespaces=(NAMESPACE,),
    )


def write(
    service: MemoryService,
    principal: MemoryPrincipal,
    content: str,
    *,
    repository: str | None,
    source_id: str = "s",
    assertion: MemoryAssertion | None = None,
    valid_from: datetime | None = None,
    memory_class: MemoryClass = MemoryClass.OBSERVATION,
    evidence_kind: EvidenceKind = EvidenceKind.OBSERVATION,
    consent: ConsentGrant | None = None,
):
    return service.write(
        principal,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            memory_class=memory_class,
            content=content,
            assertion=assertion,
            provenance=Provenance(source="observer", source_id=source_id, repository=repository),
            evidence=(
                EvidenceRef(
                    kind=evidence_kind,
                    description=f"observed by {source_id}",
                    source_id=source_id,
                ),
            ),
            valid_from=valid_from or BASE,
            consent=consent,
        ),
    )


def run(maintenance: MaintenanceService, principal: MemoryPrincipal, *operations):
    return maintenance.run(
        principal,
        MaintenanceRequest(namespace=NAMESPACE, operations=operations, reason="smi probe"),
    )


def state(store, record_id) -> MemoryState:
    return store.get_record(record_id).state


# -- SMI-D1 dedupe -----------------------------------------------------------------


def test_dedupe_never_merges_identical_words_from_two_repositories(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    a = write(service, writer, "the default branch is protected", repository=REPO_A)
    b = write(service, writer, "the default branch is protected", repository=REPO_B)

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE)

    assert receipt.applied_actions == ()
    assert state(store, a.record_id) is MemoryState.ACTIVE
    assert state(store, b.record_id) is MemoryState.ACTIVE
    for repository in (REPO_A, REPO_B):
        hits = service.search(
            writer,
            MemorySearchRequest(
                query="default branch protected", namespaces=(NAMESPACE,), repository=repository
            ),
        ).hits
        assert len(hits) == 1, repository


def test_dedupe_within_one_repository_keeps_its_repository(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    first = write(
        service, writer, "the default branch is protected", repository=REPO_A, source_id="a"
    )
    second = write(
        service, writer, "the default branch is protected", repository=REPO_A, source_id="b"
    )

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE)

    assert len(receipt.applied_actions) == 1
    derived = store.get_record(receipt.applied_actions[0].result_record_id)
    assert set(derived.supersedes) == {first.record_id, second.record_id}
    assert derived.provenance.repository == REPO_A
    hits = service.search(
        writer,
        MemorySearchRequest(
            query="default branch protected", namespaces=(NAMESPACE,), repository=REPO_A
        ),
    ).hits
    assert [hit.record.record_id for hit in hits] == [derived.record_id]


def test_records_without_repository_still_deduplicate(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """Legacy records (no repository) keep the behaviour they had."""

    write(service, writer, "legacy duplicate fact", repository=None, source_id="a")
    write(service, writer, "legacy duplicate fact", repository=None, source_id="b")

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE)

    assert len(receipt.applied_actions) == 1


# -- SMI-D2 supersede ---------------------------------------------------------------


def test_supersede_never_retires_another_repositorys_fact(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    a = write(
        service,
        writer,
        "the release runner is c1",
        repository=REPO_A,
        assertion=MemoryAssertion(subject="release runner", predicate="is", object="c1"),
        valid_from=BASE,
    )
    b = write(
        service,
        writer,
        "the release runner is c2",
        repository=REPO_B,
        assertion=MemoryAssertion(subject="release runner", predicate="is", object="c2"),
        valid_from=BASE + timedelta(days=1),
    )

    clock.advance(days=2)
    run(maintenance, maintainer, MaintenanceOperation.SUPERSEDE)

    assert state(store, a.record_id) is MemoryState.ACTIVE
    assert state(store, b.record_id) is MemoryState.ACTIVE


def test_supersede_within_one_repository_still_applies(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    earlier = write(
        service,
        writer,
        "the release runner is c1",
        repository=REPO_A,
        assertion=MemoryAssertion(subject="release runner", predicate="is", object="c1"),
        valid_from=BASE,
    )
    later = write(
        service,
        writer,
        "the release runner is c2",
        repository=REPO_A,
        assertion=MemoryAssertion(subject="release runner", predicate="is", object="c2"),
        valid_from=BASE + timedelta(days=1),
    )

    clock.advance(days=2)
    run(maintenance, maintainer, MaintenanceOperation.SUPERSEDE)

    assert state(store, earlier.record_id) is MemoryState.SUPERSEDED
    assert state(store, later.record_id) is MemoryState.ACTIVE


# -- SMI-D2r refine -----------------------------------------------------------------


def test_refine_never_merges_corroboration_across_repositories(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    assertion = MemoryAssertion(subject="ci runner", predicate="uses", object="ubuntu")
    a = write(service, writer, "ci runner uses ubuntu", repository=REPO_A, assertion=assertion)
    b = write(
        service, writer, "the CI runner is using ubuntu", repository=REPO_B, assertion=assertion
    )

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.REFINE)

    assert receipt.applied_actions == ()
    assert state(store, a.record_id) is MemoryState.ACTIVE
    assert state(store, b.record_id) is MemoryState.ACTIVE


def test_refine_within_one_repository_keeps_its_repository(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    assertion = MemoryAssertion(subject="ci runner", predicate="uses", object="ubuntu")
    write(service, writer, "ci runner uses ubuntu", repository=REPO_A, assertion=assertion)
    write(service, writer, "the CI runner is using ubuntu", repository=REPO_A, assertion=assertion)

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.REFINE)

    assert len(receipt.applied_actions) == 1
    derived = store.get_record(receipt.applied_actions[0].result_record_id)
    assert derived.provenance.repository == REPO_A


# -- SMI-D3 distill -----------------------------------------------------------------


def test_distilling_the_same_text_for_a_second_repository_writes_it(service, writer) -> None:
    distiller = SourceDistiller(service)
    text = "The staging cluster runs on Hetzner."
    first = distiller.distill_text(
        writer, text, namespace=NAMESPACE, source_id="doc", repository=REPO_A
    )
    second = distiller.distill_text(
        writer, text, namespace=NAMESPACE, source_id="doc", repository=REPO_B
    )

    assert first.written_count >= 1
    assert second.written_count >= 1
    again = distiller.distill_text(
        writer, text, namespace=NAMESPACE, source_id="doc", repository=REPO_A
    )
    assert again.written_count == 0


# -- SMI-D4 / SMI-D5 promotion -------------------------------------------------------


def test_one_supporter_repeated_three_times_does_not_promote(service, writer) -> None:
    claim = write(service, writer, "retry with backoff fixes flaky pulls", repository=REPO_A)
    support = write(service, writer, "retry fixed the flaky pull", repository=REPO_A, source_id="x")

    with pytest.raises(AuthorizationError, match="promotion denied"):
        service.promote(
            writer,
            PromotionRequest(
                record_id=claim.record_id,
                target_class=MemoryClass.SEMANTIC,
                supporting_record_ids=(support.record_id,) * 3,
                reason="one proof three times",
            ),
        )


def test_the_promoted_record_does_not_support_itself(service, writer) -> None:
    claim = write(service, writer, "retry with backoff fixes flaky pulls", repository=REPO_A)
    other = write(service, writer, "retry fixed one flaky pull", repository=REPO_A, source_id="x")
    third = write(
        service, writer, "retry fixed another flaky pull", repository=REPO_A, source_id="y"
    )

    with pytest.raises(AuthorizationError, match="promotion denied"):
        service.promote(
            writer,
            PromotionRequest(
                record_id=claim.record_id,
                target_class=MemoryClass.SEMANTIC,
                supporting_record_ids=(claim.record_id, other.record_id, third.record_id),
                reason="self support",
            ),
        )


def test_three_copies_of_one_proof_do_not_promote(service, writer) -> None:
    claim = write(service, writer, "retry with backoff fixes flaky pulls", repository=REPO_A)
    copies = [
        write(service, writer, "retry fixed the flaky pull", repository=REPO_A, source_id=f"c{n}")
        for n in range(3)
    ]

    with pytest.raises(AuthorizationError, match="promotion denied"):
        service.promote(
            writer,
            PromotionRequest(
                record_id=claim.record_id,
                target_class=MemoryClass.SEMANTIC,
                supporting_record_ids=tuple(item.record_id for item in copies),
                reason="one proof written three times",
            ),
        )


def test_superseded_supporters_do_not_count(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """A consolidated original and the record that consolidated it are one."""

    claim = write(service, writer, "retry with backoff fixes flaky pulls", repository=REPO_A)
    first = write(service, writer, "retry fixed pull one", repository=REPO_A, source_id="a")
    second = write(service, writer, "retry fixed pull one", repository=REPO_A, source_id="b")
    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE)
    derived = receipt.applied_actions[0].result_record_id

    with pytest.raises(AuthorizationError, match="promotion denied"):
        service.promote(
            writer,
            PromotionRequest(
                record_id=claim.record_id,
                target_class=MemoryClass.SEMANTIC,
                supporting_record_ids=(first.record_id, second.record_id, derived),
                reason="originals and their consolidation",
            ),
        )


def test_three_distinct_active_supporters_still_promote(service, writer) -> None:
    claim = write(service, writer, "retry with backoff fixes flaky pulls", repository=REPO_A)
    supporters = [
        write(service, writer, f"retry fixed flaky pull {n}", repository=REPO_A, source_id=f"s{n}")
        for n in range(3)
    ]

    receipt = service.promote(
        writer,
        PromotionRequest(
            record_id=claim.record_id,
            target_class=MemoryClass.SEMANTIC,
            supporting_record_ids=tuple(item.record_id for item in supporters),
            reason="three independent observations",
        ),
    )
    assert receipt.record_id != claim.record_id


def test_an_unverified_test_success_count_does_not_promote_a_procedure(service, writer) -> None:
    claim = write(service, writer, "pin the runner image to stop drift", repository=REPO_A)

    with pytest.raises(AuthorizationError, match="promotion denied"):
        service.promote(
            writer,
            PromotionRequest(
                record_id=claim.record_id,
                target_class=MemoryClass.PROCEDURAL,
                test_success_count=3,
                reason="caller says three tests passed",
            ),
        )


def test_three_supporters_backed_by_test_evidence_promote_a_procedure(service, writer) -> None:
    claim = write(service, writer, "pin the runner image to stop drift", repository=REPO_A)
    tests = [
        write(
            service,
            writer,
            f"pinned runner image passed run {n}",
            repository=REPO_A,
            source_id=f"run-{n}",
            evidence_kind=EvidenceKind.TEST,
        )
        for n in range(3)
    ]

    receipt = service.promote(
        writer,
        PromotionRequest(
            record_id=claim.record_id,
            target_class=MemoryClass.PROCEDURAL,
            test_success_count=3,
            supporting_record_ids=tuple(item.record_id for item in tests),
            reason="three test-backed runs",
        ),
    )
    assert receipt.record_id != claim.record_id


# -- SMI-D9 apply status ------------------------------------------------------------


def test_a_run_whose_real_actions_all_failed_is_not_reported_applied(
    service, store, maintenance, writer, maintainer, clock, monkeypatch
) -> None:
    # One consolidation that will fail, and one consent-refused set that is
    # reported but never applied.
    write(service, writer, "the deploy uses compose", repository=REPO_A, source_id="a")
    write(service, writer, "the deploy uses compose", repository=REPO_A, source_id="b")
    grant = ConsentGrant(
        subject_id="subject-1",
        namespace=NAMESPACE,
        purpose="remember preferences (probe)",
        evidence=EvidenceRef(
            kind=EvidenceKind.EXPLICIT,
            description="subject granted consent",
            source_id="probe",
        ),
        granted_at=BASE - timedelta(days=1),
    )
    # The consent id is part of the content digest, so a consent mismatch only
    # reaches the plan through refine: differently worded, same assertion.
    prefers = MemoryAssertion(subject="the subject", predicate="prefers", object="email")
    write(
        service,
        writer,
        "the subject prefers email",
        repository=REPO_A,
        source_id="c",
        assertion=prefers,
        consent=grant,
    )
    write(
        service,
        writer,
        "email is what the subject prefers",
        repository=REPO_A,
        source_id="d",
        assertion=prefers,
    )

    def boom(*args, **kwargs):
        raise RuntimeError("consolidation failed")

    monkeypatch.setattr(maintenance, "_apply_consolidation", boom)
    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE, MaintenanceOperation.REFINE)

    outcomes = [action.details.get("outcome") for action in receipt.actions]
    assert "consent_mismatch" in outcomes, outcomes
    assert receipt.failures
    assert receipt.applied_actions == ()
    assert receipt.maintenance_status is MaintenanceStatus.FAILED


# -- SMI-D8 reuse events (State–Memory Integration M5) ------------------------------


def test_two_reuses_of_one_record_stay_two_observations(
    service, store, maintenance, writer, maintainer, clock
) -> None:
    """Cross-campaign reuse is counted from reuse events; dedupe must not merge them.

    Each event is a distinct observation (its own event id, campaign and
    references) of the same sentence, ``reuse:<outcome>:<record_id>``.
    """

    from l9_graphite_memory.services.generated_data import GeneratedDataService

    lesson = write(service, writer, "pin the runner image to stop drift", repository=REPO_A)
    reuse = GeneratedDataService(service)
    first = reuse.record_reuse(
        writer,
        {
            "event_id": "campaign-a:reuse-1",
            "record_id": str(lesson.record_id),
            "outcome": "confirmed",
        },
    )
    second = reuse.record_reuse(
        writer,
        {
            "event_id": "campaign-b:reuse-1",
            "record_id": str(lesson.record_id),
            "outcome": "confirmed",
        },
    )
    assert first.status.value == second.status.value == "recorded"

    clock.advance(hours=1)
    receipt = run(maintenance, maintainer, MaintenanceOperation.DEDUPE)

    assert receipt.applied_actions == ()
    events = [
        record
        for record in store.list_records("tenant-a", NAMESPACE, limit=None)
        if record.state is MemoryState.ACTIVE and "reuse" in record.tags
    ]
    assert sorted(record.metadata["reuse_event_id"] for record in events) == [
        "campaign-a:reuse-1",
        "campaign-b:reuse-1",
    ]
