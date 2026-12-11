# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_svc2_tenant_reads_truncation_deletion.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-23

"""Layer-1 repair, lane SVC-2: F13 callers, F01 wiring, F05 step 1.

F13: every path that serves a principal reads through the store's
tenant-scoped read, so tenant-b's record id is refused for tenant-a and the
identity read never returns tenant-b's payload to it. Each case probes the
real store's identity read with a delegating wrapper and asserts the foreign
id never went through it.

F01: the store's window-exhaustion report reaches ``SearchReceipt``.

F05 step 1: ``MemoryService.complete_verified_deletion`` completes a pending
deletion through the control plane.

Every case runs on the in-memory, SQLite and (when
``L9_MEMORY_TEST_POSTGRES_DSN`` is set) PostgreSQL stores. Decisions are
recorded in the ADR-007 amendment of 2026-11-23.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.adapters.null_graph_intelligence import NullGraphIntelligence
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    DeletionRequest,
    DeletionStatus,
    EvidenceKind,
    EvidenceRef,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    PromotionRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.contracts.generated_data import SourceInvalidationRequest
from l9_graphite_memory.curation.procedural import PatternProceduralSynthesizer
from l9_graphite_memory.errors import AuthorizationError, StoreError
from l9_graphite_memory.graph.contracts import (
    GraphAnchor,
    GraphIntelligenceRequest,
    GraphOperation,
)
from l9_graphite_memory.graph.service import GraphIntelligenceService
from l9_graphite_memory.retrieval import RetrievalPlanner
from l9_graphite_memory.services import MemoryService, OutboxWorker
from tests.conftest import STORE_BACKENDS, make_store
from tests.integration.test_privacy_deletion import ErasingProjection
from tests.unit.test_retrieval_projection_hydration import PinnedProjection

NAMESPACE = "repo-a"


@pytest.fixture(params=STORE_BACKENDS)
def store(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield store
    store.close()


@pytest.fixture
def service(store) -> MemoryService:
    return MemoryService(store, NullProjection())


def _principal(tenant: str, *, maintain: bool = False) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id=f"{tenant}-agent",
        tenant_id=tenant,
        read_namespaces=(NAMESPACE,),
        write_namespaces=(NAMESPACE,),
        promote_namespaces=(NAMESPACE,),
        maintain_namespaces=(NAMESPACE,) if maintain else (),
    )


TENANT_A = _principal("tenant-a", maintain=True)
TENANT_B = _principal("tenant-b", maintain=True)


def _request(content: str, **kwargs: Any) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=kwargs.pop("namespace", NAMESPACE),
        memory_class=kwargs.pop("memory_class", MemoryClass.OBSERVATION),
        content=content,
        provenance=Provenance(
            source="l1-svc2-regression",
            source_id="case",
            extraction_method="l1-svc2-regression/v1",
        ),
        evidence=(
            EvidenceRef(
                kind=EvidenceKind.OBSERVATION,
                description="observed in the layer-1 SVC-2 regression suite",
                source_id="case",
            ),
        ),
        **kwargs,
    )


def _write(service: MemoryService, principal: MemoryPrincipal, content: str, **kwargs: Any):
    receipt = service.write(principal, _request(content, **kwargs))
    assert receipt.status in {WriteStatus.ADMITTED, WriteStatus.SUPERSEDED}, receipt
    assert receipt.record_id is not None
    return receipt.record_id


@pytest.fixture
def foreign(service) -> UUID:
    """A record of tenant-b, in a namespace both tenants name."""

    return _write(service, TENANT_B, "tenant-b private fact about the billing owner")


@pytest.fixture
def identity_reads(store, monkeypatch) -> list[UUID]:
    """Ids read through the identity-only primitive (delegates to the real store)."""

    seen: list[UUID] = []
    real = store.get_record

    def probe(record_id: UUID):
        seen.append(record_id)
        return real(record_id)

    monkeypatch.setattr(store, "get_record", probe)
    return seen


def _untouched(store, record_id: UUID) -> None:
    record = store.get_record_for_tenant("tenant-b", record_id)
    assert record is not None and record.state is MemoryState.ACTIVE


# -- F13: every principal-serving path refuses tenant-b's id -----------------


def test_supersession_refuses_a_foreign_record(service, store, foreign, identity_reads) -> None:
    with pytest.raises(StoreError, match="does not exist"):
        service.write(TENANT_A, _request("tenant-a successor", supersedes=(foreign,)))

    assert foreign not in identity_reads
    _untouched(store, foreign)


def test_lifecycle_transition_refuses_a_foreign_record(
    service, store, foreign, identity_reads
) -> None:
    with pytest.raises(StoreError, match="not found"):
        service.transition_lifecycle(
            TENANT_A,
            NAMESPACE,
            record_ids=(foreign,),
            new_state=MemoryState.ARCHIVED,
            reason="cross-tenant archive attempt",
        )

    assert foreign not in identity_reads
    _untouched(store, foreign)


def test_source_invalidation_refuses_a_foreign_match(
    service, store, foreign, identity_reads, monkeypatch
) -> None:
    """Even if the selector index named tenant-b's id, tenant-a cannot read it."""

    monkeypatch.setattr(store, "find_source_selector_matches", lambda *_a, **_k: [foreign])

    receipt = service.invalidate_by_source(
        TENANT_A,
        SourceInvalidationRequest.model_validate(
            {
                "event_id": "l1-svc2-invalidation",
                "event_type": "source.changed",
                "repository": "Quantum-L9/example",
                "selectors": [
                    {"selector_type": "relevant_path_changed", "selector_value": "src/billing.py"}
                ],
            }
        ),
    )

    assert receipt.matched == 0
    assert foreign not in identity_reads
    _untouched(store, foreign)


def test_conflict_link_refuses_a_foreign_record(service, store, foreign, identity_reads) -> None:
    from l9_graphite_memory.contracts import ConflictItem

    own = _write(service, TENANT_A, "tenant-a fact about the billing owner")

    with pytest.raises(StoreError, match="not found"):
        service.link_conflicts(
            TENANT_A,
            NAMESPACE,
            links=(
                ConflictItem(left_record_id=own, right_record_id=foreign, reason="contradicts"),
            ),
            reason="cross-tenant conflict attempt",
        )

    assert foreign not in identity_reads


def test_lineage_refuses_a_foreign_record(service, foreign, identity_reads) -> None:
    with pytest.raises(StoreError, match="not found"):
        service.lineage(TENANT_A, NAMESPACE, foreign)

    assert foreign not in identity_reads


def test_promotion_refuses_a_foreign_supporting_record(service, foreign, identity_reads) -> None:
    own = _write(service, TENANT_A, "tenant-a observation to promote")

    with pytest.raises(StoreError, match="supporting record not found"):
        service.promote(
            TENANT_A,
            PromotionRequest(
                record_id=own,
                target_class=MemoryClass.SEMANTIC,
                explicit_confirmation=True,
                supporting_record_ids=(foreign,),
                reason="cross-tenant support attempt",
            ),
        )

    assert foreign not in identity_reads


def test_projection_hydration_refuses_a_foreign_hit(
    store, service, foreign, identity_reads
) -> None:
    projection = PinnedProjection()
    projection.record_id = foreign
    planner = RetrievalPlanner(store, projection)
    receipt = planner.search(
        "tenant-a",
        MemorySearchRequest(query="who is the billing owner", namespaces=(NAMESPACE,)),
        (NAMESPACE,),
        now=service.clock.now(),
    )

    assert foreign not in {hit.record.record_id for hit in receipt.hits}
    assert foreign not in identity_reads


def test_procedural_synthesis_refuses_a_foreign_source(store, foreign, identity_reads) -> None:
    records, refused = PatternProceduralSynthesizer(store).read_in_scope(
        (foreign,), tenant_id="tenant-a", namespace=NAMESPACE
    )

    assert records == ()
    assert refused == (foreign,)
    assert foreign not in identity_reads


def test_graph_anchor_refuses_a_foreign_record(store, foreign, identity_reads) -> None:
    graph = GraphIntelligenceService(store, NullGraphIntelligence())
    request = GraphIntelligenceRequest(
        operation=GraphOperation.NEIGHBORHOOD,
        namespaces=(NAMESPACE,),
        anchor=GraphAnchor(record_id=foreign),
    )

    assert graph._record_anchors_in_scope(request, "tenant-a") is False
    assert foreign not in identity_reads


def test_get_refuses_a_foreign_record_with_authorization_error(service, store, foreign) -> None:
    """Decided contract (2026-11-23): a wrong-tenant get stays an AuthorizationError."""

    with pytest.raises(AuthorizationError, match="different tenant"):
        service.get(TENANT_A, foreign)

    absent = uuid4()
    assert service.get(TENANT_A, absent) is None


def test_delete_refuses_a_foreign_record_with_authorization_error(service, store, foreign) -> None:
    with pytest.raises(AuthorizationError, match="different tenant"):
        service.delete(
            TENANT_A.model_copy(update={"is_admin": True}),
            DeletionRequest(
                record_id=foreign,
                reason="cross-tenant deletion attempt",
                verification_reference="attacker-ticket",
            ),
        )

    _untouched(store, foreign)


def test_get_and_delete_read_through_the_tenant_scoped_read(
    service, store, foreign, monkeypatch
) -> None:
    """The caller's own record is served by the scoped read, never the identity read."""

    own = _write(service, TENANT_A, "tenant-a own fact")
    scoped: list[tuple[str, UUID]] = []
    real = store.get_record_for_tenant

    def probe(tenant_id: str, record_id: UUID):
        scoped.append((tenant_id, record_id))
        return real(tenant_id, record_id)

    monkeypatch.setattr(store, "get_record_for_tenant", probe)

    record = service.get(TENANT_A, own)

    assert record is not None and record.record_id == own
    assert scoped == [("tenant-a", own)]


def test_own_records_still_resolve_on_every_path(service, store, identity_reads) -> None:
    """Guard: the scoped read serves the caller's own tenant exactly as before."""

    first = _write(service, TENANT_A, "tenant-a original")
    successor = _write(service, TENANT_A, "tenant-a successor", supersedes=(first,))

    replay = service.lineage(TENANT_A, NAMESPACE, successor)
    assert first in replay.ordered_record_ids
    records, refused = PatternProceduralSynthesizer(store).read_in_scope(
        (successor,), tenant_id="tenant-a", namespace=NAMESPACE
    )
    assert [record.record_id for record in records] == [successor] and refused == ()
    assert identity_reads == []


# -- F01: a truncated search says so -----------------------------------------


def test_search_reports_an_exhausted_candidate_window(service, store) -> None:
    """401 newer records push the only match past a 400-record window.

    The noise passes the store's lexical pre-filter ("zebra" inside the
    assertion's "zebras", ADR-039 amendment 2026-12-11) and still scores no
    relevance, so it fills the window; noise sharing no text with the query
    would no longer be a candidate at all.
    """

    _write(service, TENANT_A, "the zebra crossing is closed for repairs")
    for index in range(401):
        _write(
            service,
            TENANT_A,
            f"unrelated routine status line {index}",
            assertion=MemoryAssertion(subject="zebras", predicate="graze", object=f"field {index}"),
        )

    receipt = service.search(
        TENANT_A, MemorySearchRequest(query="zebra", namespaces=(NAMESPACE,), limit=20)
    )

    assert receipt.candidate_window_truncated is True
    assert receipt.hits == ()


def test_search_within_the_window_is_not_reported_truncated(service, store) -> None:
    _write(service, TENANT_A, "the zebra crossing is closed for repairs")
    for index in range(10):
        _write(service, TENANT_A, f"unrelated routine status line {index}")

    receipt = service.search(
        TENANT_A, MemorySearchRequest(query="zebra", namespaces=(NAMESPACE,), limit=20)
    )

    assert receipt.candidate_window_truncated is False
    assert len(receipt.hits) == 1


# -- F05 step 1: completion through the control plane -------------------------


def test_service_completes_a_pending_deletion(store, tmp_path) -> None:
    projection = ErasingProjection()
    service = MemoryService(store, projection)
    admin = TENANT_A.model_copy(update={"is_admin": True})
    record_id = _write(service, TENANT_A, "projected record to erase")
    worker = OutboxWorker(
        store,
        projection,
        MemorySettings(data_dir=tmp_path / "data", state_dir=tmp_path / "state"),
    )
    assert worker.run_once()["delivered"] == 1
    deletion = service.delete(
        admin,
        DeletionRequest(
            record_id=record_id,
            reason="verified deletion",
            verification_reference="ticket-svc2",
        ),
    )
    assert deletion.status is DeletionStatus.PENDING_PROJECTION
    now = service.clock.now()

    # The store's own guard still holds through the delegator: a copy remains.
    with pytest.raises(StoreError):
        service.complete_verified_deletion(
            record_id, deletion.receipt_id, completed_at=now, actor="test"
        )

    store.delete_projection_link(record_id, projection.name)
    service.complete_verified_deletion(
        record_id, deletion.receipt_id, completed_at=now, actor="test"
    )
    record = store.get_record_for_tenant("tenant-a", record_id)
    assert record is not None and record.state is MemoryState.DELETED

    # Idempotent for an already-DELETED record.
    service.complete_verified_deletion(
        record_id, deletion.receipt_id, completed_at=now, actor="test"
    )
