# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/services/generated_data.py
#   layer: service
#   owner: memory-control-plane
#   status: active
#   version: 1.3.0
#   updated: 2026-12-01

"""Narrow generated-data operations. Durable writes use MemoryService.write only."""

from __future__ import annotations

from typing import Any

from l9_graphite_memory.contracts import (
    Confidence,
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.contracts.generated_data import (
    REUSE_EVENT_EXTRACTION_METHOD,
    GeneratedDataCapabilityResponse,
    GovernedMemoryCandidate,
    MemoryCandidateIngestionResult,
    MemoryCandidateIngestionStatus,
    MemoryReuseEvent,
    MemoryReuseReceipt,
    MemoryReuseStatus,
    SourceInvalidationReceipt,
    SourceInvalidationRequest,
    memory_class_for,
)
from l9_graphite_memory.errors import AdmissionError, AuthorizationError, StoreError
from l9_graphite_memory.services.memory_service import MemoryService

WRITE_PATH = "l9_graphite_memory.services.MemoryService.write"

#: The only write statuses a reuse event maps from. A recorded reuse is a
#: committed, active record: ``admitted``, or ``superseded`` (admitted and
#: superseding; the same committing pair as ``extraction/distiller.py`` and
#: ``maintenance/service.py``). A status absent from this table is never
#: reported as recorded.
_REUSE_STATUS_BY_WRITE_STATUS: dict[str, MemoryReuseStatus] = {
    "admitted": MemoryReuseStatus.RECORDED,
    "superseded": MemoryReuseStatus.RECORDED,
    "duplicate": MemoryReuseStatus.DUPLICATE,
    "quarantined": MemoryReuseStatus.QUARANTINED,
    "rejected": MemoryReuseStatus.REJECTED,
}


#: Where an asserted benefit is kept (ADR-110). The service cannot verify that
#: a ``benefit_ref`` names an actor other than the authenticated principal:
#: the reference is an opaque id or URI, and nothing in the request or the
#: store binds it to an actor. So it is never recorded as established
#: ``benefit_ref``; it is kept, honestly labelled, until a verifier exists.
UNVERIFIED_BENEFIT_KEY = "benefit_ref_unverified"


def _attribution_metadata(event: MemoryReuseEvent) -> dict[str, Any]:
    """The ADR-110 ``attribution`` metadata entry, or nothing when none is present.

    Present fields are kept verbatim; absent ones stay absent (never defaulted).
    """

    attribution: dict[str, str] = event.attribution()
    if not attribution:
        return {}
    benefit = attribution.pop("benefit_ref", None)
    if benefit is not None:
        attribution[UNVERIFIED_BENEFIT_KEY] = benefit
    return {"attribution": attribution}


class GeneratedDataService:
    def __init__(self, memory: MemoryService) -> None:
        self.memory = memory

    def ingest_governed_candidate(
        self, principal: MemoryPrincipal, payload: dict[str, Any]
    ) -> MemoryCandidateIngestionResult:
        candidate = GovernedMemoryCandidate.model_validate(payload)
        namespace = candidate.namespace()
        # The candidate's type decides its stored class (M-H1); an unsupported
        # type was already refused by the contract and is refused again here
        # rather than defaulted.
        memory_class = memory_class_for(candidate.knowledge.primary_class)
        knowledge = candidate.knowledge.model_dump(mode="json")
        source = candidate.source.model_dump(mode="json")
        request = MemoryWriteRequest(
            namespace=namespace,
            memory_class=memory_class,
            content=candidate.knowledge.statement,
            provenance=Provenance(
                source="cursor-governance-generated-data",
                source_id=candidate.candidate_id,
                source_agent_id=principal.agent_id,
                repository=candidate.source.repository,
                tool="generated-data.ingest",
                extraction_method="governed-candidate/v1",
            ),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.OBSERVATION,
                    description="governed generated-data candidate",
                    source_id=candidate.candidate_id,
                ),
            ),
            confidence=Confidence(
                score=candidate.knowledge.confidence,
                evidence_count=max(
                    1,
                    len(
                        payload.get("provenance", {}).get("source_evidence", [])
                        if isinstance(payload.get("provenance"), dict)
                        else []
                    ),
                ),
            ),
            tags=("generated-data", candidate.knowledge.primary_class),
            metadata={
                "generated_data_kind": candidate.kind,
                "primary_class": candidate.knowledge.primary_class,
                "candidate_id": candidate.candidate_id,
                "repository": candidate.source.repository,
                "campaign_id": candidate.source.campaign_id,
                "source_sha": candidate.source.resolved_sha(),
                "scope": knowledge.get("scope") or {},
                "epistemic_status": knowledge.get("epistemic_status", "observed"),
                "invalidation_conditions": candidate.knowledge.invalidation_conditions,
                "visibility": candidate.source.visibility or candidate.governance.visibility,
                "authority_class": candidate.governance.authority_class,
                "source": source,
                # Lossless structured artifact, when the producer supplied one.
                "payload_schema": candidate.knowledge.payload_schema,
                "structured_payload": candidate.knowledge.structured_payload,
                "producer": candidate.provenance.producer,
            },
            idempotency_key=f"generated-data:{candidate.candidate_id}",
            supersedes=tuple(candidate.supersedes),
        )
        try:
            receipt = self.memory.write(principal, request)
        except (StoreError, AuthorizationError, AdmissionError) as exc:
            if not candidate.supersedes:
                raise
            # A supersession memory refuses (unknown target, foreign tenant or
            # namespace, illegal lifecycle transition) rejects the candidate
            # before anything is committed: the prior records stay exactly as
            # they were, and the producer sees why instead of a crash.
            return MemoryCandidateIngestionResult(
                status=MemoryCandidateIngestionStatus.REJECTED,
                candidate_id=candidate.candidate_id,
                namespace=namespace,
                record_id=None,
                write_receipt_id=None,
                storage_committed=False,
                memory_state="rejected",
                reason=f"supersession refused: {exc}",
            )
        raw_status = receipt.status.value
        if raw_status == "duplicate":
            status = MemoryCandidateIngestionStatus.DUPLICATE
        elif raw_status == "quarantined":
            status = MemoryCandidateIngestionStatus.QUARANTINED
        elif raw_status == "rejected":
            status = MemoryCandidateIngestionStatus.REJECTED
        else:
            status = MemoryCandidateIngestionStatus.ADMITTED
        return MemoryCandidateIngestionResult(
            status=status,
            candidate_id=candidate.candidate_id,
            namespace=namespace,
            record_id=receipt.record_id,
            write_receipt_id=str(receipt.receipt_id),
            storage_committed=raw_status != "rejected",
            superseded_record_ids=list(receipt.superseded_record_ids),
            memory_state=(
                "quarantined"
                if status is MemoryCandidateIngestionStatus.QUARANTINED
                else "active"
                if status is MemoryCandidateIngestionStatus.ADMITTED
                else "existing"
                if status is MemoryCandidateIngestionStatus.DUPLICATE
                else "rejected"
            ),
            reason=(
                "write rejected"
                if status is MemoryCandidateIngestionStatus.REJECTED
                else "admission quarantined candidate"
                if status is MemoryCandidateIngestionStatus.QUARANTINED
                else None
            ),
        )

    @staticmethod
    def _context_candidate(hit: Any, *, repository: str) -> dict[str, Any]:
        record = hit.record
        metadata = dict(record.metadata or {})
        raw_scope = metadata.get("scope")
        scope: dict[str, Any] = raw_scope if isinstance(raw_scope, dict) else {}
        confidence = getattr(record.confidence, "score", record.confidence)
        state = getattr(record.state, "value", str(record.state))
        return {
            "record_id": str(record.record_id),
            "text": record.content,
            "score": float(hit.score),
            "confidence": float(confidence),
            "state": str(state),
            "authority_class": str(metadata.get("authority_class", "advisory")),
            "visibility": str(metadata.get("visibility", "repository_local")),
            "repository": str(metadata.get("repository", repository)),
            "source_sha": metadata.get("source_sha"),
            "paths": list(scope.get("paths") or []),
            "task_types": list(scope.get("task_types") or []),
            "roles": list(scope.get("roles") or []),
            "epistemic_status": str(metadata.get("epistemic_status", "observed")),
            "invalidated": str(state)
            in {
                "archived",
                "deleted",
                "deletion_pending",
                "superseded",
                "rejected",
            },
            "metadata": metadata,
        }

    def search_context(self, principal: MemoryPrincipal, payload: dict[str, Any]) -> dict[str, Any]:
        repository = str(payload.get("repository") or "").strip()
        namespace = str(payload.get("namespace") or "").strip()
        if not namespace:
            if not repository:
                raise ValueError("repository or namespace is required")
            namespace = f"repository/{repository}"
        receipt = self.memory.search(
            principal,
            MemorySearchRequest(
                query=str(payload.get("query") or payload.get("task") or "generated data"),
                namespaces=(namespace,),
                min_confidence=float(payload.get("minimum_confidence", 0.0)),
                limit=max(1, int(payload.get("max_items", payload.get("limit", 12)))),
                # The search contract's floor is 64 tokens; a smaller character
                # ceiling is honoured at the floor rather than refused.
                token_budget=(
                    max(64, int(payload["max_characters"]) // 4)
                    if payload.get("max_characters") is not None
                    else None
                ),
                include_superseded=bool(payload.get("include_historical", False)),
                include_archived=bool(payload.get("include_invalidated", False)),
            ),
        )
        candidates = [self._context_candidate(hit, repository=repository) for hit in receipt.hits]
        return {
            "schema_version": "1.0.0",
            "available": receipt.status.value != "failed",
            "source": "l9-graphiti-memory",
            "request_id": str(receipt.receipt_id),
            "candidates": candidates,
            "result_digest": receipt.result_digest,
            "status": receipt.status.value,
        }

    def hydrate_context(
        self, principal: MemoryPrincipal, payload: dict[str, Any]
    ) -> dict[str, Any]:
        result = self.search_context(principal, payload)
        result["kind"] = "GeneratedDataHydrationResult"
        result["records"] = list(result["candidates"])
        return result

    def record_reuse(
        self, principal: MemoryPrincipal, payload: dict[str, Any]
    ) -> MemoryReuseReceipt:
        event = MemoryReuseEvent.model_validate(payload)
        record = self.memory.get(principal, event.record_id)
        if record is None:
            return MemoryReuseReceipt(
                status=MemoryReuseStatus.REJECTED,
                event_id=event.event_id,
                record_id=event.record_id,
                reason="record not found",
            )
        request = MemoryWriteRequest(
            namespace=record.namespace,
            memory_class=MemoryClass.META,
            content=f"reuse:{event.outcome}:{event.record_id}",
            provenance=Provenance(
                source="cursor-governance-generated-data",
                source_id=event.event_id,
                source_agent_id=principal.agent_id,
                tool="generated-data.record-reuse",
                extraction_method=REUSE_EVENT_EXTRACTION_METHOD,
            ),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.OBSERVATION,
                    description="generated-data reuse event",
                    source_id=event.event_id,
                ),
            ),
            tags=("generated-data", "reuse", event.outcome),
            metadata={
                "reuse_event_id": event.event_id,
                "referenced_record_id": str(event.record_id),
                "outcome": event.outcome,
                "body": event.body,
                **_attribution_metadata(event),
            },
            idempotency_key=f"generated-data-reuse:{event.event_id}",
            references=(event.record_id,),
        )
        receipt = self.memory.write(principal, request)
        # Allowlist, never a fallthrough: only a committed, active write is a
        # recorded reuse. A quarantined write was held by admission policy, not
        # admitted, so reporting it as ``recorded`` would overstate what is
        # durably available for reuse (the event awaits review, ADR-080). A
        # write status absent from the table (a future status cannot be
        # assumed to be an admission) is refused as REJECTED and named.
        status = _REUSE_STATUS_BY_WRITE_STATUS.get(receipt.status.value)
        reason: str | None = None
        if status is None:
            status = MemoryReuseStatus.REJECTED
            reason = f"unrecognized write status {receipt.status.value!r} is not a recorded reuse"
        elif status is MemoryReuseStatus.QUARANTINED:
            reason = "reuse event quarantined by admission policy"
        return MemoryReuseReceipt(
            status=status,
            event_id=event.event_id,
            record_id=event.record_id,
            write_receipt_id=str(receipt.receipt_id),
            reason=reason,
        )

    def invalidate_by_source(
        self, principal: MemoryPrincipal, payload: dict[str, Any]
    ) -> SourceInvalidationReceipt:
        """Validate the request contract and hand it to the control plane.

        This adapter owns no lifecycle mutation: matching, authorization,
        archival, retirement intents and revalidation requirements all belong
        to ``MemoryService.invalidate_by_source`` (ADR-095).
        """

        return self.memory.invalidate_by_source(
            principal, SourceInvalidationRequest.model_validate(payload)
        )

    @staticmethod
    def generated_data_capabilities() -> GeneratedDataCapabilityResponse:
        return GeneratedDataCapabilityResponse(
            declared=True,
            store_ready=True,
            commands_registered=True,
            mcp_tools_registered=True,
            write_path=WRITE_PATH,
            ready=True,
        )
