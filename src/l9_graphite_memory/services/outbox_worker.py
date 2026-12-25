# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/services/outbox_worker.py
#   layer: service
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Deliver committed outbox events to optional graph projections."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from l9_graphite_memory.config import MemorySettings, load_settings
from l9_graphite_memory.contracts import (
    MemoryRecord,
    MemoryState,
    OutboxEvent,
    OutboxStatus,
    ProjectionLink,
    ProjectionRetirementReceipt,
)
from l9_graphite_memory.contracts.projection import (
    LEGACY_COPIES_KEY,
    LINK_WITHDRAWN_KEY,
    PENDING_DELETION_RECEIPT_KEY,
    legacy_copies,
    link_withdrawn,
)
from l9_graphite_memory.errors import (
    ConfigurationError,
    ProjectionError,
    ProjectionLinkConflict,
    StoreError,
)
from l9_graphite_memory.observability import configure_logging, get_logger
from l9_graphite_memory.ports import Clock, ProjectionAdapter, RecordStore, SystemClock
from l9_graphite_memory.ports.projection import RenderedProjectionAdapter
from l9_graphite_memory.projections.runtime import ProjectionRuntime, ProjectionTargetBinding
from l9_graphite_memory.projections.selection import is_projected

from .memory_service import MemoryService

log = get_logger("l9.memory.outbox")


def verify_projection_runtime(store: RecordStore, projections: ProjectionRuntime) -> None:
    """Refuse a runtime that cannot address every copy or queued event it owes.

    Target identities carry the manifest version, so a version bump, a target
    removal, or a legacy-to-manifest cutover can leave persisted links and
    pending retire or erase events naming identities the new runtime does not
    bind. Those events would fail on every retry and dead-letter, and a
    verified deletion would stay pending with no runtime able to finish it.
    Activation therefore fails first, naming the identities, so the operator
    retains the earlier manifest revision (``projection_manifest_history``)
    or drains them with the runtime that wrote them (ADR-057, ADR-084).

    The runtime itself never reads canonical state; this check happens at the
    composition boundary, where the worker holds both.
    """

    unresolved = projections.unresolved_identities(store.list_projection_target_identities())
    if unresolved:
        raise ConfigurationError(
            "projection runtime cannot address target identities that still own "
            "projection links or pending outbox events: "
            + ", ".join(unresolved)
            + "; retain the manifest revision that declares them "
            "(projection_manifest_history) or drain them with that runtime first"
        )


class OutboxWorker:
    """Deliver one canonical outbox event to exactly one projection target.

    Each event names the target it addresses. The worker resolves that one
    target, performs one provider operation, persists or deletes that target's
    link, and settles that event, so retries and dead letters are independent
    per target (ADR-084).
    """

    def __init__(
        self,
        store: RecordStore,
        projection: ProjectionAdapter | ProjectionRuntime,
        settings: MemorySettings,
        *,
        clock: Clock | None = None,
        worker_id: str | None = None,
        service: MemoryService | None = None,
    ) -> None:
        self.store = store
        self.projections = ProjectionRuntime.coerce(projection)
        # A worker that cannot resolve an identity canonical state still owes
        # work to must not start: it would retry that event until it died.
        verify_projection_runtime(store, self.projections)
        self.settings = settings
        self.clock = clock or SystemClock()
        # Identifies this worker in outbox leases so an operator can see which
        # worker holds a claim and which one abandoned it.
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}"
        # Canonical mutations reach the store only through the control plane,
        # which holds the write capability; the worker never sees it
        # (ADR-036 amendment 2026-11-24). A composer that already has the
        # service passes it; otherwise one is built over the same store.
        if service is not None and service.store is not store:
            raise ValueError("outbox worker service must wrap the worker's own store")
        self.service = service or MemoryService(store, self.projections, clock=self.clock)

    def _settle(
        self,
        event: OutboxEvent,
        *,
        status: OutboxStatus,
        attempts: int,
        next_attempt_at: datetime,
        last_error: str | None,
        delivered_at: datetime | None = None,
    ) -> bool:
        """Record the outcome of a leased event.

        Returns False when this worker no longer holds the lease, which means
        another worker recovered the event and owns its outcome. Writing the
        outcome anyway would overwrite that worker's result, so the caller
        drops it instead.
        """

        try:
            self.store.update_outbox(
                event.event_id,
                status=status,
                attempts=attempts,
                next_attempt_at=next_attempt_at,
                last_error=last_error,
                delivered_at=delivered_at,
                lease_id=event.lease_id,
            )
        except StoreError as exc:
            log.warning(
                "outbox_lease_lost",
                extra={
                    "event_id": str(event.event_id),
                    "worker_id": self.worker_id,
                    "error": str(exc),
                },
            )
            return False
        return True

    @staticmethod
    def _carried_legacy_copies(
        previous: ProjectionLink | None, scope_scheme: object, now: datetime
    ) -> list[dict[str, object]]:
        """Legacy obligations a new link inherits from the one it replaces.

        Replacing a live link written under another provider scope scheme
        leaves that copy behind in the retained legacy store (ADR-085), so it
        becomes an obligation instead of being forgotten (ADR-092).
        """

        copies: list[dict[str, object]] = list(legacy_copies(previous))
        if (
            previous is not None
            and not link_withdrawn(previous)
            and previous.metadata.get("scope_scheme") != scope_scheme
        ):
            copies.append(
                {
                    "locator": previous.locator,
                    "scope_scheme": previous.metadata.get("scope_scheme"),
                    "superseded_at": now.isoformat(),
                }
            )
        return copies

    #: Re-derivations allowed when the link changes under the worker.
    _LINK_INSTALL_ATTEMPTS = 3

    def _install_link(
        self,
        record: MemoryRecord,
        target: ProjectionTargetBinding,
        adapter: ProjectionAdapter,
        locator: str,
        metadata: dict[str, object],
        render_contract_digest: str | None,
        now: datetime,
    ) -> bool:
        """Install this target's new link, re-deriving carried obligations on conflict.

        The link's legacy obligations are derived from the link it replaces in
        the same target. A legacy release that clears them between that read
        and the write would otherwise have them re-added, so the store rejects
        a write whose predecessor changed and the worker re-derives from the
        current link. The lifecycle check and the write are one atomic store
        step: a deletion, retirement or release that landed after the provider
        write must not be followed by a live link (ADR-092).
        """

        scope_scheme = metadata.get("scope_scheme")
        for _ in range(self._LINK_INSTALL_ATTEMPTS):
            previous = self.store.get_projection_link(record.record_id, target.identity)
            link_metadata = dict(metadata)
            carried = self._carried_legacy_copies(previous, scope_scheme, now)
            if carried:
                link_metadata[LEGACY_COPIES_KEY] = carried
            try:
                return self.store.save_projection_link_if_active(
                    ProjectionLink(
                        record_id=record.record_id,
                        namespace=record.namespace,
                        projection_name=target.projection_name,
                        target_identity=target.identity,
                        projection_version=target.projection_version,
                        provider_type=target.provider_type,
                        locator=locator,
                        manifest_digest=target.manifest_digest,
                        # The digest of the contract that produced the
                        # delivered bytes, not merely the one the target was
                        # bound with.
                        render_contract_digest=render_contract_digest,
                        metadata=link_metadata,
                        created_at=now,
                    ),
                    expected_previous=previous,
                )
            except ProjectionLinkConflict:
                continue
        # Persistent contention: withdraw the fresh copy so no unlinked copy
        # is left behind, and let the outbox retry the projection.
        adapter.retire(
            record.record_id,
            record.namespace,
            locator=locator,
            reason="post-project-link-contention",
        )
        raise ProjectionLinkConflict(
            f"projection link for {record.record_id} in {target.identity} kept changing "
            "during install"
        )

    def _retain_stale_link(
        self, link: ProjectionLink, target: ProjectionTargetBinding, now: datetime
    ) -> ProjectionLink:
        """Treat a link written under another scope scheme as a legacy copy.

        Between a migration rebuild being queued and its projection event
        running, a record's link still points at the retained legacy store.
        Removing that copy through the current provider is impossible, so the
        link becomes a withdrawn legacy obligation instead (ADR-092).
        """

        scheme = getattr(target.adapter, "scope_scheme", None)
        if link_withdrawn(link) or link.metadata.get("scope_scheme") == scheme:
            return link
        copies = [
            *legacy_copies(link),
            {
                "locator": link.locator,
                "scope_scheme": link.metadata.get("scope_scheme"),
                "superseded_at": now.isoformat(),
            },
        ]
        retained = link.model_copy(
            update={
                "metadata": {**link.metadata, LEGACY_COPIES_KEY: copies, LINK_WITHDRAWN_KEY: True},
                "created_at": now,
            }
        )
        self.store.save_projection_link(retained)
        return retained

    def _drop_live_copy(
        self, link: ProjectionLink, now: datetime, *, pending_receipt_id: str | None = None
    ) -> None:
        """Forget the live copy; keep the link only while legacy copies remain."""

        if not legacy_copies(link):
            self.store.delete_projection_link(link.record_id, link.target_identity)
            return
        metadata = {**link.metadata, LINK_WITHDRAWN_KEY: True}
        if pending_receipt_id is not None:
            metadata[PENDING_DELETION_RECEIPT_KEY] = pending_receipt_id
        self.store.save_projection_link(
            link.model_copy(update={"metadata": metadata, "created_at": now})
        )

    def run_once(self) -> dict[str, int]:
        if not self.projections.targets:
            return {
                "claimed": 0,
                "delivered": 0,
                "retried": 0,
                "dead": 0,
                "lease_lost": 0,
            }
        now = self.clock.now()
        events = self.store.claim_outbox(
            limit=self.settings.outbox_batch_size,
            now=now,
            lease_seconds=self.settings.outbox_lease_seconds,
            lease_owner=self.worker_id,
        )
        delivered = retried = dead = lost = 0

        def persist_obligation(
            record: MemoryRecord,
            target: ProjectionTargetBinding,
            locator: str,
            link_metadata: dict[str, object],
            render_digest: str | None,
        ) -> ProjectionLink:
            """Record a delivered copy of a no-longer-ACTIVE record before withdrawing it.

            The provider accepted a copy (possibly only queued,
            ``pending_ingest``) of a record that left ACTIVE during delivery.
            Without a link, a failed withdrawal would leave a copy no retire or
            erase event can find, and verified deletion would complete over it
            (P-01). Legacy obligations of the link it replaces are carried.
            """

            previous = self.store.get_projection_link(record.record_id, target.identity)
            metadata = dict(link_metadata)
            carried = self._carried_legacy_copies(previous, metadata.get("scope_scheme"), now)
            if carried:
                metadata[LEGACY_COPIES_KEY] = carried
            obligation = ProjectionLink(
                record_id=record.record_id,
                namespace=record.namespace,
                projection_name=target.projection_name,
                target_identity=target.identity,
                projection_version=target.projection_version,
                provider_type=target.provider_type,
                locator=locator,
                manifest_digest=target.manifest_digest,
                render_contract_digest=render_digest,
                metadata=metadata,
                created_at=now,
            )
            self.store.save_projection_link(obligation)
            return obligation

        def withdraw_obligation(
            link: ProjectionLink, adapter: ProjectionAdapter, state: MemoryState | None
        ) -> None:
            """Remove a copy the project path delivered after its record left ACTIVE.

            The link is the obligation: it was persisted before this call, so
            a failure here (an episode not ingested yet, a provider error)
            leaves it in place for this event's retry and for any retire or
            erase event, and verified deletion stays pending. It is dropped
            only after the provider confirmed the removal (P-01, ADR-074
            amendment 2026-11-24).
            """

            remove_copy(link.record_id, link.namespace, link.locator, adapter, state)
            self._drop_live_copy(link, now)

        def remove_copy(
            record_id: UUID,
            namespace: str,
            locator: str,
            adapter: ProjectionAdapter,
            state: MemoryState | None,
        ) -> None:
            if state is None or state in {MemoryState.DELETION_PENDING, MemoryState.DELETED}:
                adapter.erase(record_id, namespace, locator=locator)
            else:
                adapter.retire(
                    record_id, namespace, locator=locator, reason="post-project-race-stale"
                )

        def withdraw_after_race(
            event: OutboxEvent,
            record: MemoryRecord,
            target: ProjectionTargetBinding,
            adapter: ProjectionAdapter,
            locator: str,
            link_metadata: dict[str, object],
            render_digest: str | None,
            state: MemoryState | None,
        ) -> None:
            """Withdraw a post-race copy, persisting its obligation only under a live lease.

            The link may be written only while this worker still owns the
            event: the claim excludes the aggregate from every other claimer
            only until the lease expires. Once it has expired, another worker
            may have redelivered this event and completed the deletion, and a
            link written now would outlive every event that could remove it.
            The copy is then removed directly; a failure is raised (and, with
            the lease lost, logged) rather than recorded as an unowned link.
            """

            expires_at = event.lease_expires_at
            if expires_at is not None and self.clock.now() >= expires_at:
                log.error(
                    "projection_post_race_lease_expired",
                    extra={
                        "event_id": str(event.event_id),
                        "record_id": str(record.record_id),
                        "target_identity": target.identity,
                        "locator": locator,
                    },
                )
                remove_copy(record.record_id, record.namespace, locator, adapter, state)
                return
            withdraw_obligation(
                persist_obligation(record, target, locator, link_metadata, render_digest),
                adapter,
                state,
            )

        for event in events:
            attempts = event.attempts + 1
            try:
                target = self.projections.resolve_event_target(event.payload.get("target_identity"))
                if event.event_type == "memory.record.project":
                    # Unscoped on purpose (F13): an outbox event carries no
                    # tenant, and the worker serves no principal. The id is
                    # not caller input; the service committed this event in
                    # the same transaction as the record it names.
                    record = self.store.get_record(event.aggregate_id)
                    if record is None:
                        raise RuntimeError(f"outbox aggregate not found: {event.aggregate_id}")
                    if record.state is not MemoryState.ACTIVE:
                        # The intent was recorded while the record was current;
                        # canonical state has moved on since (superseded,
                        # archived, tombstoned). Projecting now would put stale
                        # or deleted content back into the provider under a
                        # fresh link, after the retirement or erasure that
                        # withdrew it. The provider must reflect current
                        # canonical state, so this event is satisfied by doing
                        # nothing (ADR-074).
                        log.info(
                            "projection_project_skipped_not_active",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(record.record_id),
                                "state": record.state.value,
                            },
                        )
                        # A copy this event delivered before the record left
                        # ACTIVE is still owed its removal: an earlier attempt
                        # persisted the link and failed to withdraw it, and
                        # the retry must finish that, never skip it (P-01).
                        owed = self.store.get_projection_link(record.record_id, target.identity)
                        if (
                            owed is not None
                            and not link_withdrawn(owed)
                            and owed.metadata.get("outbox_event_id") == str(event.event_id)
                        ):
                            withdraw_obligation(
                                owed, self.projections.adapter_for(target.identity), record.state
                            )
                    elif not is_projected(record.tags):
                        # Session bookkeeping stays in the canonical store: the
                        # graph would pay for it and no search needs it there
                        # (projections/selection.py).
                        log.info(
                            "projection_project_skipped_bookkeeping",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(record.record_id),
                                "target_identity": target.identity,
                            },
                        )
                    elif not target.delivers:
                        # The target was disabled after this intent was queued.
                        # A disabled target receives nothing new.
                        log.info(
                            "projection_project_skipped_target_disabled",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(record.record_id),
                                "target_identity": target.identity,
                            },
                        )
                    else:
                        adapter = self.projections.adapter_for(target.identity)
                        # Manifest mode delivers the compiled rendering, the
                        # one the link's digest attests; legacy mode has no
                        # contract and the adapter delivers as it always has.
                        rendered = self.projections.render(record)
                        if rendered is None:
                            result = adapter.project(record)
                        elif isinstance(adapter, RenderedProjectionAdapter):
                            result = adapter.project_rendered(record, rendered)
                        else:
                            raise ProjectionError(
                                f"projection target {target.identity} adapter cannot deliver "
                                "a compiled render contract"
                            )
                        locator = result.get("locator") if isinstance(result, dict) else None
                        if not isinstance(locator, str) or not locator.strip():
                            raise RuntimeError(
                                f"projection target {target.identity} did not return a stable "
                                f"locator for record {record.record_id}"
                            )
                        link_metadata: dict[str, object] = {
                            "transport_result": result,
                            "outbox_event_id": str(event.event_id),
                            # Provider group scheme the copy was written
                            # under (ADR-085); None for a provider without
                            # scoped groups.
                            "scope_scheme": getattr(adapter, "scope_scheme", None),
                        }
                        if rendered is not None:
                            link_metadata["render_content_digest"] = rendered.content_digest
                        render_digest = None if rendered is None else rendered.template_digest

                        # Re-read canonical state after the external provider
                        # call to close the concurrent-deletion race: another
                        # worker may have deleted or superseded the record
                        # while the projection was being written (ADR-074).
                        # Unscoped like the reads above (F13): the worker is a
                        # tenant-less system process re-reading the record it
                        # resolved from its own committed outbox event.
                        fresh = self.store.get_record(record.record_id)
                        if fresh is None or fresh.state is not MemoryState.ACTIVE:
                            log.info(
                                "projection_post_project_stale",
                                extra={
                                    "event_id": str(event.event_id),
                                    "record_id": str(record.record_id),
                                    "fresh_state": (
                                        fresh.state.value if fresh is not None else "deleted"
                                    ),
                                    "target_identity": target.identity,
                                },
                            )
                            withdraw_after_race(
                                event,
                                record,
                                target,
                                adapter,
                                locator,
                                link_metadata,
                                render_digest,
                                fresh.state if fresh is not None else None,
                            )
                        else:
                            installed = self._install_link(
                                record,
                                target,
                                adapter,
                                locator,
                                link_metadata,
                                render_digest,
                                now,
                            )
                            if not installed:
                                log.info(
                                    "projection_link_refused_not_active",
                                    extra={
                                        "event_id": str(event.event_id),
                                        "record_id": str(record.record_id),
                                        "target_identity": target.identity,
                                    },
                                )
                                after = self.store.get_record(record.record_id)
                                withdraw_after_race(
                                    event,
                                    record,
                                    target,
                                    adapter,
                                    locator,
                                    link_metadata,
                                    render_digest,
                                    after.state if after is not None else None,
                                )
                elif event.event_type == "memory.record.retire":
                    # Withdraw a superseded or archived projection. This path
                    # must never touch canonical state: the record keeps its
                    # content and its lifecycle history, and only the derived
                    # projection is withdrawn (ADR-074).
                    link = self.store.get_projection_link(event.aggregate_id, target.identity)
                    # Unscoped for the same reason as the project path: the
                    # event names its aggregate and carries no tenant (F13).
                    current = self.store.get_record(event.aggregate_id)
                    if link is not None and (
                        current is None or current.state is not MemoryState.ACTIVE
                    ):
                        link = self._retain_stale_link(link, target, now)
                    if current is not None and current.state is MemoryState.ACTIVE:
                        # Governance restored the record after this retirement
                        # was queued (or the retirement is a late retry); it is
                        # current again and its projection must stay. The
                        # reactivation carries its own project event.
                        log.info(
                            "projection_retire_skipped_active",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(event.aggregate_id),
                            },
                        )
                    elif link is None or link_withdrawn(link):
                        # Nothing was ever projected (or the live copy is
                        # already withdrawn), so there is nothing to withdraw.
                        # Retirement is satisfied.
                        log.info(
                            "projection_retire_noop",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(event.aggregate_id),
                            },
                        )
                    else:
                        reason = event.payload.get("reason")
                        reason_text = reason if isinstance(reason, str) else "retired"
                        adapter = self.projections.adapter_for(target.identity)
                        result = adapter.retire(
                            event.aggregate_id,
                            event.namespace,
                            locator=link.locator,
                            reason=reason_text,
                        )
                        self._drop_live_copy(link, now)
                        # A provider whose only removal primitive is deletion
                        # cannot distinguish this from a privacy erasure in its
                        # own logs. Record the distinction in canonical state,
                        # where it does not depend on the provider (ADR-076).
                        self.store.save_projection_retirement(
                            ProjectionRetirementReceipt(
                                record_id=event.aggregate_id,
                                namespace=event.namespace,
                                projection_name=target.projection_name,
                                target_identity=target.identity,
                                provider_type=target.provider_type,
                                retirement_mode=adapter.retirement_mode,
                                locator=link.locator,
                                reason=reason_text,
                                rebuildable=True,
                                outbox_event_id=event.event_id,
                                provider_result=result if isinstance(result, dict) else {},
                                retired_at=now,
                            )
                        )
                elif event.event_type == "memory.record.erase":
                    receipt_id = event.payload.get("deletion_receipt_id")
                    if not isinstance(receipt_id, str):
                        raise RuntimeError("deletion outbox event lacks deletion_receipt_id")
                    link = self.store.get_projection_link(event.aggregate_id, target.identity)
                    if link is not None:
                        link = self._retain_stale_link(link, target, now)
                    if link is None:
                        # No copy in this target is known to canonical state:
                        # the record was never projected there, or that copy
                        # was already withdrawn by retirement. This target's
                        # share of the erasure already holds (ADR-057,
                        # ADR-074). A late project event cannot undo this: the
                        # worker never projects a record that is no longer
                        # active.
                        log.info(
                            "projection_erase_noop",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(event.aggregate_id),
                                "target_identity": target.identity,
                            },
                        )
                    else:
                        if not link_withdrawn(link):
                            # Erase even when the target is disabled: a copy
                            # it holds is still part of the record's erasure
                            # set.
                            self.projections.adapter_for(target.identity).erase(
                                event.aggregate_id,
                                event.namespace,
                                locator=link.locator,
                            )
                        if legacy_copies(link):
                            # A copy survives in a retained legacy provider
                            # store this target cannot reach. The link stays,
                            # so verified deletion is not complete until an
                            # operator releases it after destroying that store
                            # (ADR-092).
                            self._drop_live_copy(link, now, pending_receipt_id=receipt_id)
                            log.info(
                                "projection_erase_waiting_on_legacy_copies",
                                extra={
                                    "event_id": str(event.event_id),
                                    "record_id": str(event.aggregate_id),
                                    "target_identity": target.identity,
                                    "legacy_copy_count": len(legacy_copies(link)),
                                },
                            )
                        else:
                            self.store.delete_projection_link(event.aggregate_id, target.identity)
                    # The deletion completes only once no durable copy remains
                    # in any target; until then the other targets' erase events
                    # are still owed (ADR-084).
                    remaining = self.store.list_projection_links(event.aggregate_id)
                    if remaining:
                        log.info(
                            "projection_erase_awaiting_targets",
                            extra={
                                "event_id": str(event.event_id),
                                "record_id": str(event.aggregate_id),
                                "remaining_targets": [item.target_identity for item in remaining],
                            },
                        )
                    else:
                        self.service.complete_verified_deletion(
                            event.aggregate_id,
                            UUID(receipt_id),
                            completed_at=now,
                            actor=f"memory.outbox-worker:{self.worker_id}",
                        )
                else:
                    raise RuntimeError(f"unsupported outbox event type: {event.event_type}")
                settled = self._settle(
                    event,
                    status=OutboxStatus.DELIVERED,
                    attempts=attempts,
                    next_attempt_at=now,
                    last_error=None,
                    delivered_at=now,
                )
                if settled:
                    delivered += 1
                else:
                    lost += 1
            except Exception as exc:  # noqa: BLE001
                # A removal whose copy is not listed yet (Graphiti queues
                # ingestion) is pending, not rejected: it stays in RETRY with
                # its backoff and never dead-letters, since a dead erase would
                # strand a copy that appears later (P-03). Its link remains,
                # so verified deletion stays pending; DEAD is never erased.
                pending = getattr(exc, "pending_ingest", False) is True
                if attempts >= self.settings.outbox_max_attempts and not pending:
                    status = OutboxStatus.DEAD
                    dead += 1
                    next_attempt = now
                else:
                    status = OutboxStatus.RETRY
                    retried += 1
                    delay = self.settings.outbox_base_delay_seconds * (2 ** min(attempts - 1, 10))
                    next_attempt = now + timedelta(seconds=delay)
                if pending and attempts >= self.settings.outbox_max_attempts:
                    # Fail closed, but never silently: a copy that is never
                    # ingested would hold its deletion pending forever, so every
                    # retry past the budget is an operator-visible warning.
                    log.warning(
                        "projection_pending_ingest_overdue",
                        extra={
                            "event_id": str(event.event_id),
                            "record_id": str(event.aggregate_id),
                            "target_identity": event.payload.get("target_identity"),
                            "attempts": attempts,
                        },
                    )
                if not self._settle(
                    event,
                    status=status,
                    attempts=attempts,
                    next_attempt_at=next_attempt,
                    last_error=str(exc),
                ):
                    if status is OutboxStatus.DEAD:
                        dead -= 1
                    else:
                        retried -= 1
                    lost += 1
                    continue
                log.warning(
                    "outbox_delivery_failed",
                    extra={
                        "event_id": str(event.event_id),
                        "target_identity": event.payload.get("target_identity"),
                        "attempts": attempts,
                        "status": status.value,
                        "error": str(exc),
                    },
                )
        return {
            "claimed": len(events),
            "delivered": delivered,
            "retried": retried,
            "dead": dead,
            "lease_lost": lost,
        }


#: Longest pause between attempts while the canonical store is unavailable.
STORE_RETRY_CEILING_SECONDS = 60.0
POSTGRES_DSN_VARIABLE = "L9_MEMORY_POSTGRES_DSN"


def store_refusal(exc: StoreError) -> str:
    """Why the store failed, without the value that failed (U-011).

    The same rule the server's startup refusal follows: a connection failure is
    named by driver class only, because the driver's own text quotes the DSN or
    its host, port and user; any other store failure goes through the shared
    redaction path.
    """

    from l9_graphite_memory.errors import StoreConnectionError
    from l9_graphite_memory.redaction import redact_connection_error

    if isinstance(exc, StoreConnectionError):
        kind = {
            "ProgrammingError": "the DSN is malformed",
            "OperationalError": "the database is unreachable or refused the connection",
        }.get(exc.driver_error, "the connection could not be opened")
        return (
            f"postgres connection failed ({exc.driver_error}): {kind}; "
            f"check {POSTGRES_DSN_VARIABLE}"
        )
    detail = redact_connection_error(str(exc), os.environ.get(POSTGRES_DSN_VARIABLE))
    return f"canonical store failed: {detail}"


def run_forever(
    worker: OutboxWorker,
    interval: float,
    *,
    sleep: Callable[[float], None] = time.sleep,
    ceiling: float = STORE_RETRY_CEILING_SECONDS,
    max_cycles: int | None = None,
) -> None:
    """Deliver continuously; a store outage pauses delivery instead of ending it.

    The carrier supervises this process beside the server and stops the
    container when either exits, so an unhandled store error here would turn a
    PostgreSQL restart into a container restart (release-container carrier
    smoke, v3.4.3). A store failure is logged (redacted) and retried with a
    doubling pause up to ``ceiling``; anything else still ends the process.
    """

    pause = max(interval, 0.1)
    failures = 0
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        cycles += 1
        try:
            worker.run_once()
        except StoreError as exc:
            failures += 1
            log.warning(
                "outbox_store_unavailable",
                extra={"reason": store_refusal(exc), "consecutive_failures": failures},
            )
            sleep(min(pause * (2 ** min(failures, 16)), ceiling))
            continue
        if failures:
            log.info("outbox_store_recovered", extra={"after_failures": failures})
            failures = 0
        sleep(pause)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deliver L9 memory outbox events")
    parser.add_argument("--once", action="store_true", help="Process one batch and exit")
    parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds")
    parser.add_argument("--config", default=None, help="Optional YAML configuration path")
    args = parser.parse_args()

    from l9_graphite_memory.adapters import build_store
    from l9_graphite_memory.adapters.factory import build_projection_runtime
    from l9_graphite_memory.secrets import load_secrets_sync

    load_secrets_sync()
    settings = load_settings(args.config)
    configure_logging(settings.log_level, json_output=settings.json_logs)
    try:
        store = build_store(settings)
    except StoreError as exc:
        # The server refuses the same way; neither prints a traceback or the DSN.
        sys.stderr.write(f"l9-memory-worker: cannot start: {store_refusal(exc)}\n")
        return 70
    worker = OutboxWorker(store, build_projection_runtime(settings), settings)
    if args.once:
        sys.stdout.write(str(worker.run_once()) + "\n")
        return 0
    try:
        run_forever(worker, args.interval)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
