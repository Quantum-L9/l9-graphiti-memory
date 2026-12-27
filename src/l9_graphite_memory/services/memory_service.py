# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/services/memory_service.py
#   layer: service
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Single canonical service for reads, writes, hydration, locks, and curation."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from l9_graphite_memory.admission import AdmissionEngine, normalize_candidate
from l9_graphite_memory.admission.normalization import (
    NUMERIC_DECLARATIONS_KEY,
    NormalizationResult,
    canonical_json,
    sha256_text,
)
from l9_graphite_memory.authz import NamespacePolicy
from l9_graphite_memory.authz.org_namespace import (
    LegacyNamespaceLoader,
    OrgNamespaceScope,
    ReadScope,
    corpus_legacy_namespaces,
)
from l9_graphite_memory.authz.remote_agent import HTTP_AGENT_AUTH_METHOD
from l9_graphite_memory.contracts import (
    AdmissionDecision,
    ArchiveReceipt,
    AuthorizationAction,
    AuthorizationReceipt,
    CloseReceipt,
    CloseRequest,
    Confidence,
    ConflictItem,
    ConflictLinkReceipt,
    ConflictReport,
    DeletionReceipt,
    DeletionRequest,
    DeletionStatus,
    EvidenceKind,
    EvidenceRef,
    GraphCutoverReceipt,
    HealthReport,
    HydrationRequest,
    HydrationResult,
    LegacyProjectionReleaseReceipt,
    LifecycleTransition,
    LifecycleTransitionReceipt,
    MemoryClass,
    MemoryListReceipt,
    MemoryListRequest,
    MemoryPrincipal,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryStatusEvent,
    MemoryWriteRequest,
    OperationStatus,
    OutboxEvent,
    PhaseLockReceipt,
    PhaseLockRequest,
    PhaseLockVerification,
    ProjectionLink,
    ProjectionRebuildReceipt,
    PromotionRequest,
    Provenance,
    QuarantineReviewVerdict,
    QuarantineVerdict,
    RetentionReceipt,
    SearchReceipt,
    TemporalCoordinates,
    WriteReceipt,
    WriteStatus,
    encode_list_cursor,
)
from l9_graphite_memory.contracts.generated_data import (
    RevalidationRequirement,
    SourceInvalidationEvent,
    SourceInvalidationReceipt,
    SourceInvalidationRequest,
    SourceInvalidationStatus,
)
from l9_graphite_memory.contracts.identity import (
    HOOK_PRINCIPAL_TYPE,
    OAUTH_AUTH_METHOD,
)
from l9_graphite_memory.contracts.projection import (
    LEGACY_COPIES_KEY,
    PENDING_DELETION_RECEIPT_KEY,
    legacy_copies,
    link_withdrawn,
)
from l9_graphite_memory.curation import (
    PromotionPolicy,
    RetentionEngine,
    RetentionPolicy,
)
from l9_graphite_memory.errors import (
    AdmissionError,
    AuthorizationError,
    CutoverNotReady,
    IdempotencyConflict,
    StoreError,
)
from l9_graphite_memory.export_bundle import ExportBundle, ExportRequest, build_export_bundle
from l9_graphite_memory.lineage import LineageReplay, LineageReplayer
from l9_graphite_memory.observability.logging import ReadOutcome, log_read, reader_attribution
from l9_graphite_memory.ports import (
    SERVICE_WRITE_CAPABILITY,
    Clock,
    ProjectionAdapter,
    RecordStore,
    SystemClock,
)
from l9_graphite_memory.ports.phase_lock import PhaseLockPrecondition, snapshot_digest
from l9_graphite_memory.ports.record_store import REFERENCE_LOOKUP_MAX_IDS, refused_rows
from l9_graphite_memory.projections.runtime import (
    ProjectionRuntime,
    ProjectionTargetBinding,
    graph_projection_target,
)
from l9_graphite_memory.projections.selection import UNPROJECTED_TAGS, is_projected
from l9_graphite_memory.redaction import STORE_UNAVAILABLE
from l9_graphite_memory.retrieval import ContextBudgetAllocator, RetrievalPlanner
from l9_graphite_memory.retrieval.deadline import Deadline, active_deadline, is_deadline_interrupt
from l9_graphite_memory.retrieval.planner import REFUSED_ROWS_STORE_KEY
from l9_graphite_memory.services.corrections import (
    STABLE_KEY_PREFIXES,
    correction_distances,
    is_active_correction,
    pending_corrections,
    superseded_pending_mark,
    validate_correction,
)
from l9_graphite_memory.version import MEMORY_SCHEMA_VERSION, PACKAGE_VERSION

#: Lifecycle states a new record may supersede. A record in review, or one a
#: verified deletion has already tombstoned, is not current truth that a
#: successor can replace: superseding it would move a quarantined candidate out
#: of review without approval, or contradict a COMPLETE deletion receipt.
_SUPERSEDABLE_STATES: frozenset[MemoryState] = frozenset(
    {MemoryState.ACTIVE, MemoryState.SUPERSEDED, MemoryState.ARCHIVED}
)

#: Governed lifecycle transitions and the least authority each requires.
#: Anything not listed is refused: deletion and rejection have their own
#: paths and receipts, and this method must not become a back door around
#: them. Releasing a quarantined record needs ADMIN unless a review verdict
#: that clears the review policy accompanies it, in which case MAINTAIN
#: suffices and the verdict is recorded as evidence (ADR-080).
log = logging.getLogger("l9.memory.service")

_LIFECYCLE_TRANSITIONS: dict[tuple[MemoryState, MemoryState], AuthorizationAction] = {
    (MemoryState.ACTIVE, MemoryState.SUPERSEDED): AuthorizationAction.MAINTAIN,
    (MemoryState.ACTIVE, MemoryState.ARCHIVED): AuthorizationAction.MAINTAIN,
    (MemoryState.SUPERSEDED, MemoryState.ARCHIVED): AuthorizationAction.MAINTAIN,
    (MemoryState.SUPERSEDED, MemoryState.ACTIVE): AuthorizationAction.ADMIN,
    (MemoryState.ARCHIVED, MemoryState.ACTIVE): AuthorizationAction.ADMIN,
    (MemoryState.QUARANTINED, MemoryState.ACTIVE): AuthorizationAction.ADMIN,
}


@dataclass
class _ReleasePlan:
    """The store changes one legacy-projection release commits (ADR-092)."""

    released: list[UUID] = field(default_factory=list)
    completed: list[UUID] = field(default_factory=list)
    link_updates: list[ProjectionLink] = field(default_factory=list)
    link_removals: list[tuple[UUID, str]] = field(default_factory=list)
    deletion_completions: list[tuple[UUID, UUID]] = field(default_factory=list)
    expected_links: list[ProjectionLink] = field(default_factory=list)
    copy_count: int = 0

    def add(self, record: MemoryRecord, links: list[ProjectionLink]) -> None:
        """Release every one of this record's links that carries legacy copies.

        Links are per target (ADR-084). A withdrawn link exists only for its
        obligations and is removed; a live one keeps its copy and drops them.
        The deletion completes only if this release removes every link the
        record still has: a copy in any other target keeps it pending.
        """

        releasing = [link for link in links if legacy_copies(link)]
        if not releasing:
            return
        self.released.append(record.record_id)
        removed = 0
        pending: object = None
        for link in releasing:
            self.expected_links.append(link)
            self.copy_count += len(legacy_copies(link))
            if link_withdrawn(link):
                self.link_removals.append((record.record_id, link.target_identity))
                removed += 1
                pending = pending or link.metadata.get(PENDING_DELETION_RECEIPT_KEY)
            else:
                metadata = {k: v for k, v in link.metadata.items() if k != LEGACY_COPIES_KEY}
                self.link_updates.append(link.model_copy(update={"metadata": metadata}))
        if (
            record.state is MemoryState.DELETION_PENDING
            and isinstance(pending, str)
            and removed == len(links)
        ):
            self.completed.append(record.record_id)
            self.deletion_completions.append((record.record_id, UUID(pending)))


def _require_predates_cutover(
    copies: list[dict[str, object]], cutover: GraphCutoverReceipt
) -> None:
    """Refuse to release a legacy copy superseded after the governing cutover.

    A copy superseded after the latest recorded cutover belongs to a later
    migration whose own cutover (and rollback window) is not recorded yet;
    the closed window of an earlier cutover must not release it (ADR-093).
    """

    for copy in copies:
        superseded = copy.get("superseded_at")
        if not isinstance(superseded, str):
            continue
        if datetime.fromisoformat(superseded) > cutover.cut_over_at:
            raise CutoverNotReady(
                "legacy copies were superseded after the latest recorded cutover "
                f"{cutover.receipt_id}; record the cutover for the current migration "
                "and wait for its rollback window"
            )


#: Carried by every dry-run write receipt. ``status`` stays the admission
#: verdict (what a real write would get); this names that nothing was stored.
DRY_RUN_WARNING = "dry_run: evaluated only; nothing was committed"


def _dry_run_receipt(receipt: WriteReceipt) -> WriteReceipt:
    """Name the dry run on its receipt.

    ``record_id`` stays the id a real write would mint, so a caller can prove
    nothing was stored by fetching it (``tests/integration/test_remote_consumer.py``).
    """

    return receipt.model_copy(update={"warnings": (*receipt.warnings, DRY_RUN_WARNING)})


#: Carried by the reason of a write refused because it supersedes records
#: without a MAINTAIN grant on the namespace (ADR-007).
SUPERSEDE_REQUIRES_MAINTAIN = (
    "a write that supersedes records retires them, which requires a MAINTAIN grant "
    "on the namespace (ADR-007)"
)

#: Carried by a denial receipt that the denial audit budget did not persist.
DENIAL_AUDIT_COALESCED_WARNING = (
    "denial_audit_coalesced: this principal exhausted its denial audit budget for the "
    "current window; the denial is returned but not persisted again (ADR-007)"
)

#: Highest ``source_trust`` a record may carry, per door (ADR-044 amendment
#: 2026-12-01, operator decision D14). A caller may lower its trust and never
#: raise it above its door's cap: a component may not expand its own authority
#: (L9-AUTH-001), and a caller-set trust of 1.0 from any client was exactly that.
OPERATOR_TRUST_CAP = 1.0
AGENT_TRUST_CAP = 0.8
HOOK_TRUST_CAP = 0.6
#: ``auth_method`` -> cap. The operator doors hold a secret or run the operator
#: CLI and maintenance in-process. Every agent-reachable door without one of
#: those -- the signed agent doors, OAuth, a static bearer token, the Tier 3
#: stdio fallback and auth-disabled HTTP -- is an agent door. The hook door is
#: keyed on ``principal_type``. A method not named here fails closed to the
#: lowest cap.
_DOOR_TRUST_CAPS: dict[str, float] = {
    "local": OPERATOR_TRUST_CAP,
    "stdio-human-door": OPERATOR_TRUST_CAP,
    "stdio-agent-assertion": AGENT_TRUST_CAP,
    HTTP_AGENT_AUTH_METHOD: AGENT_TRUST_CAP,
    OAUTH_AUTH_METHOD: AGENT_TRUST_CAP,
    "bearer": AGENT_TRUST_CAP,
    "stdio-local": AGENT_TRUST_CAP,
    "http-auth-disabled": AGENT_TRUST_CAP,
}

#: Receipt warning prefix for a ``source_trust`` the door cap lowered.
TRUST_CLAMPED_WARNING = "source_trust_clamped"


def door_trust_cap(principal: MemoryPrincipal) -> float:
    """The highest ``source_trust`` this principal's door may store (ADR-044)."""

    if principal.principal_type == HOOK_PRINCIPAL_TYPE:
        return HOOK_TRUST_CAP
    return _DOOR_TRUST_CAPS.get(principal.auth_method, HOOK_TRUST_CAP)


def _cap_source_trust(
    principal: MemoryPrincipal, request: MemoryWriteRequest
) -> tuple[MemoryWriteRequest, str | None]:
    """Clamp the request's ``source_trust`` to the door cap, with the warning."""

    cap = door_trust_cap(principal)
    supplied = request.provenance.source_trust
    if supplied <= cap:
        return request, None
    capped = request.model_copy(
        update={"provenance": request.provenance.model_copy(update={"source_trust": cap})}
    )
    return capped, (
        f"{TRUST_CLAMPED_WARNING}: source_trust {supplied} exceeds the "
        f"{principal.auth_method} door cap {cap}; stored at {cap} (ADR-044)"
    )


#: Default denial audit budget: at most this many denial receipts persisted per
#: (tenant, principal) per window, per service instance (ADR-007).
DEFAULT_DENIAL_AUDIT_LIMIT = 10
DEFAULT_DENIAL_AUDIT_WINDOW = timedelta(seconds=60)
_DENIAL_AUDIT_MAX_PRINCIPALS = 4096


class _DenialAuditBudget:
    """Bound how many authorization-denial receipts one principal can persist.

    A denied write is evidence and its first receipts are kept. Without a
    bound, though, a principal with no grant turns every call into a row in
    ``operation_receipts`` (F12). The budget is a fixed window per
    (tenant, principal): the first ``limit`` denials in a window persist, the
    rest are returned with ``DENIAL_AUDIT_COALESCED_WARNING`` and not stored.
    The key is the authenticated principal, never the namespace the caller
    names, so varying the namespace does not mint a fresh budget. Tracked
    principals are bounded; evicting the least recently denied one only resets
    its window (ADR-007).
    """

    def __init__(self, *, limit: int, window: timedelta) -> None:
        if limit < 1:
            raise ValueError("denial audit limit must be at least 1")
        if window <= timedelta(0):
            raise ValueError("denial audit window must be positive")
        self._limit = limit
        self._window = window
        self._windows: OrderedDict[tuple[str, str], tuple[datetime, int]] = OrderedDict()
        self._lock = threading.Lock()

    def admit(self, key: tuple[str, str], now: datetime) -> bool:
        """Spend one unit of ``key``'s budget; say whether to persist."""

        with self._lock:
            started, spent = self._windows.get(key, (now, 0))
            if now - started >= self._window or now < started:
                started, spent = now, 0
            self._windows[key] = (started, spent + 1)
            self._windows.move_to_end(key)
            while len(self._windows) > _DENIAL_AUDIT_MAX_PRINCIPALS:
                self._windows.popitem(last=False)
            return spent < self._limit


class MemoryService:
    """The only production-authorized path into canonical memory state."""

    def __init__(
        self,
        store: RecordStore,
        projection: ProjectionAdapter | ProjectionRuntime,
        *,
        namespace_policy: NamespacePolicy | None = None,
        admission: AdmissionEngine | None = None,
        clock: Clock | None = None,
        retrieval: RetrievalPlanner | None = None,
        budget_allocator: ContextBudgetAllocator | None = None,
        promotion_policy: PromotionPolicy | None = None,
        retention_policy: RetentionPolicy | None = None,
        retention_engine: RetentionEngine | None = None,
        projection_required: bool = False,
        denial_audit_limit: int = DEFAULT_DENIAL_AUDIT_LIMIT,
        denial_audit_window: timedelta = DEFAULT_DENIAL_AUDIT_WINDOW,
        legacy_namespace_loader: LegacyNamespaceLoader = corpus_legacy_namespaces,
    ) -> None:
        self.store = store
        self._denial_audit = _DenialAuditBudget(
            limit=denial_audit_limit, window=denial_audit_window
        )
        # Every projection decision below is made per target identity; the
        # runtime says which targets exist, never what a provider means
        # (ADR-084).
        self.projections = ProjectionRuntime.coerce(projection, required=projection_required)
        self.namespace_policy = namespace_policy or NamespacePolicy()
        # ADR-111: read scope (org default, legacy alias, filter-and-report).
        self.org_scope = OrgNamespaceScope(
            self.namespace_policy, legacy_loader=legacy_namespace_loader
        )
        self.admission = admission or AdmissionEngine()
        self.clock = clock or SystemClock()
        self.retrieval = retrieval or RetrievalPlanner(store, self.projections)
        self.budget_allocator = budget_allocator or ContextBudgetAllocator()
        self.promotion_policy = promotion_policy or PromotionPolicy()
        self.retention_policy = retention_policy or RetentionPolicy()
        self.retention_engine = retention_engine or RetentionEngine(self.retention_policy)
        self.lineage_replayer = LineageReplayer(store)

    def initialize(self) -> None:
        self.store.initialize()

    def _delivery_targets(self) -> tuple[str, ...]:
        return tuple(binding.identity for binding in self.projections.delivery_targets())

    def _copy_holders(self, record_id: UUID) -> tuple[str, ...]:
        """Targets that may hold a projected copy of this record.

        Every target with a persisted link holds one, whatever its current
        mode, and is listed even if it is no longer configured. Every
        delivering target is listed too, because its copy may be in flight.
        Retirement and erasure address exactly this set, one event per target
        (ADR-084).
        """

        identities = dict.fromkeys(self._delivery_targets())
        identities.update(
            dict.fromkeys(
                link.target_identity for link in self.store.list_projection_links(record_id)
            )
        )
        return tuple(identities)

    @staticmethod
    def _target_events(
        event_type: str,
        record_id: UUID,
        namespace: str,
        payload: dict[str, object],
        targets: tuple[str, ...],
        *,
        now: datetime,
    ) -> list[OutboxEvent]:
        """One independently retryable outbox intent per target."""

        return [
            OutboxEvent(
                event_type=event_type,
                aggregate_id=record_id,
                namespace=namespace,
                payload={**payload, "target_identity": target_identity},
                created_at=now,
                next_attempt_at=now,
            )
            for target_identity in targets
        ]

    @staticmethod
    def _operation_identity(request: MemoryWriteRequest) -> str:
        """Resolve the retry identity of this write, never its meaning.

        An explicit ``idempotency_key`` names the operation, so a retry of that
        operation collapses onto the same record. Without one, each call is a
        distinct operation and is admitted on its own merits even when another
        record already holds identical content. The semantic digest is recorded
        on the record as a maintenance candidate signal and never governs
        admission (ADR-071).

        A key is supplied exactly when it is not ``None``; the lookup and every
        receipt use that same rule. An empty supplied key names no operation
        and is refused rather than read as "no key" (L1-002). The minted key is
        opaque and bounded, never derived from the namespace: the store already
        scopes keys by tenant and namespace, and a long namespace must not push
        the key past ``MemoryRecord.idempotency_key``'s bound (L1-001, ADR-007).
        """

        if request.idempotency_key is not None:
            if not request.idempotency_key:
                raise AdmissionError("idempotency_key must be non-empty when supplied")
            return request.idempotency_key
        return f"operation:{uuid4().hex}"

    def _authorize_admission(
        self,
        principal: MemoryPrincipal,
        request: MemoryWriteRequest,
        action: AuthorizationAction,
    ) -> AuthorizationReceipt:
        """The authorization verdict that governs this admission.

        ``action`` is the grant that admits the record. A write that names
        ``supersedes`` also retires those records, and retiring current truth is
        the ACTIVE -> SUPERSEDED transition, which requires MAINTAIN
        (``_LIFECYCLE_TRANSITIONS``, ADR-075). So a non-empty ``supersedes``
        additionally requires MAINTAIN on the namespace, whatever the admitting
        grant; without it the write is refused as unauthorized (F06, ADR-007).
        """

        authorization = self.namespace_policy.evaluate(principal, action, request.namespace)
        if (
            not authorization.allowed
            or not request.supersedes
            or action is AuthorizationAction.MAINTAIN
        ):
            return authorization
        maintain = self.namespace_policy.evaluate(
            principal, AuthorizationAction.MAINTAIN, request.namespace
        )
        if maintain.allowed:
            return authorization.model_copy(
                update={
                    "reasons": (
                        *authorization.reasons,
                        "supersedes authorized by MAINTAIN grant",
                    )
                }
            )
        return maintain.model_copy(
            update={"reasons": (*maintain.reasons, SUPERSEDE_REQUIRES_MAINTAIN)}
        )

    def write(self, principal: MemoryPrincipal, request: MemoryWriteRequest) -> WriteReceipt:
        """Admit a new memory under the caller's WRITE grant."""

        return self._admit(principal, request, action=AuthorizationAction.WRITE)

    def maintain_write(
        self, principal: MemoryPrincipal, request: MemoryWriteRequest
    ) -> WriteReceipt:
        """Admit a record derived from stored memory under the MAINTAIN grant.

        The operator maintenance path (ADR-075, ADR-111): the organization
        namespace migration copies legacy records with it. It is the same
        single admission as :meth:`write`; only the governing grant differs.
        """

        return self._admit(principal, request, action=AuthorizationAction.MAINTAIN)

    def _admit(
        self,
        principal: MemoryPrincipal,
        request: MemoryWriteRequest,
        *,
        action: AuthorizationAction,
        expected_phase_lock: PhaseLockPrecondition | None = None,
    ) -> WriteReceipt:
        """Single admission implementation behind an explicit authority gate.

        ``action`` names which grant admits this record. Ingestion uses WRITE.
        Scheduled maintenance uses MAINTAIN, so a nightly principal can derive
        consolidated memories from records the store already holds without
        gaining the authority to ingest new source material (ADR-075).

        A dry run is named on its receipt at this one return boundary, whatever
        verdict produced the receipt -- admitted, quarantined, rejected or
        duplicate (L1-004).
        """

        receipt = self._admit_once(
            principal, request, action=action, expected_phase_lock=expected_phase_lock
        )
        return _dry_run_receipt(receipt) if request.dry_run else receipt

    def _admit_once(
        self,
        principal: MemoryPrincipal,
        request: MemoryWriteRequest,
        *,
        action: AuthorizationAction,
        expected_phase_lock: PhaseLockPrecondition | None,
    ) -> WriteReceipt:
        authorization = self._authorize_admission(principal, request, action)
        request, trust_warning = _cap_source_trust(principal, request)
        context: dict[str, Any] = {
            "namespace": request.namespace,
            "memory_class": request.memory_class.value,
            "assertion": request.assertion.model_dump(mode="json") if request.assertion else None,
            "consent_id": str(request.consent.consent_id) if request.consent else None,
        }
        # Present only when declared, so the digest of every other write is
        # unchanged. The declarations name raw tokens (a declared SSN among
        # them), so they reach normalization and never the persisted record.
        declarations = request.metadata.get(NUMERIC_DECLARATIONS_KEY)
        if declarations:
            context[NUMERIC_DECLARATIONS_KEY] = declarations
        normalization = normalize_candidate(request.content, context=context)
        idempotency_key = self._operation_identity(request)
        # A denied principal learns nothing from the store: the lookup runs only
        # once authorization allows the write (F12).
        if authorization.allowed:
            validate_correction(
                tenant_id=principal.tenant_id,
                namespace=request.namespace,
                tags=request.tags,
                references=request.references,
                lookup=self.store.get_record_for_tenant,
                writer_is_hook=principal.principal_type == HOOK_PRINCIPAL_TYPE,
            )
        existing = (
            self.store.find_by_idempotency(
                principal.tenant_id,
                request.namespace,
                idempotency_key,
            )
            if request.idempotency_key is not None and authorization.allowed
            else None
        )
        admission = self.admission.evaluate(
            request,
            normalization,
            authorization,
            duplicate_record_exists=existing is not None,
        )

        if admission.status is WriteStatus.DUPLICATE:
            if existing is None:
                raise StoreError("admission reported duplicate but store returned no record")
            return self._duplicate_receipt(
                request, existing, normalization, admission, authorization, idempotency_key
            )

        if admission.status is WriteStatus.REJECTED:
            receipt = WriteReceipt(
                status=WriteStatus.REJECTED,
                namespace=request.namespace,
                schema_version=MEMORY_SCHEMA_VERSION,
                normalized_digest=normalization.normalized_digest,
                original_digest=normalization.original_digest,
                idempotency_key=idempotency_key,
                idempotency_key_supplied=request.idempotency_key is not None,
                admission=admission,
                authorization=authorization,
                warnings=admission.warnings,
            )
            if request.dry_run:
                return receipt
            if not authorization.allowed and not self._denial_audit.admit(
                (principal.tenant_id, principal.principal_id), self.clock.now()
            ):
                return receipt.model_copy(
                    update={"warnings": (*receipt.warnings, DENIAL_AUDIT_COALESCED_WARNING)}
                )
            self.store.commit_write(SERVICE_WRITE_CAPABILITY, None, receipt)
            return receipt

        now = self.clock.now()
        state = (
            MemoryState.QUARANTINED
            if admission.status is WriteStatus.QUARANTINED
            else MemoryState.ACTIVE
        )
        temporal = TemporalCoordinates(
            valid_from=request.valid_from,
            valid_to=request.valid_to,
            recorded_at=now,
            source_observed_at=request.source_observed_at,
        )
        record = MemoryRecord(
            tenant_id=principal.tenant_id,
            namespace=request.namespace,
            memory_class=request.memory_class,
            content=normalization.redacted_content,
            assertion=request.assertion,
            temporal=temporal,
            provenance=request.provenance,
            evidence=request.evidence,
            confidence=request.confidence,
            state=state,
            tags=request.tags,
            metadata={
                **{
                    key: value
                    for key, value in request.metadata.items()
                    if key != NUMERIC_DECLARATIONS_KEY
                },
                "pii_redacted": bool(normalization.pii_types),
                "pii_types": list(normalization.pii_types),
                "safety_signals": list(normalization.safety_signals),
            },
            normalized_digest=normalization.normalized_digest,
            original_digest=normalization.original_digest,
            idempotency_key=idempotency_key,
            supersedes=request.supersedes,
            references=request.references,
            consent=request.consent,
            created_by=principal.audit_subject,
            created_at=now,
        )
        warnings = list(admission.warnings)
        if trust_warning is not None:
            warnings.append(trust_warning)
        effective_supersedes = request.supersedes if state is MemoryState.ACTIVE else ()
        if request.supersedes and state is MemoryState.QUARANTINED:
            warnings.append("supersession deferred until the quarantined candidate is approved")
        # Same-digest hint (MEM-STATE-01 M-H2): advisory only. An active record
        # with this normalized digest already exists in the namespace. It never
        # changes admission (ADR-071); it is a warning string, not a receipt
        # field. Named only to a writer that may also read the namespace, so a
        # write-only principal learns nothing about records it cannot read, and
        # never for a record this write supersedes.
        same_digest = self.store.find_by_digest(
            principal.tenant_id, request.namespace, normalization.normalized_digest
        )
        if (
            same_digest is not None
            and same_digest.record_id not in effective_supersedes
            and self.namespace_policy.evaluate(
                principal, AuthorizationAction.READ, request.namespace
            ).allowed
        ):
            warnings.append(
                f"same_digest_active_record: record {same_digest.record_id} in this "
                "namespace has the same normalized digest (advisory; admission unchanged)"
            )

        status_events: list[MemoryStatusEvent] = []
        for record_id in effective_supersedes:
            prior = self.store.get_record_for_tenant(principal.tenant_id, record_id)
            if prior is None:
                raise StoreError(f"superseded record does not exist: {record_id}")
            if prior.tenant_id != principal.tenant_id or prior.namespace != request.namespace:
                raise AuthorizationError(
                    "cannot supersede a record outside the authorized tenant and namespace"
                )
            if prior.state not in _SUPERSEDABLE_STATES:
                raise AdmissionError(
                    f"cannot supersede record {record_id} in state {prior.state.value}; "
                    "only active, superseded, or archived records carry truth a "
                    "successor can replace"
                )
            status_events.append(
                MemoryStatusEvent(
                    record_id=record_id,
                    previous_state=prior.state,
                    new_state=MemoryState.SUPERSEDED,
                    reason=f"superseded by {record.record_id}",
                    actor=principal.audit_subject,
                    occurred_at=now,
                )
            )

        outbox_events: tuple[OutboxEvent, ...] = ()
        if state is MemoryState.ACTIVE:
            events = self._target_events(
                "memory.record.project",
                record.record_id,
                record.namespace,
                {
                    "record_id": str(record.record_id),
                    "schema_version": record.schema_version,
                },
                self._delivery_targets(),
                now=now,
            )
            # A superseded record must stop being projected, or retrieval keeps
            # surfacing truth the canonical store has already replaced. The
            # retirement intent commits in the same transaction as the
            # supersession itself, so the two cannot diverge (ADR-074).
            for superseded_id in effective_supersedes:
                events.extend(
                    self._target_events(
                        "memory.record.retire",
                        superseded_id,
                        record.namespace,
                        {
                            "record_id": str(superseded_id),
                            "reason": f"superseded by {record.record_id}",
                            "superseded_by": str(record.record_id),
                        },
                        self._copy_holders(superseded_id),
                        now=now,
                    )
                )
            outbox_events = tuple(events)

        receipt = WriteReceipt(
            status=admission.status,
            record_id=record.record_id,
            namespace=record.namespace,
            schema_version=record.schema_version,
            normalized_digest=record.normalized_digest,
            original_digest=record.original_digest,
            idempotency_key=record.idempotency_key,
            idempotency_key_supplied=request.idempotency_key is not None,
            admission=admission,
            authorization=authorization,
            outbox_event_ids=tuple(event.event_id for event in outbox_events),
            superseded_record_ids=effective_supersedes,
            warnings=tuple(warnings),
            created_at=now,
        )
        initial_reason = (
            "record quarantined by admission policy"
            if state is MemoryState.QUARANTINED
            else "record admitted and supersedes prior records"
            if effective_supersedes
            else "record admitted by admission policy"
        )
        initial_event = MemoryStatusEvent(
            record_id=record.record_id,
            previous_state=None,
            new_state=state,
            reason=initial_reason,
            actor=principal.audit_subject,
            occurred_at=now,
            receipt_id=receipt.receipt_id,
        )
        status_events = [
            initial_event,
            *(
                event.model_copy(update={"receipt_id": receipt.receipt_id})
                for event in status_events
            ),
        ]
        if not request.dry_run:
            try:
                self.store.commit_write(
                    SERVICE_WRITE_CAPABILITY,
                    record,
                    receipt,
                    outbox_events=outbox_events,
                    status_events=tuple(status_events),
                    expected_phase_lock=expected_phase_lock,
                )
            except IdempotencyConflict as exc:
                # A retry of this operation won the race between our duplicate
                # lookup and our commit. The unique index is the authority; the
                # outcome is the same DUPLICATE receipt the lookup would have
                # produced had it run a moment later (ADR-008).
                if request.idempotency_key is None:
                    raise StoreError(
                        "minted operation identity collided, which cannot happen"
                    ) from exc
                winner = self.store.find_by_idempotency(
                    principal.tenant_id, request.namespace, idempotency_key
                )
                if winner is None:
                    raise StoreError(
                        "idempotency conflict reported but the winning record is not readable"
                    ) from exc
                duplicate = self.admission.evaluate(
                    request, normalization, authorization, duplicate_record_exists=True
                )
                return self._duplicate_receipt(
                    request, winner, normalization, duplicate, authorization, idempotency_key
                )
        return receipt

    def _duplicate_receipt(
        self,
        request: MemoryWriteRequest,
        existing: MemoryRecord,
        normalization: NormalizationResult,
        admission: AdmissionDecision,
        authorization: AuthorizationReceipt,
        idempotency_key: str,
    ) -> WriteReceipt:
        """Receipt for a replayed operation, naming any payload drift.

        An explicit key says "same operation". When the replay carries different
        content, class, assertion, or consent, the caller sent two different
        things under one retry identity. The original record stays authoritative
        and nothing is overwritten, but the receipt says so instead of implying
        the second payload was stored.
        """

        warnings = list(admission.warnings)
        if existing.normalized_digest != normalization.normalized_digest:
            warnings.append(
                "idempotent replay payload differs from the stored record "
                f"(stored digest {existing.normalized_digest[:12]}, "
                f"replay digest {normalization.normalized_digest[:12]}); "
                "the original record remains authoritative"
            )
        receipt = WriteReceipt(
            status=WriteStatus.DUPLICATE,
            record_id=existing.record_id,
            namespace=request.namespace,
            schema_version=existing.schema_version,
            normalized_digest=normalization.normalized_digest,
            original_digest=normalization.original_digest,
            idempotency_key=idempotency_key,
            idempotency_key_supplied=request.idempotency_key is not None,
            admission=admission,
            authorization=authorization,
            warnings=tuple(warnings),
        )
        if not request.dry_run:
            self.store.commit_write(SERVICE_WRITE_CAPABILITY, None, receipt)
        return receipt

    def transition_lifecycle(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        record_ids: tuple[UUID, ...],
        new_state: MemoryState,
        reason: str,
        review: QuarantineReviewVerdict | None = None,
        evidence: tuple[EvidenceRef, ...] = (),
    ) -> LifecycleTransitionReceipt:
        """Move already-canonical records between lifecycle states, with receipt.

        This is the only production path for a lifecycle change that is not
        itself a write, an archive by retention, or a verified deletion. Each
        transition is checked against the governed table: maintenance may
        supersede or archive current records under MAINTAIN, and governance may
        restore a superseded or archived record to active under ADMIN. The
        status events, the receipt, and the projection intent the transition
        implies -- retirement when a record stops being current, projection when
        it becomes current again -- commit in one transaction (ADR-074).

        Releasing a quarantined record is governance unless ``review`` carries
        a RELEASE verdict for that exact record with no blocker, in which case
        the release is a maintenance act and the verdict is recorded as
        evidence on the receipt (ADR-080). A verdict that is anything but a
        clean RELEASE never lowers the authority required.
        """

        receipt, status_events, outbox_events = self._plan_lifecycle_transition(
            principal,
            namespace,
            record_ids=record_ids,
            new_state=new_state,
            reason=reason,
            review=review,
            evidence=evidence,
        )
        self.store.commit_lifecycle(
            SERVICE_WRITE_CAPABILITY,
            receipt,
            status_events=status_events,
            outbox_events=outbox_events,
        )
        return receipt

    def _plan_lifecycle_transition(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        record_ids: tuple[UUID, ...],
        new_state: MemoryState,
        reason: str,
        review: QuarantineReviewVerdict | None,
        evidence: tuple[EvidenceRef, ...],
        now: datetime | None = None,
    ) -> tuple[LifecycleTransitionReceipt, tuple[MemoryStatusEvent, ...], tuple[OutboxEvent, ...]]:
        """Validate, authorize, and assemble one governed transition; commit nothing.

        Every check of ``transition_lifecycle`` happens here: the governed
        transition table, tenant and namespace confinement, and the authority
        each transition requires. A caller that must commit several planned
        transitions as one operation, such as source invalidation across
        namespaces, plans them all before committing any (ADR-095).
        """

        if not record_ids:
            raise AdmissionError("lifecycle transition requires at least one record")
        now = now or self.clock.now()
        transitions: list[LifecycleTransition] = []
        status_events: list[MemoryStatusEvent] = []
        required: set[AuthorizationAction] = set()
        evidence_items: list[EvidenceRef] = list(evidence)
        for record_id in dict.fromkeys(record_ids):
            record = self.store.get_record_for_tenant(principal.tenant_id, record_id)
            if record is None:
                raise StoreError(f"record not found: {record_id}")
            if record.tenant_id != principal.tenant_id or record.namespace != namespace:
                raise AuthorizationError(
                    "lifecycle transition target is outside the authorized tenant or namespace"
                )
            action = _LIFECYCLE_TRANSITIONS.get((record.state, new_state))
            if action is None:
                raise AdmissionError(
                    f"lifecycle transition {record.state.value} -> {new_state.value} is not "
                    f"governed by this path: {record_id}"
                )
            if record.state is MemoryState.QUARANTINED and review is not None:
                if review.record_id != record_id:
                    raise AdmissionError(
                        f"review verdict is for record {review.record_id}, not {record_id}"
                    )
                if review.verdict is not QuarantineVerdict.RELEASE or review.requires_human:
                    raise AdmissionError(
                        f"review verdict {review.verdict.value} does not authorize releasing "
                        f"{record_id} from quarantine"
                    )
                action = AuthorizationAction.MAINTAIN
                evidence_items.append(
                    EvidenceRef(
                        kind=EvidenceKind.INFERENCE,
                        description=review.summary()[:2_000],
                        source_id=review.reviewer,
                        observed_at=review.reviewed_at,
                    )
                )
            required.add(action)
            transitions.append(
                LifecycleTransition(
                    record_id=record_id, previous_state=record.state, new_state=new_state
                )
            )
            status_events.append(
                MemoryStatusEvent(
                    record_id=record_id,
                    previous_state=record.state,
                    new_state=new_state,
                    reason=reason,
                    actor=principal.audit_subject,
                    occurred_at=now,
                )
            )
        authorization = self.namespace_policy.require(
            principal, AuthorizationAction.READ, namespace
        )
        for action in sorted(required, key=lambda item: item.value):
            authorization = self.namespace_policy.require(principal, action, namespace)

        lifecycle_events: list[OutboxEvent] = []
        for item in transitions:
            if new_state is MemoryState.ACTIVE:
                lifecycle_events.extend(
                    self._target_events(
                        "memory.record.project",
                        item.record_id,
                        namespace,
                        {
                            "record_id": str(item.record_id),
                            "reason": reason,
                            "reactivated": True,
                        },
                        self._delivery_targets(),
                        now=now,
                    )
                )
            else:
                lifecycle_events.extend(
                    self._target_events(
                        "memory.record.retire",
                        item.record_id,
                        namespace,
                        {"record_id": str(item.record_id), "reason": reason},
                        self._copy_holders(item.record_id),
                        now=now,
                    )
                )
        outbox_events: tuple[OutboxEvent, ...] = tuple(lifecycle_events)
        receipt = LifecycleTransitionReceipt(
            namespace=namespace,
            transitions=tuple(transitions),
            authorization=authorization,
            outbox_event_ids=tuple(event.event_id for event in outbox_events),
            reason=reason,
            actor=principal.audit_subject,
            evidence=tuple(evidence_items),
            created_at=now,
        )
        return (
            receipt,
            tuple(
                event.model_copy(update={"receipt_id": receipt.receipt_id})
                for event in status_events
            ),
            outbox_events,
        )

    def invalidate_by_source(
        self, principal: MemoryPrincipal, request: SourceInvalidationRequest
    ) -> SourceInvalidationReceipt:
        """Archive the current records a structured source change invalidates.

        Matching is equality on persisted structured selectors only, never on
        statement text. Every matching ACTIVE record is resolved first, then
        every affected namespace, then the principal is authorized for each
        through the governed lifecycle table (ACTIVE -> ARCHIVED needs READ and
        MAINTAIN). Only then is anything mutated, and the whole operation --
        operation record, one lifecycle receipt per namespace, status events,
        target-aware retirement intents, revalidation requirements and
        selector deactivation -- commits in one store transaction or not at
        all. Nothing is deleted and no replacement is created.

        The operation identity is ``request.operation_id()``. Replaying the
        same identity with the same body returns the established result
        without mutating again; the same identity with a different body is a
        conflict and is rejected (ADR-095).
        """

        operation_id = request.operation_id()
        digest = request.request_digest()
        existing = self.store.get_source_invalidation(principal.tenant_id, operation_id)
        if existing is not None:
            return self._replayed_invalidation(principal, request, existing, digest)

        record_ids: dict[UUID, None] = {}
        for selector in request.normalized_selectors():
            for record_id in self.store.find_source_selector_matches(
                principal.tenant_id,
                repository=request.repository,
                selector_type=selector.selector_type,
                selector_value=selector.selector_value,
            ):
                record_ids[record_id] = None
        by_namespace: dict[str, list[UUID]] = {}
        for record_id in record_ids:
            record = self.store.get_record_for_tenant(principal.tenant_id, record_id)
            if record is None or record.tenant_id != principal.tenant_id:
                continue
            by_namespace.setdefault(record.namespace, []).append(record_id)
        matched = sum(len(ids) for ids in by_namespace.values())

        def rejected(reason: str) -> SourceInvalidationReceipt:
            return SourceInvalidationReceipt(
                status=SourceInvalidationStatus.REJECTED,
                event_type=request.event_type,
                event_id=operation_id,
                matched=matched,
                reason=reason,
            )

        for namespace in sorted(by_namespace):
            for action in (AuthorizationAction.READ, AuthorizationAction.MAINTAIN):
                decision = self.namespace_policy.evaluate(principal, action, namespace)
                if not decision.allowed:
                    return rejected(
                        f"not authorized to invalidate records in {namespace!r}: "
                        + "; ".join(decision.reasons)
                    )

        now = self.clock.now()
        reason = f"source invalidation {request.event_type} ({operation_id})"
        evidence = (
            EvidenceRef(
                kind=EvidenceKind.EXPLICIT,
                description=(
                    f"structured source invalidation {request.event_type}"
                    f" repository={request.repository or '*'}"
                    f" from={request.from_sha or '-'} to={request.to_sha or '-'}"
                )[:2_000],
                source_id=operation_id,
                observed_at=now,
            ),
        )
        receipts: list[LifecycleTransitionReceipt] = []
        status_events: list[MemoryStatusEvent] = []
        outbox_events: list[OutboxEvent] = []
        requirements: list[RevalidationRequirement] = []
        try:
            for namespace in sorted(by_namespace):
                receipt, events, intents = self._plan_lifecycle_transition(
                    principal,
                    namespace,
                    record_ids=tuple(by_namespace[namespace]),
                    new_state=MemoryState.ARCHIVED,
                    reason=reason,
                    review=None,
                    evidence=evidence,
                    now=now,
                )
                receipts.append(receipt)
                status_events.extend(events)
                outbox_events.extend(intents)
                requirements.extend(
                    RevalidationRequirement(
                        tenant_id=principal.tenant_id,
                        namespace=namespace,
                        record_id=record_id,
                        invalidation_event_id=operation_id,
                        reason=reason,
                        created_at=now,
                    )
                    for record_id in by_namespace[namespace]
                )
        except (AuthorizationError, AdmissionError, StoreError) as exc:
            return rejected(f"source invalidation not applied: {exc}")

        transitioned = tuple(item.record_id for item in status_events)
        event = SourceInvalidationEvent(
            event_id=operation_id,
            tenant_id=principal.tenant_id,
            request_digest=digest,
            compatibility_form=request.compatibility_form,
            event_type=request.event_type,
            repository=request.repository,
            from_sha=request.from_sha,
            to_sha=request.to_sha,
            selectors=request.normalized_selectors(),
            namespaces=tuple(sorted(by_namespace)),
            matched=matched,
            transitioned=len(transitioned),
            record_ids=transitioned,
            lifecycle_receipt_ids=tuple(item.receipt_id for item in receipts),
            revalidation_requirement_ids=tuple(item.requirement_id for item in requirements),
            actor=principal.audit_subject,
            created_at=now,
        )
        try:
            self.store.commit_source_invalidation(
                SERVICE_WRITE_CAPABILITY,
                event,
                lifecycle_receipts=tuple(receipts),
                status_events=tuple(status_events),
                outbox_events=tuple(outbox_events),
                revalidation_requirements=tuple(requirements),
            )
        except IdempotencyConflict:
            # A concurrent replay of this operation committed first; the
            # stored operation is the authority (ADR-008).
            winner = self.store.get_source_invalidation(principal.tenant_id, operation_id)
            if winner is None:
                raise
            return self._replayed_invalidation(principal, request, winner, digest)
        except StoreError as exc:
            # A record left ACTIVE between resolution and commit: nothing was
            # committed, and a retry resolves the matches again.
            return rejected(f"source invalidation not applied: {exc}")
        return self._invalidation_receipt(event)

    @staticmethod
    def _invalidation_receipt(event: SourceInvalidationEvent) -> SourceInvalidationReceipt:
        return SourceInvalidationReceipt(
            status=SourceInvalidationStatus.APPLIED,
            event_type=event.event_type,
            event_id=event.event_id,
            matched=event.matched,
            transitioned=event.transitioned,
            record_ids=list(event.record_ids),
            lifecycle_receipt_ids=list(event.lifecycle_receipt_ids),
            revalidation_requirement_ids=list(event.revalidation_requirement_ids),
        )

    def _replayed_invalidation(
        self,
        principal: MemoryPrincipal,
        request: SourceInvalidationRequest,
        existing: SourceInvalidationEvent,
        digest: str,
    ) -> SourceInvalidationReceipt:
        """The established result of an applied operation, or a conflict."""

        if existing.request_digest != digest:
            return SourceInvalidationReceipt(
                status=SourceInvalidationStatus.REJECTED,
                event_type=request.event_type,
                event_id=existing.event_id,
                reason=(
                    f"invalidation operation identity {existing.event_id!r} was already "
                    "applied with a different request body; send a new event_id"
                ),
            )
        # The established result names records; disclose it only to a
        # principal that could have applied it.
        for namespace in existing.namespaces:
            for action in (AuthorizationAction.READ, AuthorizationAction.MAINTAIN):
                decision = self.namespace_policy.evaluate(principal, action, namespace)
                if not decision.allowed:
                    return SourceInvalidationReceipt(
                        status=SourceInvalidationStatus.REJECTED,
                        event_type=request.event_type,
                        event_id=existing.event_id,
                        reason=f"not authorized to read invalidation results in {namespace!r}",
                    )
        return self._invalidation_receipt(existing)

    def write_governed(
        self,
        principal: MemoryPrincipal,
        request: MemoryWriteRequest,
        *,
        task_signature: str,
    ) -> WriteReceipt:
        verification = self.verify_phase_lock(principal, request.namespace, task_signature)
        if not verification.valid:
            raise AuthorizationError(
                "memory.write_governed requires a held phase-lock: "
                + "; ".join(verification.reasons)
            )
        # This check is advisory on its own: the namespace can change between
        # here and the commit. The store re-verifies the same digest inside the
        # transaction that admits the record and refuses the write if it moved,
        # which is what actually closes the window (ADR-079).
        return self._admit(
            principal,
            request,
            action=AuthorizationAction.WRITE,
            expected_phase_lock=PhaseLockPrecondition(
                tenant_id=principal.tenant_id,
                namespace=request.namespace,
                expected_snapshot_digest=verification.current_snapshot_digest,
            ),
        )

    def close(self, principal: MemoryPrincipal, request: CloseRequest) -> CloseReceipt:
        write_receipt = self.write(
            principal,
            MemoryWriteRequest(
                namespace=request.namespace,
                memory_class=MemoryClass.META,
                content=request.summary,
                provenance=Provenance(
                    source="memory.close",
                    source_agent_id=principal.agent_id,
                    repository=request.repository,
                    tool="memory.close",
                    extraction_method="session-close/v1",
                    source_trust=door_trust_cap(principal),
                ),
                evidence=(
                    EvidenceRef(
                        kind=EvidenceKind.EXPLICIT,
                        description="authenticated caller committed session close through MemoryService",
                        source_id=principal.audit_subject,
                    ),
                ),
                tags=("session-close", "async-work-obligation"),
                metadata={
                    "close": True,
                    "session_id": request.session_id,
                    "capsule_digest": request.capsule_digest,
                    "graphiti_accepted": False,
                },
                idempotency_key=request.idempotency_key,
                dry_run=request.dry_run,
            ),
        )
        replayed = False
        replay_payload_matched: bool | None = None
        stored_digest: str | None = None
        if write_receipt.status is WriteStatus.DUPLICATE:
            # The caller replayed a close it already committed under this
            # key. Exactly one logical close exists; report it as complete
            # and name the first record rather than failing the retry or
            # minting a second close (ADR-082). Whether the replay carried
            # the same payload is evidence the caller needs: the stored
            # record stays authoritative either way, but a drifted retry
            # means the retry identity was reused for a different operation.
            status = OperationStatus.COMPLETE
            record_id = write_receipt.record_id
            replayed = True
            stored = (
                self.store.get_record_for_tenant(principal.tenant_id, record_id)
                if record_id is not None
                else None
            )
            stored_digest = stored.normalized_digest if stored is not None else None
            replay_payload_matched = (
                stored_digest == write_receipt.normalized_digest
                if stored_digest is not None
                else None
            )
        elif write_receipt.status is not WriteStatus.ADMITTED:
            status = OperationStatus.FAILED
            record_id = write_receipt.record_id
        elif request.dry_run:
            # A dry run passes admission but deliberately skips commit_write, so
            # no record exists. Reporting COMPLETE with a record id would tell a
            # close consumer that session state is canonically durable when it
            # is not; PARTIAL with no record id is what actually happened.
            status = OperationStatus.PARTIAL
            record_id = None
        else:
            status = OperationStatus.COMPLETE
            record_id = write_receipt.record_id
        return CloseReceipt(
            status=status,
            namespace=request.namespace,
            write_receipt_id=write_receipt.receipt_id,
            record_id=record_id,
            graphiti_accepted=False,
            replayed=replayed,
            replay_payload_matched=replay_payload_matched,
            stored_digest=stored_digest,
            replay_digest=write_receipt.normalized_digest if replayed else None,
            warnings=write_receipt.warnings,
            authorization=write_receipt.authorization,
        )

    def _read_for(
        self, principal: MemoryPrincipal, record_id: UUID, *, foreign: str
    ) -> MemoryRecord | None:
        """Read a record for ``principal`` under the public error contract (F13).

        The read itself is tenant-scoped, so no other tenant's payload is ever
        returned. ``get`` and ``delete`` keep their established contract,
        though: a record that exists in another tenant is refused with
        ``AuthorizationError(foreign)``, not reported as missing (operator
        decision 2026-11-23, ADR-007 amendment). When the scoped read misses,
        an identity probe tells "another tenant's" from "absent", exactly as
        the former post-check did; its record is never returned. A principal
        that may cross tenants by explicit grant (``can_cross_tenant``) reads
        through the identity read, because crossing tenants is its authority.
        """

        if principal.can_cross_tenant:
            return self.store.get_record(record_id)
        record = self.store.get_record_for_tenant(principal.tenant_id, record_id)
        if record is None and self.store.get_record(record_id) is not None:
            raise AuthorizationError(foreign)
        return record

    def get(self, principal: MemoryPrincipal, record_id: UUID) -> MemoryRecord | None:
        # Every terminal outcome leaves one access line; the read itself still
        # fails closed, because the line is written in ``finally`` and the
        # exception, if any, propagates unchanged.
        outcome: ReadOutcome = "error"
        record: MemoryRecord | None = None
        try:
            record = self._get(principal, record_id)
            outcome = "served" if record is not None else "not_found"
            return record
        except AuthorizationError:
            outcome = "denied"
            raise
        finally:
            log_read(
                principal,
                operation="get",
                outcome=outcome,
                namespaces=(record.namespace,) if record is not None else (),
                record_ids=(record.record_id,) if record is not None else (),
            )

    def _get(self, principal: MemoryPrincipal, record_id: UUID) -> MemoryRecord | None:
        record = self._read_for(
            principal, record_id, foreign="record belongs to a different tenant"
        )
        if record is None:
            return None
        if record.tenant_id != principal.tenant_id and not principal.can_cross_tenant:
            raise AuthorizationError("record belongs to a different tenant")
        self.namespace_policy.require(principal, AuthorizationAction.READ, record.namespace)
        if record.state is MemoryState.QUARANTINED and not principal.is_admin:
            raise AuthorizationError("quarantined records require administrator authority")
        if (
            record.state in {MemoryState.DELETION_PENDING, MemoryState.DELETED}
            and not principal.is_admin
        ):
            raise AuthorizationError("deleted records require administrator authority")
        return record

    def _read_scope(self, principal: MemoryPrincipal, requested: tuple[str, ...]) -> ReadScope:
        """Filter-and-report the namespaces of one read (ADR-111).

        One namespace the caller may not read no longer refuses the whole
        request: the authorized subset is searched and the refused namespaces
        are named on the receipt. A read with no authorized namespace is still
        refused.
        """

        return self.org_scope.resolve(principal, requested)

    def search(self, principal: MemoryPrincipal, request: MemorySearchRequest) -> SearchReceipt:
        outcome: ReadOutcome = "error"
        receipt: SearchReceipt | None = None
        try:
            receipt = self._search(principal, request).model_copy(
                update=reader_attribution(principal)
            )
            outcome = "served"
            return receipt
        except AuthorizationError:
            outcome = "denied"
            raise
        finally:
            log_read(
                principal,
                operation="search",
                outcome=outcome,
                namespaces=(
                    receipt.namespaces_authorized if receipt is not None else request.namespaces
                ),
                record_ids=(
                    (hit.record.record_id for hit in receipt.hits) if receipt is not None else ()
                ),
                receipt_id=receipt.receipt_id if receipt is not None else None,
            )

    def _search(self, principal: MemoryPrincipal, request: MemorySearchRequest) -> SearchReceipt:
        scope = self._read_scope(principal, request.namespaces)
        namespaces = scope.authorized
        now = self.clock.now()
        effective_request = (
            request
            if request.recorded_before is not None
            else request.model_copy(update={"recorded_before": now})
        )
        receipt = self.retrieval.search(
            principal.tenant_id,
            effective_request,
            namespaces,
            now=now,
        )
        if scope.refused or scope.warnings:
            receipt = receipt.model_copy(
                update={
                    "namespaces_refused": scope.refused,
                    "warnings": (*receipt.warnings, *scope.warnings),
                }
            )
        return self._rank_corrections(
            principal.tenant_id,
            receipt,
            recorded_by=effective_request.recorded_before or now,
            as_of=effective_request.as_of,
        )

    def _rank_corrections(
        self,
        tenant_id: str,
        receipt: SearchReceipt,
        *,
        recorded_by: datetime,
        as_of: datetime | None = None,
    ) -> SearchReceipt:
        """Mark superseded-pending hits and rank each correction above what it corrects (M-E).

        One reverse lookup per namespace finds the active corrections naming
        the hits. A hit named by one gets a ``superseded-pending:<correction>``
        entry in ``matched_by`` per correction (no new response field, so a
        pre-M-0 client parses it, D22); hits are then
        stably ordered by their distance from the head of their correction
        chain, so a correction precedes the record it corrects and scores are
        unchanged. Nothing is retired here: that stays with maintenance.
        """

        if not receipt.hits:
            return receipt
        by_namespace: dict[str, list[UUID]] = {}
        for hit in receipt.hits:
            by_namespace.setdefault(hit.record.namespace, []).append(hit.record.record_id)
        pending: dict[UUID, list[UUID]] = {}
        for namespace, record_ids in by_namespace.items():
            for start in range(0, len(record_ids), REFERENCE_LOOKUP_MAX_IDS):
                chunk = tuple(record_ids[start : start + REFERENCE_LOOKUP_MAX_IDS])
                wanted = set(chunk)
                candidates = self.store.list_referencing_records(tenant_id, namespace, chunk)
                states_then: dict[UUID, MemoryState] = {}
                if as_of is not None and candidates:
                    states_then = self.store.get_record_states_as_of(
                        tenant_id, tuple(item.record_id for item in candidates), as_of
                    )
                for candidate in candidates:
                    if as_of is not None and candidate.record_id not in states_then:
                        continue  # not yet recorded at ``as_of``
                    for corrected in wanted.intersection(candidate.references):
                        if is_active_correction(
                            candidate,
                            corrected,
                            recorded_by=recorded_by,
                            state_then=states_then.get(candidate.record_id),
                        ):
                            pending.setdefault(corrected, []).append(candidate.record_id)
        if not pending:
            return receipt
        marks = {record_id: tuple(ids) for record_id, ids in pending.items()}
        distances = correction_distances(marks)
        marked = [
            hit.model_copy(
                update={
                    "matched_by": (
                        *hit.matched_by,
                        *(superseded_pending_mark(item) for item in marks[hit.record.record_id]),
                    )
                }
            )
            if hit.record.record_id in marks
            else hit
            for hit in receipt.hits
        ]
        ranked = sorted(
            enumerate(marked),
            key=lambda item: (distances.get(item[1].record.record_id, 0), item[0]),
        )
        return receipt.model_copy(update={"hits": tuple(hit for _, hit in ranked)})

    def current_view(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        key: str,
        *,
        recorded_before: datetime | None = None,
        as_of: datetime | None = None,
    ) -> MemoryRecord | None:
        """The head of a correction chain for a stable key (M-E current view).

        ``key`` is a ``decision:<id>`` or ``constraint:<id>`` tag. The head is
        the newest active record carrying the key that no active correction
        names; ``None`` when there is none. ``as_of`` reads the chain as it
        stood at that transaction time, including records retired since;
        ``recorded_before`` only bounds which records exist. This is an ordinary search, so it
        is authorized, logged and ranked like one.
        """

        prefix, _, identity = key.partition(":")
        if prefix not in STABLE_KEY_PREFIXES or not identity:
            raise ValueError(
                f"current view key must be decision:<id> or constraint:<id>, got {key!r}"
            )
        receipt = self.search(
            principal,
            MemorySearchRequest(
                query=key,
                namespaces=(namespace,),
                tags=(key,),
                limit=200,
                recorded_before=recorded_before,
                as_of=as_of,
            ),
        )
        current = [hit.record for hit in receipt.hits if not pending_corrections(hit.matched_by)]
        if not current:
            return None
        return max(current, key=lambda record: (record.temporal.recorded_at, str(record.record_id)))

    def hydrate(self, principal: MemoryPrincipal, request: HydrationRequest) -> HydrationResult:
        # One line per read: the inner search is this hydrate, not a second read.
        outcome: ReadOutcome = "error"
        search: SearchReceipt | None = None
        result: HydrationResult | None = None
        try:
            query_parts = [request.task, *request.entities, *request.topics]
            search_request = MemorySearchRequest(
                query=" ".join(part for part in query_parts if part),
                namespaces=request.namespaces,
                memory_classes=request.search_memory_classes(),
                valid_at=request.valid_at,
                limit=request.max_records,
                token_budget=request.token_budget,
                tags=request.tags,
                author=request.author,
                recorded_after=request.recorded_after,
                idempotency_key=request.idempotency_key,
                repository=request.repository,
                prefer_repository=request.prefer_repository,
            )
            # M-G: one deadline bounds the whole hydrate. The planner checks it
            # between stages, each store bounds its queries by the time left,
            # and the allocator stops serving once it passes. Without
            # ``deadline_ms`` none of that is active.
            deadline = (
                Deadline.after_ms(request.deadline_ms) if request.deadline_ms is not None else None
            )
            with active_deadline(deadline):
                search = self._search(principal, search_request)
                result = self._warn_pending(
                    self.budget_allocator.allocate(
                        search,
                        task=request.task,
                        token_budget=request.token_budget,
                        sections=request.sections,
                        deadline_ms=request.deadline_ms,
                        pending=self._corrections_in_effect(
                            principal.tenant_id, search, valid_at=request.valid_at
                        ),
                    ).model_copy(update=reader_attribution(principal)),
                    search,
                )
            outcome = "served"
            return result
        except AuthorizationError:
            outcome = "denied"
            raise
        finally:
            log_read(
                principal,
                operation="hydrate",
                outcome=outcome,
                namespaces=(
                    search.namespaces_authorized if search is not None else request.namespaces
                ),
                record_ids=(
                    dict.fromkeys(
                        record_id for section in result.sections for record_id in section.record_ids
                    )
                    if result is not None
                    else ()
                ),
                receipt_id=result.receipt_id if result is not None else None,
            )

    def _corrections_in_effect(
        self, tenant_id: str, search: SearchReceipt, *, valid_at: datetime
    ) -> dict[UUID, tuple[UUID, ...]]:
        """The corrections each hit must be served behind (ADR-008).

        A correction that becomes valid only after ``valid_at`` does not hold
        a record back: the read asks about a time before it. A correction among
        the hits passed that check already, so only the others are looked up.
        """

        matched = {hit.record.record_id for hit in search.hits}
        in_effect: dict[UUID, bool] = {}
        pending: dict[UUID, tuple[UUID, ...]] = {}
        for hit in search.hits:
            marks = pending_corrections(hit.matched_by)
            for item in marks:
                if item not in in_effect:
                    in_effect[item] = item in matched or self._valid_by(tenant_id, item, valid_at)
            if kept := tuple(item for item in marks if in_effect[item]):
                pending[hit.record.record_id] = kept
        return pending

    def _valid_by(self, tenant_id: str, record_id: UUID, valid_at: datetime) -> bool:
        """Whether a correction is valid by ``valid_at``; unknown counts as valid."""

        try:
            record = self.store.get_record_for_tenant(tenant_id, record_id)
        except Exception as exc:
            if not is_deadline_interrupt(exc):
                raise
            return True  # out of time: hydrate answers DEFERRED with what it served
        return record is None or record.temporal.valid_from <= valid_at

    @staticmethod
    def _warn_pending(result: HydrationResult, search: SearchReceipt) -> HydrationResult:
        """Name each served superseded-pending record in the hydrate warnings (M-E).

        Warnings are an existing response field outside ``result_digest``, so
        the mark reaches a pre-M-0 client and the digest still covers exactly
        the sections it was computed over.
        """

        result = result.model_copy(
            update={
                "namespaces_authorized": search.namespaces_authorized,
                "namespaces_refused": search.namespaces_refused,
            }
        )
        served = {record_id for section in result.sections for record_id in section.record_ids}
        notes = [*search.warnings]
        notes += [
            f"superseded-pending: record {hit.record.record_id} is corrected by "
            + ", ".join(str(item) for item in pending)
            for hit in search.hits
            if hit.record.record_id in served and (pending := pending_corrections(hit.matched_by))
        ]
        # A canonical row the store could not decode (MEM-I8b): the search is
        # already PARTIAL, and hydrate says why in its existing warnings.
        refused = search.stores_failed.get(REFUSED_ROWS_STORE_KEY)
        if refused is not None:
            notes.append(f"canonical store: {refused}")
        if not notes:
            return result
        return result.model_copy(update={"warnings": (*result.warnings, *notes)})

    @staticmethod
    def _overlaps(left: MemoryRecord, right: MemoryRecord) -> bool:
        left_end = left.temporal.valid_to
        right_end = right.temporal.valid_to
        return (left_end is None or right.temporal.valid_from < left_end) and (
            right_end is None or left.temporal.valid_from < right_end
        )

    @staticmethod
    def _snapshot_digest(records: tuple[MemoryRecord, ...] | list[MemoryRecord]) -> str:
        # Delegates so the service and every store adapter digest a namespace
        # identically; the stores re-verify this value inside their own
        # committing transaction (ADR-079). Rows the store could not decode
        # are digested by their stored JSON on both sides (MEM-I8b).
        return snapshot_digest(records, refused_rows(records))

    def conflicts(self, principal: MemoryPrincipal, namespace: str) -> ConflictReport:
        self.namespace_policy.require(principal, AuthorizationAction.READ, namespace)
        # Unbounded on purpose: the stores re-verify the phase-lock snapshot
        # over every active record in the namespace, so a bounded listing here
        # would make the two digests disagree once the namespace outgrew the
        # bound and refuse every governed write (ADR-079).
        records = self.store.list_records(
            principal.tenant_id,
            namespace,
            states=(MemoryState.ACTIVE,),
            limit=None,
        )
        # A conflict is a link that governed reconciliation wrote onto both
        # records (ADR-081). Reading the links is the whole cost of the report,
        # so a phase lock or a promotion check does not re-derive every
        # contradiction in the namespace on each call. A link is live only
        # while both sides are active: superseding or archiving either side
        # resolves it without anyone editing the link.
        active_by_id = {record.record_id: record for record in records}
        conflicts: list[ConflictItem] = []
        seen: set[tuple[UUID, UUID]] = set()
        for left in sorted(records, key=lambda item: str(item.record_id)):
            for right_id in left.conflicts_with:
                right = active_by_id.get(right_id)
                if right is None:
                    continue
                pair = tuple(sorted((left.record_id, right_id), key=str))
                if pair in seen:
                    continue
                seen.add((pair[0], pair[1]))
                assertion = left.assertion or right.assertion
                conflicts.append(
                    ConflictItem(
                        left_record_id=pair[0],
                        right_record_id=pair[1],
                        subject=assertion.subject if assertion else None,
                        predicate=assertion.predicate if assertion else None,
                        reason="records are linked as contradicting by governed reconciliation",
                    )
                )
        return ConflictReport(
            namespace=namespace,
            conflicts=tuple(conflicts),
            checked_record_count=len(records),
            snapshot_digest=self._snapshot_digest(records),
            checked_at=self.clock.now(),
        )

    def link_conflicts(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        links: tuple[ConflictItem, ...],
        reason: str,
    ) -> ConflictLinkReceipt:
        """Record that pairs of active records contradict each other (ADR-081).

        Reconciliation identifies contradictions it must not resolve; this is
        how it makes them durable. Both sides of every link must be active
        records of this tenant and namespace. Pairs already linked are not
        written again, so a rerun is a no-op that still returns a receipt.
        """

        authorization = self.namespace_policy.require(
            principal, AuthorizationAction.MAINTAIN, namespace
        )
        fresh: list[ConflictItem] = []
        seen: set[tuple[UUID, UUID]] = set()
        for link in links:
            if link.left_record_id == link.right_record_id:
                raise AdmissionError(f"a record cannot conflict with itself: {link.left_record_id}")
            pair = tuple(sorted((link.left_record_id, link.right_record_id), key=str))
            if pair in seen:
                continue
            seen.add((pair[0], pair[1]))
            sides = []
            for record_id in pair:
                record = self.store.get_record_for_tenant(principal.tenant_id, record_id)
                if record is None:
                    raise StoreError(f"conflict link target not found: {record_id}")
                if record.tenant_id != principal.tenant_id or record.namespace != namespace:
                    raise AuthorizationError(
                        "conflict link target is outside the authorized tenant or namespace"
                    )
                if record.state is not MemoryState.ACTIVE:
                    raise AdmissionError(
                        f"only active records can be linked as conflicting; {record_id} is "
                        f"{record.state.value}"
                    )
                sides.append(record)
            if pair[1] in sides[0].conflicts_with and pair[0] in sides[1].conflicts_with:
                continue
            fresh.append(link)
        now = self.clock.now()
        receipt = ConflictLinkReceipt(
            namespace=namespace,
            links=tuple(fresh),
            authorization=authorization,
            reason=reason,
            actor=principal.audit_subject,
            created_at=now,
        )
        if fresh:
            self.store.commit_conflict_links(SERVICE_WRITE_CAPABILITY, receipt)
        return receipt

    def phase_lock(self, principal: MemoryPrincipal, request: PhaseLockRequest) -> PhaseLockReceipt:
        self.namespace_policy.require(principal, AuthorizationAction.WRITE, request.namespace)
        report = self.conflicts(principal, request.namespace)
        now = self.clock.now()
        receipt = PhaseLockReceipt(
            tenant_id=principal.tenant_id,
            namespace=request.namespace,
            task_signature=request.task_signature,
            granted=report.status is OperationStatus.COMPLETE and not report.has_conflicts,
            conflict_report=report,
            snapshot_digest=report.snapshot_digest,
            expires_at=now + timedelta(seconds=request.ttl_seconds),
            principal_id=principal.principal_id,
            created_at=now,
        )
        self.store.save_phase_lock(SERVICE_WRITE_CAPABILITY, receipt)
        return receipt

    def verify_phase_lock(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        task_signature: str,
    ) -> PhaseLockVerification:
        self.namespace_policy.require(principal, AuthorizationAction.READ, namespace)
        now = self.clock.now()
        lock = self.store.get_phase_lock(principal.tenant_id, namespace, task_signature)
        report = self.conflicts(principal, namespace)
        reasons: list[str] = []
        if lock is None:
            reasons.append("phase lock does not exist")
        else:
            if not lock.granted:
                reasons.append("phase lock was not granted")
            if lock.principal_id != principal.principal_id and not principal.is_admin:
                reasons.append("phase lock belongs to a different principal")
            if lock.expires_at <= now:
                reasons.append("phase lock expired")
            if lock.snapshot_digest != report.snapshot_digest:
                reasons.append("namespace changed after phase lock issuance")
            if report.has_conflicts:
                reasons.append("current namespace contains conflicts")
        return PhaseLockVerification(
            lock_id=lock.lock_id if lock else None,
            namespace=namespace,
            task_signature=task_signature,
            valid=not reasons,
            reasons=tuple(reasons or ["phase lock is current and conflict-free"]),
            current_snapshot_digest=report.snapshot_digest,
            verified_at=now,
        )

    def lineage(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        record_id: UUID,
    ) -> LineageReplay:
        self.namespace_policy.require(principal, AuthorizationAction.READ, namespace)
        record = self.store.get_record_for_tenant(principal.tenant_id, record_id)
        if record is None:
            raise StoreError(f"record not found: {record_id}")
        if record.tenant_id != principal.tenant_id or record.namespace != namespace:
            raise AuthorizationError("record is outside the authorized tenant or namespace")
        return self.lineage_replayer.replay(principal.tenant_id, namespace, record_id)

    def _independent_support(
        self, principal: MemoryPrincipal, record: MemoryRecord, request: PromotionRequest
    ) -> PromotionRequest:
        """The request as evidence the policy may count (ADR-009 amendment).

        A supporter counts once, only while ACTIVE, never when it is the
        promoted record itself, and never when its normalized content repeats
        the claim or another supporter: three copies of one proof are one proof,
        and a superseded original and the record that consolidated it are one
        observation. A caller's ``test_success_count`` counts only as far as
        that many counted supporters carry TEST evidence.
        """

        seen_digests = {record.normalized_digest}
        counted: list[MemoryRecord] = []
        for supporting_id in dict.fromkeys(request.supporting_record_ids):
            if supporting_id == record.record_id:
                continue
            supporting = self.store.get_record_for_tenant(principal.tenant_id, supporting_id)
            if supporting is None or supporting.state is not MemoryState.ACTIVE:
                continue
            if supporting.normalized_digest in seen_digests:
                continue
            seen_digests.add(supporting.normalized_digest)
            counted.append(supporting)
        test_backed = sum(
            1
            for supporting in counted
            if any(item.kind is EvidenceKind.TEST for item in supporting.evidence)
        )
        return request.model_copy(
            update={
                "supporting_record_ids": tuple(item.record_id for item in counted),
                "test_success_count": min(request.test_success_count, test_backed),
            }
        )

    def promote(self, principal: MemoryPrincipal, request: PromotionRequest) -> WriteReceipt:
        record = self._get(principal, request.record_id)
        if record is None:
            raise StoreError(f"record not found: {request.record_id}")
        self.namespace_policy.require(principal, AuthorizationAction.PROMOTE, record.namespace)
        for supporting_id in request.supporting_record_ids:
            supporting = self.store.get_record_for_tenant(principal.tenant_id, supporting_id)
            if supporting is None:
                raise StoreError(f"supporting record not found: {supporting_id}")
            if (
                supporting.tenant_id != principal.tenant_id
                or supporting.namespace != record.namespace
            ):
                raise AuthorizationError("promotion support crosses tenant or namespace boundary")
        conflict_report = self.conflicts(principal, record.namespace)
        if conflict_report.has_conflicts and not request.governance_approval:
            raise AuthorizationError("promotion denied while unresolved conflicts exist")
        decision = self.promotion_policy.evaluate(
            record, self._independent_support(principal, record, request)
        )
        if not decision.approved:
            raise AuthorizationError("promotion denied: " + "; ".join(decision.reasons))
        evidence = list(record.evidence)
        if request.governance_approval:
            evidence.append(
                EvidenceRef(
                    kind=EvidenceKind.GOVERNANCE_APPROVAL,
                    description=request.reason,
                    source_id=principal.audit_subject,
                )
            )
        provenance = Provenance(
            source="memory-promotion",
            source_id=str(record.record_id),
            source_digest=record.normalized_digest,
            source_agent_id=principal.agent_id,
            extraction_method=decision.policy_version,
        )
        write_request = MemoryWriteRequest(
            namespace=record.namespace,
            memory_class=request.target_class,
            content=record.content,
            assertion=record.assertion,
            provenance=provenance,
            evidence=tuple(evidence),
            confidence=record.confidence,
            valid_from=record.temporal.valid_from,
            valid_to=record.temporal.valid_to,
            source_observed_at=record.temporal.source_observed_at,
            tags=tuple({*record.tags, "promoted"}),
            metadata={
                **record.metadata,
                "promotion_policy": decision.policy_version,
                "promotion_reasons": list(decision.reasons),
            },
            idempotency_key=f"promotion:{record.record_id}:{request.target_class.value}",
            supersedes=(record.record_id,),
            references=tuple(dict.fromkeys((*request.supporting_record_ids, record.record_id))),
            consent=request.consent or record.consent,
        )
        return self.write(principal, write_request)

    def apply_retention(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        apply: bool,
    ) -> RetentionReceipt:
        authorization = self.namespace_policy.require(
            principal,
            AuthorizationAction.ARCHIVE if apply else AuthorizationAction.READ,
            namespace,
        )
        now = self.clock.now()
        records = tuple(
            self.store.list_records(
                principal.tenant_id,
                namespace,
                states=(MemoryState.ACTIVE, MemoryState.SUPERSEDED),
                limit=100_000,
            )
        )
        decisions = self.retention_engine.evaluate(records, now=now)
        archived_ids = tuple(
            decision.record_id for decision in decisions if decision.action == "archive"
        )
        archive_receipt = ArchiveReceipt(
            namespace=namespace,
            applied=apply,
            archived_record_ids=archived_ids,
            authorization=authorization,
            reason=f"reference-aware retention under {self.retention_policy.policy_version}",
            actor=principal.audit_subject,
            created_at=now,
        )
        if apply and archived_ids:
            by_id = {record.record_id: record for record in records}
            status_events = tuple(
                MemoryStatusEvent(
                    record_id=record_id,
                    previous_state=by_id[record_id].state,
                    new_state=MemoryState.ARCHIVED,
                    reason=archive_receipt.reason,
                    actor=principal.audit_subject,
                    occurred_at=now,
                    receipt_id=archive_receipt.receipt_id,
                )
                for record_id in archived_ids
            )
            # Archiving withdraws the record from active retrieval, so its
            # projection must be withdrawn too. This is retirement, not privacy
            # erasure: the canonical content is preserved (ADR-074).
            retire_events = tuple(
                event
                for record_id in archived_ids
                for event in self._target_events(
                    "memory.record.retire",
                    record_id,
                    namespace,
                    {
                        "record_id": str(record_id),
                        "reason": archive_receipt.reason,
                        "archive_receipt_id": str(archive_receipt.receipt_id),
                    },
                    self._copy_holders(record_id),
                    now=now,
                )
            )
            self.store.commit_archive(
                SERVICE_WRITE_CAPABILITY,
                archive_receipt,
                status_events=status_events,
                outbox_events=retire_events,
            )
        return RetentionReceipt(
            namespace=namespace,
            applied=apply,
            decisions=decisions,
            archive_receipt=archive_receipt,
            created_at=now,
        )

    def complete_verified_deletion(
        self,
        record_id: UUID,
        receipt_id: UUID,
        *,
        completed_at: datetime,
        actor: str,
    ) -> None:
        """Complete a verified deletion once every projection copy is erased (F05).

        DELETION_PENDING becomes DELETED and the deletion receipt is marked
        COMPLETE. This is the control plane's completion path: the service
        holds ``SERVICE_WRITE_CAPABILITY``, so this method is where the store's
        completion will receive it once the store requires it (F05 step 2,
        lane STO, ADR-007 amendment 2026-11-23). It serves a system process
        (the outbox worker), not a principal; the store refuses while any
        projection link remains and is idempotent for an already-DELETED
        record (ADR-084).
        """

        self.store.complete_deletion(
            SERVICE_WRITE_CAPABILITY,
            record_id,
            receipt_id,
            completed_at=completed_at,
            actor=actor,
        )

    def delete(self, principal: MemoryPrincipal, request: DeletionRequest) -> DeletionReceipt:
        record = self._read_for(
            principal, request.record_id, foreign="deletion target belongs to a different tenant"
        )
        if record is None:
            raise StoreError(f"record not found: {request.record_id}")
        if record.tenant_id != principal.tenant_id and not principal.can_cross_tenant:
            raise AuthorizationError("deletion target belongs to a different tenant")
        authorization = self.namespace_policy.require(
            principal,
            AuthorizationAction.ADMIN,
            record.namespace,
        )
        if record.state in {MemoryState.DELETION_PENDING, MemoryState.DELETED}:
            # A second request would mint a second tombstone, receipt, and
            # erase event over content that is already gone. The first receipt
            # is the deletion's evidence; a pending erasure completes through
            # the outbox on its own.
            raise AdmissionError(
                f"record {record.record_id} is already {record.state.value}; "
                "verified deletion was recorded once and is not repeated"
            )
        now = self.clock.now()
        tombstone_digest = sha256_text(
            canonical_json(
                {
                    "record_id": str(record.record_id),
                    "tenant_id": record.tenant_id,
                    "namespace": record.namespace,
                    "reason_digest": sha256_text(request.reason),
                    "verification_reference_digest": sha256_text(request.verification_reference),
                    "requested_by": principal.audit_subject,
                    "requested_at": now,
                }
            )
        )
        # The erasure set is every provider copy canonical state knows about,
        # not the targets configured today: a copy held by a target that has
        # since been disabled or removed must still be erased (ADR-084).
        erase_targets = self._copy_holders(record.record_id)
        if request.dry_run:
            return DeletionReceipt(
                record_id=record.record_id,
                namespace=record.namespace,
                status=DeletionStatus.DRY_RUN,
                tombstone_digest=tombstone_digest,
                authorization=authorization,
                reason=request.reason,
                verification_reference=request.verification_reference,
                projection_targets=erase_targets,
                requested_by=principal.audit_subject,
                created_at=now,
            )

        projection_enabled = bool(erase_targets)
        receipt_id = uuid4()
        events = tuple(
            self._target_events(
                "memory.record.erase",
                record.record_id,
                record.namespace,
                {
                    "record_id": str(record.record_id),
                    "deletion_receipt_id": str(receipt_id),
                },
                erase_targets,
                now=now,
            )
        )
        status = (
            DeletionStatus.PENDING_PROJECTION if projection_enabled else DeletionStatus.COMPLETE
        )
        receipt = DeletionReceipt(
            receipt_id=receipt_id,
            record_id=record.record_id,
            namespace=record.namespace,
            status=status,
            tombstone_digest=tombstone_digest,
            authorization=authorization,
            reason=request.reason,
            verification_reference=request.verification_reference,
            projection_event_id=events[0].event_id if events else None,
            projection_event_ids=tuple(event.event_id for event in events),
            projection_targets=erase_targets,
            requested_by=principal.audit_subject,
            created_at=now,
            completed_at=now if not projection_enabled else None,
        )
        redacted_state = MemoryState.DELETION_PENDING if projection_enabled else MemoryState.DELETED
        redacted_record = record.model_copy(
            update={
                "content": f"[deleted:{receipt.tombstone_id}]",
                "assertion": None,
                "provenance": Provenance(
                    source="verified-deletion",
                    extraction_method="privacy-deletion/v1",
                    source_trust=door_trust_cap(principal),
                    transformed_at=now,
                ),
                "evidence": (),
                "confidence": Confidence(score=0.0, evidence_count=0),
                "state": redacted_state,
                "tags": ("deleted", "privacy-tombstone"),
                "metadata": {
                    "tombstone_id": str(receipt.tombstone_id),
                    "tombstone_digest": tombstone_digest,
                    "deletion_receipt_id": str(receipt.receipt_id),
                },
                "normalized_digest": tombstone_digest,
                "original_digest": tombstone_digest,
                "consent": None,
            }
        )
        self.store.commit_deletion(
            SERVICE_WRITE_CAPABILITY,
            receipt,
            redacted_record,
            outbox_events=events,
            status_event=MemoryStatusEvent(
                record_id=record.record_id,
                previous_state=record.state,
                new_state=redacted_state,
                reason="verified deletion tombstoned the record",
                actor=principal.audit_subject,
                occurred_at=now,
                receipt_id=receipt.receipt_id,
            ),
        )
        return receipt

    def prune(self, principal: MemoryPrincipal, namespace: str, *, apply: bool) -> ArchiveReceipt:
        """Compatibility surface for archive-first retention."""

        return self.apply_retention(principal, namespace, apply=apply).archive_receipt

    def rebuild_projection(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        apply: bool,
        limit: int = 1_000,
        reason: str = "projection rebuild",
        target: str | None = None,
    ) -> ProjectionRebuildReceipt:
        """Re-project active canonical records that have no live projection.

        Retirement under a withdraw-only provider removes the projected copy
        (ADR-076), so this is how it is undone: every active record without a
        projection link is queued for projection again. Projections are
        derivations, so rebuilding is always safe and never touches canonical
        state.

        Missing copies are found per target: a record that lacks a link for
        one target is queued for that target only, and a healthy copy in
        another target is left alone. ``target`` limits the rebuild to one
        target identity; by default every delivering target is considered
        (ADR-084).
        """

        authorization = self.namespace_policy.require(
            principal,
            AuthorizationAction.MAINTAIN if apply else AuthorizationAction.READ,
            namespace,
        )
        selected: tuple[ProjectionTargetBinding, ...]
        if target is not None:
            binding = self.projections.target(target)
            if not binding.delivers:
                raise StoreError(
                    f"projection target {target} is {binding.mode.value}; it receives no deliveries"
                )
            selected = (binding,)
        else:
            selected = self.projections.delivery_targets()
        if not selected:
            raise StoreError("projection backend is 'none'; there is nothing to rebuild")
        now = self.clock.now()
        queued_by_target: dict[str, tuple[UUID, ...]] = {}
        event_list: list[OutboxEvent] = []
        queued: dict[UUID, None] = {}
        stale_scope: dict[UUID, None] = {}
        active_records = self.store.list_records(
            principal.tenant_id,
            namespace,
            states=(MemoryState.ACTIVE,),
            limit=limit,
        )
        # Records the graph is not meant to hold are neither queued nor missing.
        total_active = sum(1 for record in active_records if is_projected(record.tags))
        for binding in selected:
            candidates = self.store.list_unprojected_records(
                principal.tenant_id,
                namespace,
                binding.identity,
                limit=limit,
                exclude_tags=UNPROJECTED_TAGS,
            )
            rescoped, stale = self._rescope_candidates(
                binding, candidates, principal.tenant_id, namespace, limit
            )
            stale_scope.update(dict.fromkeys(stale))
            candidates = [
                *candidates,
                *(record for record in rescoped if is_projected(record.tags)),
            ]
            queued_by_target[binding.identity] = tuple(record.record_id for record in candidates)
            for record in candidates:
                queued[record.record_id] = None
                event_list.extend(
                    self._target_events(
                        "memory.record.project",
                        record.record_id,
                        namespace,
                        {
                            "record_id": str(record.record_id),
                            "schema_version": record.schema_version,
                            "rebuild": True,
                        },
                        (binding.identity,),
                        now=now,
                    )
                )
        events = tuple(event_list)
        receipt = ProjectionRebuildReceipt(
            namespace=namespace,
            projection_name=selected[0].projection_name,
            applied=apply,
            considered_record_count=total_active,
            already_projected_count=max(total_active - len(queued), 0),
            queued_record_ids=tuple(queued),
            stale_scope_record_ids=tuple(stale_scope),
            outbox_event_ids=tuple(event.event_id for event in events),
            target_identities=tuple(binding.identity for binding in selected),
            queued_by_target=queued_by_target,
            authorization=authorization,
            reason=reason,
            actor=principal.audit_subject,
            created_at=now,
        )
        if apply and events:
            self.store.commit_projection_rebuild(
                SERVICE_WRITE_CAPABILITY, receipt, outbox_events=events
            )
        return receipt

    def _rescope_candidates(
        self,
        binding: ProjectionTargetBinding,
        candidates: list[MemoryRecord],
        tenant_id: str,
        namespace: str,
        limit: int,
    ) -> tuple[list[MemoryRecord], list[UUID]]:
        """Linked records this target must project again, and which were stale.

        A live link written under an older provider scope scheme points at a
        copy in the wrong provider group; it is re-projected, not trusted
        (ADR-085). A withdrawn link survives only to carry legacy erasure
        obligations (ADR-092), so its record has no live copy here. Providers
        without scoped groups declare no scheme and have nothing to rescope.
        """

        scope_scheme = getattr(binding.adapter, "scope_scheme", None)
        if scope_scheme is None:
            return [], []
        # Every active record is scanned and only the queued batch is capped:
        # a fixed newest page would hide stale links in older records from
        # every invocation, and the rebuild loop could never finish.
        active_records = self.store.list_records(
            tenant_id, namespace, states=(MemoryState.ACTIVE,), limit=None
        )
        queued = {record.record_id for record in candidates}
        extra: list[MemoryRecord] = []
        stale: list[UUID] = []
        for record in active_records:
            if len(candidates) + len(extra) >= limit:
                break
            if record.record_id in queued:
                continue
            link = self.store.get_projection_link(record.record_id, binding.identity)
            if link is None:
                continue
            if link_withdrawn(link):
                extra.append(record)
            elif link.metadata.get("scope_scheme") != scope_scheme:
                extra.append(record)
                stale.append(record.record_id)
        return extra, stale

    def _projection_label(self) -> str:
        """The projection name receipts carry: the delivering projection's, else any."""

        bindings = self.projections.delivery_targets() or self.projections.targets
        return bindings[0].projection_name

    def release_legacy_projection_copies(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        store_destruction_reference: str,
        apply: bool,
        limit: int | None = None,
        reason: str = "legacy projection store destroyed",
    ) -> LegacyProjectionReleaseReceipt:
        """Release legacy projection copies once their retained store is destroyed.

        A stale-scope re-projection (ADR-085) leaves the superseded copy in the
        provider store kept for rollback; the link records it as an erasure
        obligation, and verified deletion of that record stays pending while
        it is outstanding. Releasing asserts that the retained store no longer
        exists, so those deletions complete; active records simply drop the
        obligation (ADR-092). Requires ADMIN, as deletion does.
        """

        authorization = self.namespace_policy.require(
            principal, AuthorizationAction.ADMIN, namespace
        )
        if not self.projections.targets:
            raise StoreError("projection backend is 'none'; there are no legacy copies")
        now = self.clock.now()
        cutover = self._release_cutover(principal.tenant_id, namespace, now, apply=apply)
        plan = _ReleasePlan()
        records = self.store.list_records(principal.tenant_id, namespace, states=(), limit=limit)
        for record in records:
            # Every target's link, configured or not: a copy is an obligation
            # wherever it was left (ADR-084).
            links = self.store.list_projection_links(record.record_id)
            if apply and cutover is not None:
                for link in links:
                    _require_predates_cutover(legacy_copies(link), cutover)
            plan.add(record, links)
        receipt = LegacyProjectionReleaseReceipt(
            namespace=namespace,
            projection_name=self._projection_label(),
            applied=apply,
            released_record_ids=tuple(plan.released),
            released_copy_count=plan.copy_count,
            completed_deletion_record_ids=tuple(plan.completed),
            authorization=authorization,
            store_destruction_reference=store_destruction_reference,
            reason=reason,
            actor=principal.audit_subject,
            created_at=now,
            cutover_receipt_id=cutover.receipt_id if cutover else None,
        )
        if apply and plan.released:
            # One capability-gated transaction: the evidence (receipt), the
            # link changes and the deletion completions land together or not
            # at all, so a crash cannot strand a deletion without its
            # obligation (ADR-036, ADR-092).
            self.store.commit_legacy_projection_release(
                SERVICE_WRITE_CAPABILITY,
                receipt,
                link_updates=tuple(plan.link_updates),
                link_removals=tuple(plan.link_removals),
                deletion_completions=tuple(plan.deletion_completions),
                expected_links=tuple(plan.expected_links),
            )
        return receipt

    def _release_cutover(
        self, tenant_id: str, namespace: str, now: datetime, *, apply: bool
    ) -> GraphCutoverReceipt | None:
        """The cutover governing a release; raise when an applied release is premature.

        GI-090: releasing asserts the previous store is gone. That store must
        not be destroyed before the cutover is recorded, nor while its
        rollback window is open (ADR-093). A preview is never refused.
        """

        cutovers = self.store.list_graph_cutovers(tenant_id, namespace)
        cutover = cutovers[-1] if cutovers else None
        if not apply:
            return cutover
        if cutover is None:
            raise CutoverNotReady(
                "no graph cutover is recorded for this namespace; "
                "run record-graph-cutover before releasing legacy copies"
            )
        if now < cutover.rollback_window_ends_at:
            raise CutoverNotReady(
                "the rollback window of cutover "
                f"{cutover.receipt_id} ends at {cutover.rollback_window_ends_at.isoformat()}; "
                "the previous projection store must be kept until then"
            )
        return cutover

    def graph_cutovers(
        self, principal: MemoryPrincipal, namespace: str
    ) -> list[GraphCutoverReceipt]:
        """The caller's recorded graph cutovers for a namespace, oldest first.

        Receipts name bindings, change references and actors, so reading them
        requires ADMIN on the namespace, as recording them does (ADR-093).
        """

        self.namespace_policy.require(principal, AuthorizationAction.ADMIN, namespace)
        return self.store.list_graph_cutovers(principal.tenant_id, namespace)

    def record_graph_cutover(
        self,
        principal: MemoryPrincipal,
        namespace: str,
        *,
        previous_binding: str,
        new_binding: str,
        change_reference: str,
        rollback_window: timedelta,
        apply: bool,
        schema_fingerprint: str | None = None,
        graph_capabilities: tuple[str, ...] = (),
        reason: str = "graph projection cutover",
    ) -> GraphCutoverReceipt:
        """Record that a namespace's projection now serves from a new binding (GI-090).

        The receipt is written only when the cutover is ready: every ACTIVE
        record in the namespace has a live projection link under the current
        provider scope scheme, and the outbox is drained. It fixes the rollback
        window during which the previous store is kept; legacy releases stay
        refused until the window ends. Requires ADMIN (ADR-093).
        """

        authorization = self.namespace_policy.require(
            principal, AuthorizationAction.ADMIN, namespace
        )
        target = graph_projection_target(self.projections)
        if target is None:
            raise StoreError("projection backend is 'none'; there is no projection to cut over")
        if rollback_window < timedelta(0):
            raise CutoverNotReady("the rollback window cannot be negative")
        if previous_binding.strip() == new_binding.strip():
            raise CutoverNotReady("the new binding must differ from the previous binding")
        now = self.clock.now()
        scheme = getattr(target.adapter, "scope_scheme", None)
        active = self.store.list_records(
            principal.tenant_id, namespace, states=(MemoryState.ACTIVE,), limit=None
        )
        # A link proves the provider accepted the write; Graphiti ingests
        # asynchronously and can drop it, so an adapter that can list its
        # episodes must also confirm each copy exists (ADR-093).
        confirm = getattr(target.adapter, "confirmed_records", None)
        confirmed = confirm(principal.tenant_id, namespace) if callable(confirm) else None
        unprojected: list[UUID] = []
        for record in active:
            link = self.store.get_projection_link(record.record_id, target.identity)
            if (
                link is None
                or link_withdrawn(link)
                or link.metadata.get("scope_scheme") != scheme
                or (confirmed is not None and record.record_id not in confirmed)
            ):
                unprojected.append(record.record_id)
        backlog = self.store.outbox_backlog()
        ready = not unprojected and backlog == 0
        receipt = GraphCutoverReceipt(
            tenant_id=principal.tenant_id,
            namespace=namespace,
            projection_name=target.projection_name,
            applied=apply and ready,
            previous_binding=previous_binding.strip(),
            new_binding=new_binding.strip(),
            change_reference=change_reference,
            cut_over_at=now,
            rollback_window_ends_at=now + rollback_window,
            scope_scheme=scheme,
            active_record_count=len(active),
            projected_record_count=len(active) - len(unprojected),
            unprojected_record_ids=tuple(unprojected),
            outbox_backlog=backlog,
            schema_fingerprint=schema_fingerprint,
            graph_capabilities=graph_capabilities,
            ready=ready,
            authorization=authorization,
            reason=reason,
            actor=principal.audit_subject,
            created_at=now,
        )
        if apply:
            if not ready:
                raise CutoverNotReady(
                    f"{len(unprojected)} active record(s) are not projected and confirmed under "
                    f"the new binding and {backlog} outbox event(s) are undelivered; rebuild the "
                    "projection and drain the outbox before recording the cutover"
                )
            self.store.commit_graph_cutover(SERVICE_WRITE_CAPABILITY, receipt)
        return receipt

    def health(self) -> HealthReport:
        store_health = self.store.health()
        projection_health = self.projections.health()
        # The backlog is read from the canonical store, so a store that went
        # away between the probe and this read must report unhealthy (503),
        # not escape as an unhandled error (500). StoreError text is already
        # redacted by the adapter; only the reason code is published (U-011).
        try:
            outbox_backlog = self.store.outbox_backlog()
        except StoreError as exc:
            log.warning("canonical store outbox backlog unavailable: %s", exc)
            outbox_backlog = 0
            store_health = {
                "name": store_health.get("name", "store"),
                "healthy": False,
                "reason": STORE_UNAVAILABLE,
            }
        degraded: list[str] = []
        if not store_health.get("healthy"):
            status = OperationStatus.FAILED
            degraded.append("canonical store is unhealthy")
        elif self.projections.enabled and not projection_health.get("healthy"):
            status = OperationStatus.PARTIAL
            degraded.append("projection is unhealthy")
        else:
            status = OperationStatus.COMPLETE
        return HealthReport(
            status=status,
            package_version=PACKAGE_VERSION,
            schema_version=MEMORY_SCHEMA_VERSION,
            store=store_health,
            projection=projection_health,
            outbox_backlog=outbox_backlog,
            degraded_reasons=tuple(degraded),
            checked_at=self.clock.now(),
        )

    def stats(self) -> dict[str, object]:
        return self.store.stats()

    def export_bundle(
        self,
        principal: MemoryPrincipal,
        request: ExportRequest,
        *,
        signing_key: bytes | None = None,
    ) -> ExportBundle:
        """A sealed, as-of selection of the caller's authorized records (M-F).

        A read: the store walk is confined to the principal's tenant and every
        namespace needs a READ grant, exactly as ``list_page``. The bundle is
        sealed here, with the service clock, so the CLI and the MCP door share
        one implementation.
        """

        return build_export_bundle(
            self.store,
            self.namespace_policy,
            principal,
            request,
            clock=self.clock,
            signing_key=signing_key,
        )

    def list_page(
        self, principal: MemoryPrincipal, request: MemoryListRequest
    ) -> MemoryListReceipt:
        """One page of ``memory.list`` (M-C2): an enumeration, not a search.

        Every namespace needs a read grant. Quarantined records are visible to
        an administrator only, as for ``get``; deleted records are never
        listed. The page is confined to the principal's own tenant by the
        store's predicate.
        """

        namespaces = tuple(dict.fromkeys(request.namespaces))
        for namespace in namespaces:
            self.namespace_policy.require(principal, AuthorizationAction.READ, namespace)
        if request.include_quarantined and not principal.is_admin:
            raise AuthorizationError("quarantined records require administrator authority")
        states = request.states()
        page = self.store.list_record_page(
            principal.tenant_id,
            namespaces,
            states=states,
            selectors=request.selectors(),
            after=request.position(),
            limit=request.limit,
        )
        scanned = page.scanned_position
        next_cursor = (
            encode_list_cursor(scanned, filter_digest=request.filter_digest())
            if page.has_more and scanned is not None
            else None
        )
        return MemoryListReceipt(
            # A page holding a row the store could not decode is incomplete,
            # never a silent COMPLETE (MEM-I8b). The list receipt has no detail
            # field, so PARTIAL is the whole report.
            status=OperationStatus.PARTIAL if page.refused else OperationStatus.COMPLETE,
            namespaces_authorized=namespaces,
            states=states,
            memory_classes=request.memory_classes,
            tags=request.tags,
            author=request.author,
            recorded_after=request.recorded_after,
            idempotency_key=request.idempotency_key,
            limit=request.limit,
            records=page.records,
            next_cursor=next_cursor,
        )
