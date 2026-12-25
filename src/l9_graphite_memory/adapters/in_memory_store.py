# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/adapters/in_memory_store.py
#   layer: adapter
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Deterministic in-memory store for tests and embedded ephemeral use."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from l9_graphite_memory.contracts import (
    ArchiveReceipt,
    ConflictLinkReceipt,
    DeletionReceipt,
    DeletionStatus,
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
    source_selectors_for_record,
)
from l9_graphite_memory.contracts.listing import (
    NO_LIST_SELECTORS,
    ListPosition,
    ListSelectors,
    RecordPage,
    list_order_key,
)
from l9_graphite_memory.errors import (
    IdempotencyConflict,
    PhaseLockSnapshotConflict,
    ProjectionLinkConflict,
    StoreError,
)
from l9_graphite_memory.ports.phase_lock import PhaseLockPrecondition, snapshot_digest
from l9_graphite_memory.ports.record_store import (
    REFERENCE_LOOKUP_LIMIT,
    RecordList,
    SearchCandidateWindow,
    lexical_assertion_text,
    lexical_prefilter_admits,
    lexical_prefilter_needles,
    require_reference_lookup,
    search_candidate_window,
    state_as_of,
)
from l9_graphite_memory.ports.service_capability import (
    ServiceWriteCapability,
    require_service_write_capability,
)


class InMemoryRecordStore:
    name = "memory"

    def __init__(self) -> None:
        self.records: dict[UUID, MemoryRecord] = {}
        self.receipts: dict[UUID, WriteReceipt] = {}
        self.archive_receipts: dict[UUID, ArchiveReceipt] = {}
        self.deletion_receipts: dict[UUID, DeletionReceipt] = {}
        self.idempotency: dict[tuple[str, str, str], UUID] = {}
        self.status_events: list[MemoryStatusEvent] = []
        self.outbox: dict[UUID, OutboxEvent] = {}
        self.phase_locks: dict[tuple[str, str, str], PhaseLockReceipt] = {}
        self.projection_links: dict[tuple[UUID, str], ProjectionLink] = {}
        self.maintenance_runs: list[MaintenanceRunReceipt] = []
        self.projection_retirements: list[ProjectionRetirementReceipt] = []
        self.projection_rebuilds: list[ProjectionRebuildReceipt] = []
        self.legacy_projection_releases: list[LegacyProjectionReleaseReceipt] = []
        self.graph_cutovers: list[GraphCutoverReceipt] = []
        self.lifecycle_receipts: dict[UUID, LifecycleTransitionReceipt] = {}
        self.conflict_receipts: dict[UUID, ConflictLinkReceipt] = {}
        self.source_selectors: dict[str, SourceSelectorRecord] = {}
        self.source_invalidations: dict[tuple[str, str], SourceInvalidationEvent] = {}
        self.revalidation_requirements: dict[UUID, RevalidationRequirement] = {}
        self.initialized = False
        self._write_lock = threading.RLock()

    def initialize(self) -> None:
        self.initialized = True

    def close(self) -> None:
        self.initialized = False

    def health(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "healthy": self.initialized,
            "records": len(self.records),
        }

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
        require_service_write_capability(capability)
        # The lock makes the snapshot re-check and the mutation one critical
        # section, so two governed writers cannot both pass the check.
        with self._write_lock:
            if expected_phase_lock is not None:
                self._require_phase_lock_snapshot(expected_phase_lock)
            if record is not None:
                key = (record.tenant_id, record.namespace, record.idempotency_key)
                existing_id = self.idempotency.get(key)
                if existing_id is not None and existing_id != record.record_id:
                    raise IdempotencyConflict(
                        "operation identity already committed by a concurrent write: "
                        f"{record.idempotency_key}"
                    )
            # Insert the record, then verify every transition before applying
            # any, so a failed status event cannot leave a half-applied commit
            # behind: the insert is rolled back and nothing else was touched.
            if record is not None:
                self.records[record.record_id] = record
                self.idempotency[(record.tenant_id, record.namespace, record.idempotency_key)] = (
                    record.record_id
                )
            try:
                for status_event in status_events:
                    self._check_transition(status_event)
            except StoreError:
                if record is not None:
                    del self.records[record.record_id]
                    del self.idempotency[
                        (record.tenant_id, record.namespace, record.idempotency_key)
                    ]
                raise
            self.receipts[receipt.receipt_id] = receipt
            if record is not None:
                # Structured selectors commit with the record they index (ADR-095).
                for selector in source_selectors_for_record(record):
                    self.source_selectors.setdefault(selector.selector_id, selector)
            for status_event in status_events:
                self._apply_transition(status_event)
            for outbox_event in outbox_events:
                self.outbox[outbox_event.event_id] = outbox_event

    def find_source_selector_matches(
        self,
        tenant_id: str,
        *,
        repository: str | None,
        selector_type: str,
        selector_value: str,
    ) -> tuple[UUID, ...]:
        matches: dict[UUID, None] = {}
        for selector in sorted(self.source_selectors.values(), key=lambda item: item.selector_id):
            if not selector.active:
                continue
            if repository is not None and selector.repository != repository:
                continue
            if selector.selector_type != selector_type or selector.selector_value != selector_value:
                continue
            record = self.records.get(selector.record_id)
            if record is None or record.tenant_id != tenant_id:
                continue
            if record.state is not MemoryState.ACTIVE:
                continue
            matches[record.record_id] = None
        return tuple(sorted(matches, key=str))

    def list_source_selectors(self, record_id: UUID) -> list[SourceSelectorRecord]:
        return sorted(
            (item for item in self.source_selectors.values() if item.record_id == record_id),
            key=lambda item: item.selector_id,
        )

    def get_source_invalidation(
        self, tenant_id: str, event_id: str
    ) -> SourceInvalidationEvent | None:
        return self.source_invalidations.get((tenant_id, event_id))

    def list_revalidation_requirements(self, record_id: UUID) -> list[RevalidationRequirement]:
        return sorted(
            (
                item
                for item in self.revalidation_requirements.values()
                if item.record_id == record_id
            ),
            key=lambda item: (item.created_at, str(item.requirement_id)),
        )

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
        require_service_write_capability(capability)
        transitioned = {
            item.record_id for receipt in lifecycle_receipts for item in receipt.transitions
        }
        if {item.record_id for item in status_events} != transitioned:
            raise StoreError("invalidation receipts and status events target different records")
        with self._write_lock:
            key = (event.tenant_id, event.event_id)
            if key in self.source_invalidations:
                raise IdempotencyConflict(
                    f"source invalidation already committed: {event.event_id}"
                )
            for status_event in status_events:
                self._check_transition(status_event)
            self.source_invalidations[key] = event
            for receipt in lifecycle_receipts:
                self.lifecycle_receipts[receipt.receipt_id] = receipt
            for status_event in status_events:
                self._apply_transition(status_event)
            for outbox_event in outbox_events:
                self.outbox[outbox_event.event_id] = outbox_event
            for requirement in revalidation_requirements:
                self.revalidation_requirements[requirement.requirement_id] = requirement
            for selector_id, selector in list(self.source_selectors.items()):
                if selector.record_id in transitioned and selector.active:
                    self.source_selectors[selector_id] = selector.model_copy(
                        update={"active": False, "deactivated_at": event.created_at}
                    )

    def _require_phase_lock_snapshot(self, expected: PhaseLockPrecondition) -> None:
        current = snapshot_digest(
            [
                item
                for item in self.records.values()
                if item.tenant_id == expected.tenant_id
                and item.namespace == expected.namespace
                and item.state is MemoryState.ACTIVE
            ]
        )
        if current != expected.expected_snapshot_digest:
            raise PhaseLockSnapshotConflict(
                "namespace changed after phase-lock verification: "
                f"expected={expected.expected_snapshot_digest} current={current}"
            )

    def get_record(self, record_id: UUID) -> MemoryRecord | None:
        return self.records.get(record_id)

    def get_record_for_tenant(self, tenant_id: str, record_id: UUID) -> MemoryRecord | None:
        record = self.records.get(record_id)
        return record if record is not None and record.tenant_id == tenant_id else None

    def _state_as_of(self, record: MemoryRecord, at: datetime) -> MemoryState:
        events = [item for item in self.status_events if item.record_id == record.record_id]
        return state_as_of(events, record.state, at)

    def get_record_states_as_of(
        self,
        tenant_id: str,
        record_ids: tuple[UUID, ...],
        at: datetime,
    ) -> dict[UUID, MemoryState]:
        require_reference_lookup(record_ids, REFERENCE_LOOKUP_LIMIT)
        states: dict[UUID, MemoryState] = {}
        for record_id in record_ids:
            record = self.records.get(record_id)
            if record is None or record.tenant_id != tenant_id:
                continue
            if record.temporal.recorded_at > at:
                continue
            states[record_id] = self._state_as_of(record, at)
        return states

    def list_referencing_records(
        self,
        tenant_id: str,
        namespace: str,
        record_ids: tuple[UUID, ...],
        *,
        limit: int = REFERENCE_LOOKUP_LIMIT,
    ) -> list[MemoryRecord]:
        require_reference_lookup(record_ids, limit)
        wanted = set(record_ids)
        if not wanted:
            return []
        matches = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace == namespace
            and wanted.intersection(record.references)
        ]
        matches.sort(
            key=lambda item: (item.temporal.recorded_at, str(item.record_id)), reverse=True
        )
        return matches[:limit]

    def find_by_idempotency(
        self, tenant_id: str, namespace: str, idempotency_key: str
    ) -> MemoryRecord | None:
        record_id = self.idempotency.get((tenant_id, namespace, idempotency_key))
        return self.records.get(record_id) if record_id else None

    def find_by_digest(
        self, tenant_id: str, namespace: str, normalized_digest: str
    ) -> MemoryRecord | None:
        matches = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace == namespace
            and record.normalized_digest == normalized_digest
            and record.state is MemoryState.ACTIVE
        ]
        return min(matches, key=lambda r: (r.created_at, str(r.record_id)), default=None)

    def search_records(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> list[MemoryRecord]:
        return list(self.search_record_window(tenant_id, request, namespaces).records)

    def search_record_window(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> SearchCandidateWindow:
        window = search_candidate_window(request.limit)
        wanted_tags = set(request.tags)
        allowed_states = {MemoryState.ACTIVE}
        if request.admits_superseded:
            allowed_states.add(MemoryState.SUPERSEDED)
        if request.admits_archived:
            allowed_states.add(MemoryState.ARCHIVED)
        as_of_states = set(request.as_of_states)
        needles = lexical_prefilter_needles(request)
        results: list[MemoryRecord] = []
        recorded_before = request.recorded_before or request.valid_at
        for record in self.records.values():
            if record.tenant_id != tenant_id or record.namespace not in namespaces:
                continue
            if (
                record.state not in allowed_states
                or record.confidence.score < request.min_confidence
            ):
                continue
            if request.memory_classes and record.memory_class not in request.memory_classes:
                continue
            if not record.temporal.is_valid_at(request.valid_at):
                continue
            if record.temporal.recorded_at > recorded_before:
                continue
            if (
                request.recorded_after is not None
                and record.temporal.recorded_at <= request.recorded_after
            ):
                continue
            if request.author is not None and record.provenance.source_agent_id != request.author:
                continue
            if (
                request.idempotency_key is not None
                and record.idempotency_key != request.idempotency_key
            ):
                continue
            # The tag selector belongs to the predicate, before the window is
            # cut, exactly as in the SQL stores (ADR-039 amendment 2026-11-22).
            if not wanted_tags <= set(record.tags):
                continue
            # The lexical pre-filter, as in the SQL stores (ADR-039 amendment
            # 2026-12-11): a superset of "lexical relevance above zero".
            if not lexical_prefilter_admits(
                needles, record.content, lexical_assertion_text(record)
            ):
                continue
            if request.as_of is not None and (
                record.temporal.recorded_at > request.as_of
                or self._state_as_of(record, request.as_of) not in as_of_states
            ):
                continue
            results.append(record)
        ordered = sorted(results, key=lambda item: item.temporal.recorded_at, reverse=True)
        return SearchCandidateWindow(
            records=tuple(ordered[:window]),
            window=window,
            truncated=len(ordered) > window,
        )

    def list_records(
        self,
        tenant_id: str,
        namespace: str,
        *,
        states: tuple[MemoryState, ...] = (),
        limit: int | None = 1_000,
    ) -> list[MemoryRecord]:
        state_set = set(states)
        records = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace == namespace
            and (not state_set or record.state in state_set)
        ]
        ordered = sorted(records, key=lambda item: item.temporal.recorded_at, reverse=True)
        # This store holds decoded records, so no row is ever refused (MEM-I8b).
        return RecordList(ordered if limit is None else ordered[:limit])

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
        namespace_set = set(namespaces)
        state_set = set(states)
        matches = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace in namespace_set
            and record.state in state_set
            and selectors.admits(record)
            and (after is None or after.precedes(record))
        ]
        ordered = sorted(matches, key=list_order_key)
        page_records = ordered[:limit]
        return RecordPage(
            records=tuple(page_records),
            has_more=len(ordered) > limit,
            scanned_position=ListPosition.of(page_records[-1]) if page_records else None,
        )

    def _check_transition(self, event: MemoryStatusEvent) -> MemoryRecord:
        record = self.records.get(event.record_id)
        if record is None:
            raise StoreError(f"status transition target not found: {event.record_id}")
        if event.previous_state is not None and record.state is not event.previous_state:
            raise StoreError(
                f"status transition expected {event.previous_state.value} "
                f"but found {record.state.value}: {event.record_id}"
            )
        return record

    def _apply_transition(self, event: MemoryStatusEvent) -> None:
        record = self._check_transition(event)
        temporal = record.temporal
        if event.new_state is MemoryState.SUPERSEDED:
            temporal = temporal.model_copy(update={"superseded_at": event.occurred_at})
        self.records[event.record_id] = record.model_copy(
            update={"state": event.new_state, "temporal": temporal}
        )
        self.status_events.append(event)

    def transition_state(
        self, capability: ServiceWriteCapability, event: MemoryStatusEvent
    ) -> None:
        require_service_write_capability(capability)
        with self._write_lock:
            self._apply_transition(event)

    def commit_lifecycle(
        self,
        capability: ServiceWriteCapability,
        receipt: LifecycleTransitionReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        event_ids = {event.record_id for event in status_events}
        if event_ids != {item.record_id for item in receipt.transitions}:
            raise StoreError("lifecycle receipt and status events target different records")
        with self._write_lock:
            for event in status_events:
                self._check_transition(event)
            self.lifecycle_receipts[receipt.receipt_id] = receipt
            for event in status_events:
                self._apply_transition(event)
            for outbox_event in outbox_events:
                self.outbox[outbox_event.event_id] = outbox_event

    def commit_conflict_links(
        self,
        capability: ServiceWriteCapability,
        receipt: ConflictLinkReceipt,
    ) -> None:
        require_service_write_capability(capability)
        with self._write_lock:
            for link in receipt.links:
                for record_id in (link.left_record_id, link.right_record_id):
                    if record_id not in self.records:
                        raise StoreError(f"conflict link target not found: {record_id}")
            for link in receipt.links:
                self._add_conflict_link(link.left_record_id, link.right_record_id)
                self._add_conflict_link(link.right_record_id, link.left_record_id)
            self.conflict_receipts[receipt.receipt_id] = receipt

    def _add_conflict_link(self, record_id: UUID, other_id: UUID) -> None:
        record = self.records[record_id]
        if other_id in record.conflicts_with:
            return
        self.records[record_id] = record.model_copy(
            update={"conflicts_with": (*record.conflicts_with, other_id)}
        )

    def save_phase_lock(
        self, capability: ServiceWriteCapability, receipt: PhaseLockReceipt
    ) -> None:
        require_service_write_capability(capability)
        self.phase_locks[(receipt.tenant_id, receipt.namespace, receipt.task_signature)] = receipt

    def get_phase_lock(
        self, tenant_id: str, namespace: str, task_signature: str
    ) -> PhaseLockReceipt | None:
        return self.phase_locks.get((tenant_id, namespace, task_signature))

    @staticmethod
    def _is_claimable(event: OutboxEvent, now: datetime) -> bool:
        if event.status in {OutboxStatus.PENDING, OutboxStatus.RETRY}:
            return event.next_attempt_at <= now
        if event.status is OutboxStatus.PROCESSING:
            # An expired lease means the previous owner is gone.
            return event.lease_expires_at is None or event.lease_expires_at <= now
        return False

    def claim_outbox(
        self,
        *,
        limit: int,
        now: datetime,
        lease_seconds: int = 300,
        lease_owner: str = "outbox-worker",
    ) -> list[OutboxEvent]:
        # One claim at a time, and never an aggregate another claimer holds:
        # a record's project and retire/erase events must not be delivered
        # concurrently by two workers (P-02). An aggregate is busy while one
        # of its events is PROCESSING under an unexpired lease; a batch may
        # still carry several events of one aggregate, which its single
        # worker delivers in created_at order.
        with self._write_lock:
            busy = {
                event.aggregate_id
                for event in self.outbox.values()
                if event.status is OutboxStatus.PROCESSING
                and event.lease_expires_at is not None
                and event.lease_expires_at > now
            }
            candidates = [
                event
                for event in self.outbox.values()
                if self._is_claimable(event, now) and event.aggregate_id not in busy
            ]
            claimed: list[OutboxEvent] = []
            for event in sorted(candidates, key=lambda item: item.created_at)[:limit]:
                updated = event.model_copy(
                    update={
                        "status": OutboxStatus.PROCESSING,
                        "lease_id": uuid4(),
                        "lease_owner": lease_owner,
                        "lease_expires_at": now + timedelta(seconds=lease_seconds),
                    }
                )
                self.outbox[event.event_id] = updated
                claimed.append(updated)
            return claimed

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
        event = self.outbox.get(event_id)
        if event is None:
            raise StoreError(f"outbox event not found: {event_id}")
        if lease_id is not None and event.lease_id != lease_id:
            raise StoreError(
                f"outbox lease is no longer held for {event_id}; another worker owns this event"
            )
        self.outbox[event_id] = event.model_copy(
            update={
                "status": status,
                "attempts": attempts,
                "next_attempt_at": next_attempt_at,
                "last_error": last_error,
                "delivered_at": delivered_at,
                "lease_id": None,
                "lease_owner": None,
                "lease_expires_at": None,
            }
        )

    def outbox_backlog(self) -> int:
        return sum(
            1
            for event in self.outbox.values()
            if event.status not in {OutboxStatus.DELIVERED, OutboxStatus.DEAD}
        )

    def save_projection_link(self, link: ProjectionLink) -> None:
        # Link writers share the store lock so a legacy-copy release (which
        # validates its plan and applies it under that lock) can never be
        # interleaved with an outbox link write (ADR-092).
        with self._write_lock:
            self.projection_links[(link.record_id, link.target_identity)] = link

    def get_projection_link(
        self,
        record_id: UUID,
        target_identity: str,
    ) -> ProjectionLink | None:
        return self.projection_links.get((record_id, target_identity))

    def save_projection_link_if_active(
        self, link: ProjectionLink, *, expected_previous: ProjectionLink | None
    ) -> bool:
        with self._write_lock:
            record = self.records.get(link.record_id)
            if record is None or record.state is not MemoryState.ACTIVE:
                return False
            key = (link.record_id, link.target_identity)
            if self.projection_links.get(key) != expected_previous:
                raise ProjectionLinkConflict("projection link changed since it was read")
            self.projection_links[key] = link
            return True

    def list_projection_links(self, record_id: UUID) -> list[ProjectionLink]:
        return sorted(
            (link for (owner, _), link in self.projection_links.items() if owner == record_id),
            key=lambda link: link.target_identity,
        )

    def list_projection_target_identities(self) -> tuple[str, ...]:
        identities = {identity for (_, identity) in self.projection_links}
        for event in self.outbox.values():
            if event.status in {OutboxStatus.DELIVERED, OutboxStatus.DEAD}:
                continue
            identity = event.payload.get("target_identity")
            if isinstance(identity, str) and identity.strip():
                identities.add(identity.strip())
        return tuple(sorted(identities))

    def delete_projection_link(self, record_id: UUID, target_identity: str) -> None:
        with self._write_lock:
            self.projection_links.pop((record_id, target_identity), None)

    def stats(self) -> dict[str, Any]:
        by_state: dict[str, int] = {}
        by_class: dict[str, int] = {}
        for record in self.records.values():
            by_state[record.state.value] = by_state.get(record.state.value, 0) + 1
            by_class[record.memory_class.value] = by_class.get(record.memory_class.value, 0) + 1
        return {
            "records": len(self.records),
            "receipts": len(self.receipts)
            + len(self.archive_receipts)
            + len(self.lifecycle_receipts)
            + len(self.conflict_receipts),
            "outbox_backlog": self.outbox_backlog(),
            "by_state": by_state,
            "by_class": by_class,
        }

    def save_projection_retirement(self, receipt: ProjectionRetirementReceipt) -> None:
        self.projection_retirements.append(receipt)

    def list_unprojected_records(
        self,
        tenant_id: str,
        namespace: str,
        target_identity: str,
        *,
        limit: int = 1_000,
        exclude_tags: tuple[str, ...] = (),
    ) -> list[MemoryRecord]:
        candidates = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace == namespace
            and record.state is MemoryState.ACTIVE
            and (record.record_id, target_identity) not in self.projection_links
            and not set(exclude_tags).intersection(record.tags)
        ]
        candidates.sort(key=lambda item: item.temporal.recorded_at)
        return candidates[:limit]

    def commit_projection_rebuild(
        self,
        capability: ServiceWriteCapability,
        receipt: ProjectionRebuildReceipt,
        *,
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied rebuild receipt")
        self.projection_rebuilds.append(receipt)
        for event in outbox_events:
            self.outbox[event.event_id] = event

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
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied legacy projection release")
        with self._write_lock:
            # Validate every effect before applying any, so the release is
            # all-or-nothing like the transactional backends.
            for expected in expected_links:
                current = self.projection_links.get((expected.record_id, expected.target_identity))
                if current != expected:
                    raise StoreError("projection link changed since the release was planned")
            for record_id, receipt_id in deletion_completions:
                if record_id not in self.records or receipt_id not in self.deletion_receipts:
                    raise StoreError("deletion record or receipt not found")
            # Snapshot what the release touches; any failure while applying
            # restores it, matching the SQL backends' rollback.
            snapshot = (
                dict(self.records),
                dict(self.deletion_receipts),
                list(self.status_events),
                dict(self.projection_links),
                list(self.legacy_projection_releases),
            )
            try:
                self.legacy_projection_releases.append(receipt)
                for link in link_updates:
                    self.projection_links[(link.record_id, link.target_identity)] = link
                for key in link_removals:
                    self.projection_links.pop(key, None)
                for record_id, receipt_id in deletion_completions:
                    self.complete_deletion(
                        capability,
                        record_id,
                        receipt_id,
                        completed_at=receipt.created_at,
                        actor=f"memory.legacy-release:{receipt.actor}",
                    )
            except BaseException:
                (
                    self.records,
                    self.deletion_receipts,
                    self.status_events,
                    self.projection_links,
                    self.legacy_projection_releases,
                ) = snapshot
                raise

    def commit_graph_cutover(
        self, capability: ServiceWriteCapability, receipt: GraphCutoverReceipt
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied graph cutover")
        with self._write_lock:
            self.graph_cutovers.append(receipt)

    def list_graph_cutovers(self, tenant_id: str, namespace: str) -> list[GraphCutoverReceipt]:
        return [
            r for r in self.graph_cutovers if r.tenant_id == tenant_id and r.namespace == namespace
        ]

    def list_legacy_projection_releases(
        self, namespace: str
    ) -> list[LegacyProjectionReleaseReceipt]:
        return [r for r in self.legacy_projection_releases if r.namespace == namespace]

    def save_maintenance_run(self, receipt: MaintenanceRunReceipt) -> None:
        self.maintenance_runs.append(receipt)

    def get_maintenance_watermark(self, tenant_id: str, namespace: str) -> datetime | None:
        applied = [
            run.watermark
            for run in self.maintenance_runs
            if run.tenant_id == tenant_id and run.namespace == namespace and run.applied
        ]
        return max(applied) if applied else None

    def find_maintenance_action_digests(self, tenant_id: str, namespace: str) -> frozenset[str]:
        return frozenset(
            action.action_digest
            for run in self.maintenance_runs
            if run.tenant_id == tenant_id and run.namespace == namespace
            for action in run.actions
            if action.applied
        )

    def list_expired(
        self,
        tenant_id: str,
        namespace: str,
        *,
        before: datetime,
    ) -> list[MemoryRecord]:
        candidates = [
            record
            for record in self.records.values()
            if record.tenant_id == tenant_id
            and record.namespace == namespace
            and record.state is MemoryState.ACTIVE
            and record.temporal.valid_to is not None
            and record.temporal.valid_to <= before
        ]
        return sorted(
            candidates,
            key=lambda item: item.temporal.valid_to or item.temporal.recorded_at,
        )

    def commit_archive(
        self,
        capability: ServiceWriteCapability,
        receipt: ArchiveReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied archive receipt")
        event_ids = {event.record_id for event in status_events}
        if event_ids != set(receipt.archived_record_ids):
            raise StoreError("archive receipt and status events target different records")

        with self._write_lock:
            for event in status_events:
                self._check_transition(event)
            self.archive_receipts[receipt.receipt_id] = receipt
            for event in status_events:
                self._apply_transition(event)
            for outbox_event in outbox_events:
                self.outbox[outbox_event.event_id] = outbox_event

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
        require_service_write_capability(capability)
        if redacted_record.record_id != receipt.record_id:
            raise StoreError("deletion receipt and record target differ")
        if (
            status_event.record_id != receipt.record_id
            or status_event.new_state is not redacted_record.state
        ):
            raise StoreError("deletion status event does not describe the tombstone transition")
        with self._write_lock:
            if redacted_record.record_id not in self.records:
                raise StoreError(f"deletion target not found: {receipt.record_id}")
            self._check_transition(status_event)
            self.status_events.append(status_event)
            self.records[redacted_record.record_id] = redacted_record
            # Selectors are derived from the metadata the tombstone redacts.
            for selector_id, selector in list(self.source_selectors.items()):
                if selector.record_id == redacted_record.record_id:
                    del self.source_selectors[selector_id]
            self.deletion_receipts[receipt.receipt_id] = receipt
            for event in (*((outbox_event,) if outbox_event is not None else ()), *outbox_events):
                self.outbox[event.event_id] = event

    def complete_deletion(
        self,
        capability: ServiceWriteCapability,
        record_id: UUID,
        receipt_id: UUID,
        *,
        completed_at: datetime,
        actor: str = "memory.outbox-worker",
    ) -> None:
        require_service_write_capability(capability)
        with self._write_lock:
            record = self.records.get(record_id)
            receipt = self.deletion_receipts.get(receipt_id)
            if record is None or receipt is None:
                raise StoreError("deletion record or receipt not found")
            remaining = self.list_projection_links(record_id)
            if remaining:
                raise StoreError(
                    f"deletion of {record_id} cannot complete while {len(remaining)} "
                    "projection link(s) remain unerased"
                )
            if record.state is not MemoryState.DELETED:
                self._apply_transition(
                    MemoryStatusEvent(
                        record_id=record_id,
                        previous_state=record.state,
                        new_state=MemoryState.DELETED,
                        reason="projection erasure confirmed; verified deletion complete",
                        actor=actor,
                        occurred_at=completed_at,
                        receipt_id=receipt_id,
                    )
                )
            self.deletion_receipts[receipt_id] = receipt.model_copy(
                update={"status": DeletionStatus.COMPLETE, "completed_at": completed_at}
            )
