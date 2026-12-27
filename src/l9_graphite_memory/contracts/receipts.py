# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/contracts/receipts.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Evidence-bearing outcomes for every public memory operation."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from l9_graphite_memory.version import (
    ADMISSION_POLICY_VERSION,
    AUTHORIZATION_POLICY_VERSION,
    CONTROL_PLANE_CONTRACT_VERSION,
    PHASE_LOCK_POLICY_VERSION,
    RANKING_POLICY_VERSION,
    RETENTION_POLICY_VERSION,
)

from .enums import (
    AuthorizationAction,
    DeletionStatus,
    MemoryClass,
    MemoryState,
    OperationStatus,
    OutboxStatus,
    QueryPattern,
    WriteStatus,
)
from .evidence import EvidenceRef
from .identity import AUDIT_SUBJECT_MAX_LENGTH
from .memory import MemoryRecord
from .temporal import utc_now


class AuthorizationReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    principal_id: str
    action: AuthorizationAction
    namespace: str
    allowed: bool
    reasons: tuple[str, ...] = ()
    policy_version: str = AUTHORIZATION_POLICY_VERSION
    evaluated_at: datetime = Field(default_factory=utc_now)


class AdmissionDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision_id: UUID = Field(default_factory=uuid4)
    status: WriteStatus
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    policy_version: str = ADMISSION_POLICY_VERSION
    candidate_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    evaluated_at: datetime = Field(default_factory=utc_now)


class WriteReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: WriteStatus
    record_id: UUID | None = None
    namespace: str
    schema_version: str
    normalized_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    original_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    idempotency_key: str
    idempotency_key_supplied: bool = False
    admission: AdmissionDecision
    authorization: AuthorizationReceipt
    outbox_event_ids: tuple[UUID, ...] = ()
    superseded_record_ids: tuple[UUID, ...] = ()
    warnings: tuple[str, ...] = ()
    created_at: datetime = Field(default_factory=utc_now)


class ArchiveReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus = OperationStatus.COMPLETE
    namespace: str
    applied: bool
    archived_record_ids: tuple[UUID, ...] = ()
    authorization: AuthorizationReceipt
    reason: str
    actor: str
    created_at: datetime = Field(default_factory=utc_now)


class LifecycleTransition(BaseModel):
    """One record moving between lifecycle states under governance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: UUID
    previous_state: MemoryState
    new_state: MemoryState


class LifecycleTransitionReceipt(BaseModel):
    """Evidence for lifecycle transitions that are not part of a write.

    Supersession caused by a write is evidenced by the ``WriteReceipt``;
    archive by retention is evidenced by the ``ArchiveReceipt``. Every other
    governed transition -- maintenance superseding a replaced fact, maintenance
    archiving, governance restoring a withdrawn record to active -- commits
    under this receipt together with its status events and the projection
    intent the transition implies (ADR-074).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus = OperationStatus.COMPLETE
    namespace: str
    transitions: tuple[LifecycleTransition, ...]
    authorization: AuthorizationReceipt
    outbox_event_ids: tuple[UUID, ...] = ()
    reason: str = Field(min_length=1, max_length=2_000)
    # Holds ``MemoryPrincipal.audit_subject`` (L1-03).
    actor: str = Field(min_length=1, max_length=AUDIT_SUBJECT_MAX_LENGTH)
    #: What justified the transition beyond the actor's authority: the review
    #: verdict that released a quarantined record, for instance (ADR-080).
    evidence: tuple[EvidenceRef, ...] = ()
    created_at: datetime = Field(default_factory=utc_now)


class DeletionReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    tombstone_id: UUID = Field(default_factory=uuid4)
    record_id: UUID
    namespace: str
    status: DeletionStatus
    tombstone_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    authorization: AuthorizationReceipt
    reason: str
    verification_reference: str
    # The first erase event, kept for consumers that predate multi-target
    # erasure. ``projection_event_ids`` and ``projection_targets`` name every
    # provider copy the deletion must erase before it completes (ADR-084).
    projection_event_id: UUID | None = None
    projection_event_ids: tuple[UUID, ...] = ()
    projection_targets: tuple[str, ...] = ()
    requested_by: str
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None


class ScoreFactors(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    lexical: float = Field(default=0.0, ge=0.0, le=1.0)
    projection: float = Field(default=0.0, ge=0.0, le=1.0)
    relevance: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    trust: float = Field(default=0.0, ge=0.0, le=1.0)
    importance: float = Field(default=0.0, ge=0.0, le=1.0)
    recency: float = Field(default=0.0, ge=0.0, le=1.0)
    # ADR-111: 1.0 when the record's ``provenance.repository`` equals the
    # caller's ``prefer_repository``, else 0.0. Added to the weighted total as
    # a bounded boost (``RankingPolicy.repository_boost``), never a weight.
    repository: float = Field(default=0.0, ge=0.0, le=1.0)


class SearchHit(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    record: MemoryRecord
    score: float = Field(ge=0.0, le=1.0)
    factors: ScoreFactors
    matched_by: tuple[str, ...] = ()


class ProjectionStrategyEvidence(BaseModel):
    """What one projection target did for one retrieval strategy (ADR-084).

    ``contributed`` is how many of this strategy's hits are among the returned
    hits. It is always zero for a shadow target, whose hits are measured but
    never allowed to influence the result.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_identity: str
    mode: str
    strategy: str
    attempted: bool = True
    succeeded: bool
    error: str | None = None
    hit_count: int = Field(default=0, ge=0)
    contributed: int = Field(default=0, ge=0)


class SearchReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus
    query: str
    namespaces_authorized: tuple[str, ...]
    # ADR-111 filter-and-report: requested namespaces the caller may not read.
    # They were not searched; the authorized ones were. Empty when none was
    # refused, so a pre-ADR-111 client reading the receipt is unaffected.
    namespaces_refused: tuple[str, ...] = ()
    # Scope notes the caller must see (ADR-111: the legacy alias could not be
    # resolved). Outside ``result_digest``, like hydration warnings.
    warnings: tuple[str, ...] = ()
    # MEM-P2-01: the query alone does not identify the search. Every selector
    # below changes which records come back, so the receipt binds each one and
    # carries a digest over the whole normalized set — a consumer can then
    # prove these hits answer the request it made, rather than assuming it.
    # Values are the EFFECTIVE ones the planner filtered on (recorded_before
    # is resolved to the service clock when the caller left it open), because
    # a receipt that echoed the caller's blanks would prove nothing about what
    # actually ran.
    # Scalars are None when unstated, never a default that happens to look
    # like an answer: a consumer must be able to tell "memory did not bind
    # this" from "memory bound it, and it equals the default". Defaulting
    # `limit` to 0 would be worse than useless — it would read to the consumer
    # as a receipt CONTRADICTING the limit that was requested. Empty tuples
    # are different: an empty tag or class selector is a real, unfiltered
    # value, not an absence.
    tags: tuple[str, ...] = ()
    memory_classes: tuple[MemoryClass, ...] = ()
    limit: int | None = Field(default=None, ge=1)
    valid_at: datetime | None = None
    recorded_before: datetime | None = None
    include_superseded: bool | None = None
    include_archived: bool | None = None
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    # M-C1 selectors (canonicalization v2). ``None`` means the request did not
    # carry the selector; a consumer older than M-0 tolerates these fields.
    author: str | None = None
    recorded_after: datetime | None = None
    idempotency_key: str | None = None
    selector_canonicalization: str | None = None
    request_digest: str | None = None
    hits: tuple[SearchHit, ...] = ()
    query_pattern: QueryPattern = QueryPattern.DEFAULT
    classification_reason: str = ""
    strategies_attempted: tuple[str, ...] = ()
    strategies_succeeded: tuple[str, ...] = ()
    strategies_failed: dict[str, str] = Field(default_factory=dict)
    stores_attempted: tuple[str, ...] = ()
    stores_succeeded: tuple[str, ...] = ()
    stores_failed: dict[str, str] = Field(default_factory=dict)
    projection_evidence: tuple[ProjectionStrategyEvidence, ...] = ()
    # ADR-039 amendment 2026-11-22: True when the canonical store's recency window held fewer
    # records than matched the store-side selectors, so a match that only
    # post-store selection (lexical relevance) would admit may lie beyond it.
    # False means the window was not full. MEM-I9 (ADR-039 note 2026-12-08,
    # Proposed): ``None`` means not reported -- the default, so a receipt
    # serialized before the planner stamped this field, or built without the
    # store's window report, no longer reads as "not truncated". MEM-Q32: the
    # planner stamps a bool for every answered read (the store's explicit True
    # or False, exactly as reported) and None only when the read FAILED (a
    # store error or a deadline interrupt), since nothing was then observed
    # about the window.
    candidate_window_truncated: bool | None = None
    # The reader (#204): server-derived agent id and surface reference of the
    # principal this read was served to. None when the door carries neither.
    reader_agent_id: str | None = None
    reader_surface_ref: str | None = None
    ranking_policy_version: str = RANKING_POLICY_VERSION
    result_digest: str
    created_at: datetime = Field(default_factory=utc_now)


class RecordAttribution(BaseModel):
    """Who wrote a hydrated record, when, and the trust ranking used (M-G)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: UUID
    #: ``provenance.source_agent_id``; ``None`` when the record names no agent.
    author: str | None = None
    recorded_at: datetime
    #: The trust factor ranking applied to this record.
    effective_trust: float = Field(ge=0.0, le=1.0)


class ContextSection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    memory_class: MemoryClass
    content: str
    record_ids: tuple[UUID, ...]
    tokens_estimated: int = Field(ge=0)
    highest_score: float = Field(ge=0.0, le=1.0)
    # M-G: matching records of this class that were not served, because the
    # token budget did not fit them, the deadline expired first, or an active
    # correction of them is not served before them (ADR-008).
    dropped_record_ids: tuple[UUID, ...] = ()
    # M-G: one attribution per served record, in ``record_ids`` order.
    attributions: tuple[RecordAttribution, ...] = ()


class HydrationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus
    task: str
    sections: tuple[ContextSection, ...] = ()
    token_budget: int
    tokens_used: int
    search_receipt_id: UUID
    result_digest: str
    # ADR-111: the namespaces the inner search read, and the requested ones it
    # refused (filter-and-report). Empty tuples on a result built without them.
    namespaces_authorized: tuple[str, ...] = ()
    namespaces_refused: tuple[str, ...] = ()
    # The reader (#204): server-derived agent id and surface reference of the
    # principal this read was served to. None when the door carries neither.
    reader_agent_id: str | None = None
    reader_surface_ref: str | None = None
    warnings: tuple[str, ...] = ()
    # M-G: the deadline the request carried, echoed; ``None`` when it had none.
    deadline_ms: int | None = Field(default=None, ge=1)
    created_at: datetime = Field(default_factory=utc_now)


class ConflictItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    left_record_id: UUID
    right_record_id: UUID
    subject: str | None = None
    predicate: str | None = None
    reason: str


class ConflictLinkReceipt(BaseModel):
    """Evidence that two active records were linked as contradicting each other.

    Reconciliation identifies the contradiction; governance resolves it later
    by superseding or archiving one side. Until then the link lives on both
    records' ``conflicts_with`` and is what the conflict report, phase locks,
    and promotion consult (ADR-081).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus = OperationStatus.COMPLETE
    namespace: str
    links: tuple[ConflictItem, ...]
    authorization: AuthorizationReceipt
    reason: str = Field(min_length=1, max_length=2_000)
    # Holds ``MemoryPrincipal.audit_subject`` (L1-03).
    actor: str = Field(min_length=1, max_length=AUDIT_SUBJECT_MAX_LENGTH)
    created_at: datetime = Field(default_factory=utc_now)


class ConflictReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    namespace: str
    status: OperationStatus = OperationStatus.COMPLETE
    conflicts: tuple[ConflictItem, ...] = ()
    checked_record_count: int = Field(default=0, ge=0)
    snapshot_digest: str = Field(default="0" * 64, pattern=r"^[a-f0-9]{64}$")
    policy_version: str = PHASE_LOCK_POLICY_VERSION
    checked_at: datetime = Field(default_factory=utc_now)

    @property
    def has_conflicts(self) -> bool:
        return bool(self.conflicts)


class PhaseLockReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    lock_id: UUID = Field(default_factory=uuid4)
    tenant_id: str
    namespace: str
    task_signature: str
    granted: bool
    conflict_report: ConflictReport
    snapshot_digest: str = Field(default="0" * 64, pattern=r"^[a-f0-9]{64}$")
    expires_at: datetime
    principal_id: str
    policy_version: str = PHASE_LOCK_POLICY_VERSION
    created_at: datetime = Field(default_factory=utc_now)


class PhaseLockVerification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    lock_id: UUID | None = None
    namespace: str
    task_signature: str
    valid: bool
    reasons: tuple[str, ...]
    current_snapshot_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    verified_at: datetime = Field(default_factory=utc_now)


class RetentionDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: UUID
    action: str
    reason: str
    reference_count: int = Field(default=0, ge=0)
    decay_score: float = Field(default=1.0, ge=0.0, le=1.0)


class RetentionReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    namespace: str
    applied: bool
    decisions: tuple[RetentionDecision, ...]
    archive_receipt: ArchiveReceipt
    policy_version: str = RETENTION_POLICY_VERSION
    created_at: datetime = Field(default_factory=utc_now)


class OutboxEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: UUID = Field(default_factory=uuid4)
    event_type: str
    aggregate_id: UUID
    namespace: str
    payload: dict[str, Any]
    status: OutboxStatus = OutboxStatus.PENDING
    attempts: int = Field(default=0, ge=0)
    next_attempt_at: datetime = Field(default_factory=utc_now)
    last_error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    delivered_at: datetime | None = None
    # A PROCESSING claim is a time-bounded lease, not ownership in perpetuity.
    # A worker that dies mid-delivery leaves lease_expires_at in the past, and
    # the next claim cycle recovers the event (ADR-073).
    lease_id: UUID | None = None
    lease_owner: str | None = Field(default=None, max_length=200)
    lease_expires_at: datetime | None = None


class HealthReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OperationStatus
    package_version: str
    schema_version: str
    # Consumers bind to this rather than to tool presence (ADR-082).
    contract_version: str = CONTROL_PLANE_CONTRACT_VERSION
    store: dict[str, Any]
    projection: dict[str, Any]
    gate: dict[str, Any] = Field(default_factory=lambda: {"name": "gate", "configured": False})
    outbox_backlog: int = Field(ge=0)
    degraded_reasons: tuple[str, ...] = ()
    checked_at: datetime = Field(default_factory=utc_now)


class ReadinessFamily(BaseModel):
    """One independently probed capability family of a deployment.

    ``selected`` says the deployment configured the family; ``required`` says
    readiness must fail without it; ``healthy`` is the family's own probe
    result. ``ready`` is ``healthy`` when required, otherwise always true, so
    an optional family can degrade without blocking and a required one can
    never be read as green while absent or unproven.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    selected: bool
    required: bool
    healthy: bool
    ready: bool
    detail: dict[str, Any] = Field(default_factory=dict)
    reasons: tuple[str, ...] = ()


class ReadinessReport(BaseModel):
    """Full-capability readiness: every family reported on its own evidence.

    ``ready`` is the aggregate verdict (every family ready). ``full_capability``
    is stricter: every family is selected and healthy over the shared
    PostgreSQL canonical store, which is what a
    consumer that chose the full-capability deployment must observe before
    declaring it live. ``status`` follows the health vocabulary: FAILED when
    a required family is not ready, PARTIAL when a selected optional family
    is unhealthy, COMPLETE otherwise.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OperationStatus
    ready: bool
    full_capability: bool
    package_version: str
    schema_version: str
    contract_version: str = CONTROL_PLANE_CONTRACT_VERSION
    families: tuple[ReadinessFamily, ...]
    degraded_reasons: tuple[str, ...] = ()
    checked_at: datetime = Field(default_factory=utc_now)

    def family(self, name: str) -> ReadinessFamily:
        for family in self.families:
            if family.name == name:
                return family
        raise KeyError(name)


class CloseReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: OperationStatus
    namespace: str
    write_receipt_id: UUID
    record_id: UUID | None = None
    graphiti_accepted: bool = False
    # True when the close was an idempotent replay: the record named is the
    # one the first close committed, and no second close record exists.
    replayed: bool = False
    # Replay forensics (ADR-082 amendment, audit P2-01). A replay under the
    # same key with a different payload keeps the first record authoritative;
    # the caller must be told that its retry carried a different operation
    # than the one that committed instead of reading ``replayed`` as "same".
    # ``None`` unless the close was a replay.
    replay_payload_matched: bool | None = None
    stored_digest: str | None = None
    replay_digest: str | None = None
    warnings: tuple[str, ...] = ()
    authorization: AuthorizationReceipt
    created_at: datetime = Field(default_factory=utc_now)
