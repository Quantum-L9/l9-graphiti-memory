# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/ports/record_store.py
#   layer: port
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Canonical record-store protocol."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Protocol
from uuid import UUID

from l9_graphite_memory.contracts import (
    ArchiveReceipt,
    ConflictLinkReceipt,
    DeletionReceipt,
    GraphCutoverReceipt,
    LegacyProjectionReleaseReceipt,
    LifecycleTransitionReceipt,
    MaintenanceRunReceipt,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryStatusEvent,
    OutboxEvent,
    OutboxStatus,
    PhaseLockReceipt,
    ProjectionLink,
    ProjectionRebuildReceipt,
    ProjectionRetirementReceipt,
    WriteReceipt,
)
from l9_graphite_memory.contracts.generated_data import (
    RevalidationRequirement,
    SourceInvalidationEvent,
    SourceSelectorRecord,
)
from l9_graphite_memory.contracts.listing import (
    NO_LIST_SELECTORS,
    ListPosition,
    ListSelectors,
    RecordPage,
    RefusedRow,
)

from .phase_lock import PhaseLockPrecondition
from .service_capability import ServiceWriteCapability

#: Canonical search candidate window, as a multiple of the request limit. One
#: policy for every store: the stores used to disagree (x10 in memory, x20 in
#: SQLite and PostgreSQL), so the same request could find a record on one
#: backend and miss it on another (ADR-039 amendment 2026-11-22).
SEARCH_CANDIDATE_WINDOW_FACTOR: Final[int] = 20


#: Most ids one reverse lookup may name (M-E). A search page asks for its hits.
REFERENCE_LOOKUP_MAX_IDS = 500
#: Most referencing records one reverse lookup returns.
REFERENCE_LOOKUP_LIMIT = 1_000


def state_as_of(
    events: Sequence[MemoryStatusEvent], current: MemoryState, at: datetime
) -> MemoryState:
    """A record's lifecycle state at transaction time ``at``, from its status events.

    The ``new_state`` of the last event at or before ``at``. A record with no
    event by then (a legacy row) is in the ``previous_state`` of its first later
    event, else its current state. Ties order by ``event_id`` so every store
    agrees (M-E as-of read, F1).
    """

    ordered = sorted(events, key=lambda item: (item.occurred_at, str(item.event_id)))
    earlier = [item for item in ordered if item.occurred_at <= at]
    if earlier:
        return earlier[-1].new_state
    later = [item for item in ordered if item.occurred_at > at]
    if later and later[0].previous_state is not None:
        return later[0].previous_state
    return current


def require_reference_lookup(record_ids: tuple[UUID, ...], limit: int) -> None:
    """Refuse a reverse lookup outside the port's bounds, on every store alike."""

    if len(record_ids) > REFERENCE_LOOKUP_MAX_IDS:
        raise ValueError(
            f"reverse lookup names {len(record_ids)} ids; at most {REFERENCE_LOOKUP_MAX_IDS}"
        )
    if limit < 1:
        raise ValueError("reverse lookup limit must be at least 1")


def search_candidate_window(limit: int) -> int:
    """Number of most-recent candidates a store returns for ``limit`` hits."""

    return limit * SEARCH_CANDIDATE_WINDOW_FACTOR


#: Characters outside ASCII whose Python lower case contains an ASCII letter
#: (U+0130 LATIN CAPITAL LETTER I WITH DOT ABOVE, U+212A KELVIN SIGN). The
#: ranking policy's phrase bonus compares ``str.lower()`` forms, so content
#: holding one of them can phrase-match a query the store's ASCII-only
#: ``lower`` would not see; a row whose content holds one always passes the
#: pre-filter.
LEXICAL_PREFILTER_UNICODE_FOLDS: Final[tuple[str, ...]] = ("\u0130", "\u212a")

_ASCII_LOWER: Final[dict[int, int]] = {code: code + 32 for code in range(ord("A"), ord("Z") + 1)}


def search_lexical_terms(request: MemorySearchRequest) -> tuple[str, ...]:
    """The terms a store's lexical pre-filter keeps a candidate for, or ``()``.

    MEM-WINDOW-LEXICAL (ADR-039 amendment 2026-12-11): the store cuts its
    recency window only over records that *could* score lexical relevance
    above zero, so a lexically exact older record is not lost behind newer
    records that share no query term. This is a superset filter, never a
    scorer: a row is kept when any term is an ASCII substring of its lower-cased
    ``content`` or serialized assertion. The terms come from the ranking
    policy's own tokenizer -- one owner of lexical semantics -- deduplicated
    and sorted so every store composes the same predicate.

    ``()`` means no pre-filter: the query yields no token, a token is not
    ASCII (defensive; the tokenizer is ASCII-only), or the request carries an
    identity selector (tags, author, idempotency key), whose records are
    returned whatever their text (``has_identity_selector``).
    """

    if request.has_identity_selector:
        return ()
    # Imported here: the retrieval package imports this port at load time.
    from l9_graphite_memory.retrieval.ranking import RankingPolicy

    terms = tuple(sorted(RankingPolicy.tokens(request.query)))
    if not terms or not all(term.isascii() for term in terms):
        return ()
    return terms


def lexical_assertion_text(record: MemoryRecord) -> str | None:
    """A record's assertion serialized exactly as the SQL stores persist ``assertion_json``."""

    if record.assertion is None:
        return None
    return json.dumps(
        record.assertion.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def lexical_prefilter_needles(request: MemorySearchRequest) -> tuple[str, ...]:
    """The substrings a store's lexical pre-filter looks for, or ``()`` for none.

    The :func:`search_lexical_terms`, then the
    :data:`LEXICAL_PREFILTER_UNICODE_FOLDS`. A row is kept when any needle is a
    substring of its ASCII-lower-cased ``content`` or serialized assertion. An
    ASCII-only ``lower`` leaves the fold characters as they are, and the
    serialized assertion escapes every non-ASCII character, so a fold needle
    matches exactly the content that holds one.
    """

    terms = search_lexical_terms(request)
    if not terms:
        return ()
    return terms + LEXICAL_PREFILTER_UNICODE_FOLDS


def lexical_prefilter_admits(
    needles: tuple[str, ...], content: str, assertion_text: str | None
) -> bool:
    """Whether a row passes the lexical pre-filter: the Python form of the store predicate.

    ASCII-only lower case of ``content`` and of the serialized assertion, then
    substring containment of any needle. ``()`` admits every row.
    """

    if not needles:
        return True
    haystacks = [content.translate(_ASCII_LOWER)]
    if assertion_text:
        haystacks.append(assertion_text.translate(_ASCII_LOWER))
    return any(needle in haystack for needle in needles for haystack in haystacks)


@dataclass(frozen=True)
class SearchCandidateWindow:
    """The canonical candidates one search read, and whether the window was full.

    ``records`` are the most recent records matching every selector the store
    applies -- tenant, namespace, lifecycle state, memory class, confidence,
    valid time, transaction time, and the tag selector -- newest first, at most
    ``window`` of them. ``truncated`` is True when more records matched those
    selectors than the window holds, so selection that happens after the store
    (lexical relevance) may have missed an older match. A store proves it by
    reading one row past the window; it never guesses (ADR-039 amendment 2026-11-22).
    Without an identity selector, the store also applies the lexical
    pre-filter (:func:`search_lexical_terms`) before the cut, so the window
    holds only records that could score lexical relevance above zero, and
    ``truncated`` counts only those (ADR-039 amendment 2026-12-11).
    """

    records: tuple[MemoryRecord, ...]
    window: int
    truncated: bool
    #: Rows in the window that could not be decoded (MEM-I8b): reported,
    #: never silently dropped.
    refused: tuple[RefusedRow, ...] = ()


class RecordList(list[MemoryRecord]):
    """``list_records`` result: the decoded records plus any refused rows.

    A ``list`` so every existing caller is unchanged; ``refused`` names the
    rows of the namespace that ``SchemaRegistry.read_record`` refused
    (MEM-I8b). Internal to the store port.
    """

    def __init__(
        self, records: Sequence[MemoryRecord] = (), refused: Sequence[RefusedRow] = ()
    ) -> None:
        super().__init__(records)
        self.refused: tuple[RefusedRow, ...] = tuple(refused)


def refused_rows(records: Sequence[MemoryRecord]) -> tuple[RefusedRow, ...]:
    """The refused rows a store read reported alongside *records*, if any."""

    return tuple(getattr(records, "refused", ()))


class RecordStore(Protocol):
    name: str

    def initialize(self) -> None: ...

    def close(self) -> None: ...

    def health(self) -> dict[str, Any]: ...

    def commit_write(
        self,
        capability: ServiceWriteCapability,
        record: MemoryRecord | None,
        receipt: WriteReceipt,
        *,
        outbox_events: tuple[OutboxEvent, ...] = (),
        status_events: tuple[MemoryStatusEvent, ...] = (),
        expected_phase_lock: PhaseLockPrecondition | None = None,
    ) -> None:
        """Commit one canonical write atomically.

        When ``expected_phase_lock`` is supplied the implementation must
        re-verify its ``expected_snapshot_digest`` against the namespace's live
        active records *inside* the committing transaction, and raise
        ``PhaseLockSnapshotConflict`` when it no longer matches. Verifying
        before the transaction is not sufficient: a concurrent writer sharing
        the store can change the namespace in between (ADR-079).

        When the record's ``(tenant_id, namespace, idempotency_key)`` is already
        held by another record the implementation must raise
        ``IdempotencyConflict`` and leave nothing behind, so the service can
        resolve the race into a DUPLICATE receipt (ADR-008).
        """
        ...

    def get_record(self, record_id: UUID) -> MemoryRecord | None:
        """Identity-only read: the record with this id, whatever its tenant.

        Confinement is the caller's job. Code serving a principal reads
        through :meth:`get_record_for_tenant` instead, so a record of another
        tenant is indistinguishable from a missing one (F13). This primitive
        remains for system processes that hold no tenant, such as the outbox
        worker resolving an event's aggregate.
        """

    def get_record_for_tenant(self, tenant_id: str, record_id: UUID) -> MemoryRecord | None:
        """The record with this id only if it belongs to ``tenant_id``.

        The tenant is part of the store's own predicate, so a mismatch reads
        as ``None`` and never returns another tenant's payload (F13).
        """

    def find_by_idempotency(
        self,
        tenant_id: str,
        namespace: str,
        idempotency_key: str,
    ) -> MemoryRecord | None: ...

    def find_by_digest(
        self,
        tenant_id: str,
        namespace: str,
        normalized_digest: str,
    ) -> MemoryRecord | None:
        """The oldest active record in this tenant and namespace with this digest.

        Advisory only: it feeds the same-digest hint on a write receipt and
        never governs admission (ADR-071). Served by ``idx_records_digest``.
        """

    def search_records(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> list[MemoryRecord]:
        """The records of :meth:`search_record_window`, as a list."""

    def search_record_window(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> SearchCandidateWindow:
        """Read the canonical search candidates and report window exhaustion.

        The tag selector is applied inside the store's own predicate, before
        the window is cut: every requested tag must be on the record. A tag
        match therefore can never be displaced by newer untagged records. The
        M-C1 selectors are predicate terms in the same way: ``author`` equals
        ``provenance.source_agent_id``, ``recorded_after`` is an exclusive
        lower bound on ``recorded_at``, and ``idempotency_key`` equals the
        record's key. The window is ``search_candidate_window(request.limit)``
        on every store.
        """

    def get_record_states_as_of(
        self,
        tenant_id: str,
        record_ids: tuple[UUID, ...],
        at: datetime,
    ) -> dict[UUID, MemoryState]:
        """Each record's lifecycle state at transaction time ``at`` (M-E, F1).

        Only records of ``tenant_id`` recorded at or before ``at`` appear; the
        state is :func:`state_as_of` over the record's status events. At most
        ``REFERENCE_LOOKUP_MAX_IDS`` ids.
        """

    def list_referencing_records(
        self,
        tenant_id: str,
        namespace: str,
        record_ids: tuple[UUID, ...],
        *,
        limit: int = REFERENCE_LOOKUP_LIMIT,
    ) -> list[MemoryRecord]:
        """Records in one tenant and namespace whose ``references`` name any id.

        The reverse of ``MemoryRecord.references`` (MEM-STATE-01 M-E): every
        lifecycle state, most recently recorded first, at most ``limit``
        records. ``record_ids`` is at most ``REFERENCE_LOOKUP_MAX_IDS`` ids;
        an empty tuple returns ``[]``. Postgres answers from the GIN index
        ``idx_records_references``; SQLite reads ``json_each``.
        """

    def list_records(
        self,
        tenant_id: str,
        namespace: str,
        *,
        states: tuple[MemoryState, ...] = (),
        limit: int | None = 1_000,
    ) -> list[MemoryRecord]:
        """Most-recent-first records in one namespace.

        A store returns a :class:`RecordList`: a row ``SchemaRegistry`` refuses
        is reported in ``refused`` and the rest of the namespace still reads
        (MEM-I8b).

        ``limit=None`` returns every matching record. The phase-lock snapshot
        digest is computed over the complete active set, so the service must be
        able to read the same set the store re-verifies in-transaction; a
        bounded listing there would make the two digests disagree (ADR-079).
        """

    def list_record_page(
        self,
        tenant_id: str,
        namespaces: tuple[str, ...],
        *,
        states: tuple[MemoryState, ...],
        selectors: ListSelectors = NO_LIST_SELECTORS,
        after: ListPosition | None = None,
        limit: int,
    ) -> RecordPage:
        """One page of ``memory.list``, in ascending ``(recorded_at, record_id)`` order.

        Every filter is part of the store's own predicate: tenant, namespaces,
        lifecycle states, and every selector in ``selectors``, each matched as
        :meth:`ListSelectors.admits` defines it. ``after`` is exclusive: the page starts at the first
        record strictly after that position, with ties on ``recorded_at``
        broken by ``record_id`` as canonical lowercase text, so all stores
        return the same pages. ``has_more`` is proven by reading one row past
        ``limit``.
        """

    def transition_state(
        self, capability: ServiceWriteCapability, event: MemoryStatusEvent
    ) -> None:
        """Append one lifecycle event and move the record between states.

        A canonical mutation like the commit methods, so it carries the
        service-issued capability (ADR-036). Production callers go through
        ``MemoryService.transition_lifecycle`` so the transition commits with
        its receipt and projection intent; this single-event primitive exists
        for the adapters' own composition and for conformance work.
        """

    def commit_lifecycle(
        self,
        capability: ServiceWriteCapability,
        receipt: LifecycleTransitionReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        """Atomically record governed lifecycle transitions.

        The receipt, every status event, and the projection intent the
        transitions imply (retire on SUPERSEDED/ARCHIVED, project on
        reactivation) commit together or not at all, so the projection can
        never disagree with canonical state about what is current (ADR-074).
        """

    def find_source_selector_matches(
        self,
        tenant_id: str,
        *,
        repository: str | None,
        selector_type: str,
        selector_value: str,
    ) -> tuple[UUID, ...]:
        """ACTIVE records of this tenant owning an active structured selector.

        Equality on ``(repository, selector_type, selector_value)`` through the
        selector indexes; ``repository=None`` matches across repositories.
        Never matches on statement text (ADR-095).
        """

    def list_source_selectors(self, record_id: UUID) -> list[SourceSelectorRecord]:
        """Every structured selector row owned by one record, active or not."""

    def get_source_invalidation(
        self, tenant_id: str, event_id: str
    ) -> SourceInvalidationEvent | None:
        """The applied invalidation operation recorded under this identity."""

    def list_revalidation_requirements(self, record_id: UUID) -> list[RevalidationRequirement]:
        """Revalidation obligations a source invalidation created for a record."""

    def commit_source_invalidation(
        self,
        capability: ServiceWriteCapability,
        event: SourceInvalidationEvent,
        *,
        lifecycle_receipts: tuple[LifecycleTransitionReceipt, ...],
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
        revalidation_requirements: tuple[RevalidationRequirement, ...] = (),
    ) -> None:
        """Atomically apply one source invalidation operation (ADR-095).

        The operation record, every lifecycle receipt, status event,
        projection retirement intent and revalidation requirement commit
        together with the deactivation of the transitioned records' selectors,
        or nothing commits. An ``event`` whose ``(tenant_id, event_id)`` is
        already recorded raises ``IdempotencyConflict`` and leaves nothing
        behind. A status event whose expected previous state no longer holds
        raises ``StoreError`` and leaves nothing behind.

        Admission persists selectors inside ``commit_write`` itself, from
        ``source_selectors_for_record``; a privacy deletion removes them inside
        ``commit_deletion`` (ADR-095).
        """

    def save_phase_lock(
        self, capability: ServiceWriteCapability, receipt: PhaseLockReceipt
    ) -> None: ...

    def get_phase_lock(
        self, tenant_id: str, namespace: str, task_signature: str
    ) -> PhaseLockReceipt | None: ...

    def claim_outbox(
        self,
        *,
        limit: int,
        now: datetime,
        lease_seconds: int = 300,
        lease_owner: str = "outbox-worker",
    ) -> list[OutboxEvent]:
        """Lease due events, including any whose prior lease has expired."""
        ...

    def update_outbox(
        self,
        event_id: UUID,
        *,
        status: OutboxStatus,
        attempts: int,
        next_attempt_at: datetime,
        last_error: str | None,
        delivered_at: datetime | None = None,
        lease_id: UUID | None = None,
    ) -> None:
        """Settle a leased event. A non-matching ``lease_id`` must be rejected."""
        ...

    def outbox_backlog(self) -> int: ...

    def save_projection_link(self, link: ProjectionLink) -> None:
        """Upsert the link for ``(link.record_id, link.target_identity)``.

        A record holds one link per target it is projected into; saving a link
        for one target never replaces another target's link (ADR-084).
        """

    def save_projection_link_if_active(
        self, link: ProjectionLink, *, expected_previous: ProjectionLink | None
    ) -> bool:
        """Persist ``link`` only while its record is ACTIVE, in one atomic step.

        Returns ``False`` (and writes nothing) when the record is missing or
        no longer ACTIVE. The outbox worker uses this after a provider write,
        so a deletion, retirement or release that lands between its lifecycle
        check and the link write can never be followed by a live link
        (ADR-092).

        ``expected_previous`` is the link the replacement was derived from
        (``None`` when there was none). If the current link differs, for
        example because a legacy release cleared its obligations in the
        meantime, nothing is written and ``ProjectionLinkConflict`` is raised
        so the caller can re-derive from the current link.
        """

    def get_projection_link(
        self,
        record_id: UUID,
        target_identity: str,
    ) -> ProjectionLink | None: ...

    def list_projection_links(self, record_id: UUID) -> list[ProjectionLink]:
        """Every durable provider copy canonical state knows for this record.

        This, not the currently configured targets, is the erasure set of a
        privacy deletion (ADR-084).
        """

    def list_projection_target_identities(self) -> tuple[str, ...]:
        """Every target identity canonical state still owes lifecycle work to.

        The distinct identities of all persisted projection links plus those
        named by outbox events that are still pending, retrying, or leased. A
        runtime that cannot address one of them would strand that copy or
        event, so composition checks this set before activating (ADR-084).
        """

    def delete_projection_link(self, record_id: UUID, target_identity: str) -> None:
        """Remove one target's link; a link that does not exist is not an error."""

    def save_projection_retirement(self, receipt: ProjectionRetirementReceipt) -> None:
        """Record that a projection was withdrawn, and why, in canonical state."""
        ...

    def list_unprojected_records(
        self,
        tenant_id: str,
        namespace: str,
        target_identity: str,
        *,
        limit: int = 1_000,
        exclude_tags: tuple[str, ...] = (),
    ) -> list[MemoryRecord]:
        """Active records with no live projection link for this target.

        A record that carries any of ``exclude_tags`` is left out before ``limit``
        applies, so the excluded ones never fill a page.
        """
        ...

    def commit_projection_rebuild(
        self,
        capability: ServiceWriteCapability,
        receipt: ProjectionRebuildReceipt,
        *,
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        """Atomically record a rebuild and enqueue its projection events.

        A canonical mutation, so it requires the service-issued capability
        like the other four (ADR-036).
        """
        ...

    def commit_legacy_projection_release(
        self,
        capability: ServiceWriteCapability,
        receipt: LegacyProjectionReleaseReceipt,
        *,
        link_updates: tuple[ProjectionLink, ...] = (),
        link_removals: tuple[tuple[UUID, str], ...] = (),
        deletion_completions: tuple[tuple[UUID, UUID], ...] = (),
        expected_links: tuple[ProjectionLink, ...] = (),
    ) -> None:
        """Atomically record a legacy-copy release and apply its effects (ADR-092).

        One transaction persists the receipt, rewrites or removes the affected
        projection links, and completes each ``(record_id, deletion_receipt_id)``
        deletion that was waiting only on the released copies. Every link in
        ``expected_links`` (the state the release was planned from) must still
        be current, or nothing is applied: a concurrent outbox erasure cannot be
        overwritten by a stale plan. A canonical mutation, so it requires the
        service-issued capability (ADR-036).
        """

    def list_legacy_projection_releases(
        self, namespace: str
    ) -> list[LegacyProjectionReleaseReceipt]:
        """Applied legacy-copy releases for one namespace, oldest first."""

    def commit_graph_cutover(
        self, capability: ServiceWriteCapability, receipt: GraphCutoverReceipt
    ) -> None:
        """Append one applied graph cutover receipt to the operation ledger.

        Append-only: a later cutover supersedes an earlier one for the same
        namespace, and neither is ever updated or deleted. A canonical
        mutation, so it requires the service-issued capability (ADR-036, ADR-093).
        """

    def list_graph_cutovers(self, tenant_id: str, namespace: str) -> list[GraphCutoverReceipt]:
        """Applied graph cutovers for one tenant's namespace, oldest first."""

    def stats(self) -> dict[str, Any]: ...

    def save_maintenance_run(self, receipt: MaintenanceRunReceipt) -> None:
        """Append one maintenance run to the ledger."""
        ...

    def get_maintenance_watermark(self, tenant_id: str, namespace: str) -> datetime | None:
        """Watermark of the most recent applied run, or None if never run."""
        ...

    def find_maintenance_action_digests(self, tenant_id: str, namespace: str) -> frozenset[str]:
        """Digests of actions already applied, so a rerun does not repeat them."""
        ...

    def list_expired(
        self,
        tenant_id: str,
        namespace: str,
        *,
        before: datetime,
    ) -> list[MemoryRecord]: ...

    def commit_archive(
        self,
        capability: ServiceWriteCapability,
        receipt: ArchiveReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None: ...

    def commit_conflict_links(
        self,
        capability: ServiceWriteCapability,
        receipt: ConflictLinkReceipt,
    ) -> None:
        """Atomically record that pairs of records contradict each other.

        Every link in the receipt is written to ``conflicts_with`` on both
        records, and the receipt is persisted, in one transaction. A link that
        already exists on a record is left as is. The link is what the
        conflict report, phase locks, and promotion consult; it is resolved by
        a later supersession or archive of one side, never by removing it
        (ADR-081).
        """

    def commit_deletion(
        self,
        capability: ServiceWriteCapability,
        receipt: DeletionReceipt,
        redacted_record: MemoryRecord,
        *,
        outbox_event: OutboxEvent | None = None,
        outbox_events: tuple[OutboxEvent, ...] = (),
        status_event: MemoryStatusEvent,
    ) -> None:
        """Atomically tombstone a record under a verified deletion receipt.

        ``status_event`` is the lifecycle evidence for the transition into
        DELETION_PENDING or DELETED; the append-only ledger must record privacy
        deletions like every other transition (ADR-024, ADR-057). The erase
        events, one per provider copy, commit in the same transaction
        (ADR-084); ``outbox_event`` is the single-event form.
        """

    def complete_deletion(
        self,
        capability: ServiceWriteCapability,
        record_id: UUID,
        receipt_id: UUID,
        *,
        completed_at: datetime,
        actor: str = "memory.outbox-worker",
    ) -> None:
        """Mark projection erasure confirmed: DELETION_PENDING becomes DELETED.

        Appends the DELETED lifecycle event attributed to ``actor`` and marks
        the deletion receipt COMPLETE. Idempotent for an already-DELETED record.
        A canonical mutation (it moves lifecycle state and appends to the
        lifecycle ledger), so it carries the service-issued capability like
        every other one (ADR-036 amendment 2026-11-24). The outbox worker
        reaches it through ``MemoryService.complete_verified_deletion``.
        Must raise ``StoreError`` while any projection link for the record
        remains: a deletion is complete only once every durable provider copy
        is erased (ADR-084).
        """
