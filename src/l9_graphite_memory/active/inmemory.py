# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/active/inmemory.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""In-memory reference adapters for `ActiveStore` and `AwarenessBus`.

These adapters are the deterministic reference implementation used by
the shared conformance suite (`tests/conformance/active/`) and by
consumer unit tests that need active-memory behavior without a real
Redis instance. Behavior here MUST match the Redis adapter's documented
semantics exactly (TTL expiry, optimistic version conflicts, deployment
isolation) so that the conformance suite is meaningful.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from l9_graphite_memory.active.deployment import ActiveDeployment
from l9_graphite_memory.active.errors import (
    ActiveMemoryUnavailableError,
    ContextVersionConflictError,
    DeploymentMismatchError,
    InvalidLimitError,
    LeaseExpiredError,
    LeaseHeldError,
    LeaseMismatchError,
    SubscriptionClosedError,
)
from l9_graphite_memory.active.models import (
    ActiveContext,
    ActiveContextDraft,
    AgentEvent,
    AgentIdentity,
    AgentLease,
    AgentPresence,
    AgentScope,
    AgentStatus,
    AgentSubscription,
    LeaseGrant,
    check_context_size,
    decode_cursor,
    encode_cursor,
)

Clock = Callable[[], datetime]


@dataclass(slots=True)
class _InMemoryStoreHealth:
    backend: str = "in_memory"
    connectivity: str = "healthy"
    authentication: str = "not_applicable"


@dataclass(slots=True)
class _InMemoryAgentPage:
    items: tuple[AgentPresence, ...]
    next_cursor: str | None


@dataclass(slots=True)
class _InMemoryAwarenessHealth:
    backend: str = "in_memory"
    connectivity: str = "healthy"


class InMemoryActiveStore:
    """Deterministic in-memory `ActiveStore` implementation.

    Args:
        deployment: The immutable deployment identity this store
            instance is bound to. All operations are implicitly scoped
            to this deployment; there is no cross-deployment access.
        clock: Callable returning the current UTC `datetime`. Injectable
            for deterministic testing (e.g. a fake clock).
        context_ttl_seconds: TTL applied to every committed context, and
            re-applied on every renewal while the registration lives.
        presence_ttl_seconds: TTL applied to every presence record.
        simulate_unavailable: If True, all operations raise
            `ActiveMemoryUnavailableError`. Used by degradation tests.
    """

    def __init__(
        self,
        deployment: ActiveDeployment,
        *,
        clock: Clock,
        context_ttl_seconds: int = 60,
        presence_ttl_seconds: int = 30,
        simulate_unavailable: bool = False,
    ) -> None:
        self._deployment = deployment
        self._clock = clock
        self._context_ttl_seconds = context_ttl_seconds
        self._presence_ttl_seconds = presence_ttl_seconds
        self._simulate_unavailable = simulate_unavailable
        self._presences: dict[tuple[str, str], AgentPresence] = {}
        self._contexts: dict[tuple[str, str], ActiveContext] = {}
        self._leases: dict[tuple[str, str], AgentLease] = {}
        # Renewal extends the lease by the interval the lease was issued for.
        self._lease_ttl: dict[tuple[str, str], timedelta] = {}
        # Per registration: survives context expiry, restarts with a new lease.
        self._context_version_counter: dict[tuple[str, str], int] = {}
        self._lock = asyncio.Lock()

    def set_unavailable(self, value: bool) -> None:
        """Toggle simulated backend unavailability for outage tests."""
        self._simulate_unavailable = value

    def _check_available(self) -> None:
        if self._simulate_unavailable:
            raise ActiveMemoryUnavailableError(
                f"in-memory active store for deployment "
                f"{self._deployment.deployment_id!r} is simulated unavailable"
            )

    @staticmethod
    def _matches_scope(presence: AgentPresence, scope: AgentScope) -> bool:
        if presence.deployment_id != scope.deployment_id:
            return False
        if scope.role is not None and presence.identity.role != scope.role:
            return False
        if not scope.permits_groups(presence.identity.memory_group_ids):
            return False
        return scope.group_id is None or scope.group_id in presence.identity.memory_group_ids

    async def register_lease(
        self,
        identity: AgentIdentity,
        *,
        lease_ttl_seconds: int,
        heartbeat_interval_seconds: int,
    ) -> LeaseGrant:
        self._check_available()
        async with self._lock:
            now = self._clock()
            lease = AgentLease(
                lease_id=uuid.uuid4().hex,
                agent_id=identity.agent_id,
                instance_id=identity.instance_id,
                issued_at=now,
                expires_at=now + timedelta(seconds=lease_ttl_seconds),
                heartbeat_interval_seconds=heartbeat_interval_seconds,
            )
            presence = self._register_locked(identity, lease, now)
            return LeaseGrant(presence=presence, lease=lease)

    async def register(self, identity: AgentIdentity, lease: AgentLease) -> AgentPresence:
        self._check_available()
        async with self._lock:
            return self._register_locked(identity, lease, self._clock())

    def _register_locked(
        self, identity: AgentIdentity, lease: AgentLease, now: datetime
    ) -> AgentPresence:
        """Store presence and lease, refusing a live lease issued to someone else.

        Caller holds ``self._lock``, so the check and the write are one step.
        """

        key = (identity.agent_id, identity.instance_id)
        held = self._leases.get(key)
        if held is not None and held.lease_id != lease.lease_id and not held.is_expired(now):
            raise LeaseHeldError(identity.agent_id, identity.instance_id)
        if held is None or held.lease_id != lease.lease_id:
            # A new registration: its context history starts again at 1.
            self._context_version_counter.pop(key, None)
            self._contexts.pop(key, None)
        # presence_version is monotonic per instance: it continues from the
        # stored record, exactly as the Redis adapter does.
        previous = self._presences.get(key)
        presence = AgentPresence(
            identity=identity,
            status=AgentStatus.STARTING,
            deployment_id=self._deployment.deployment_id,
            started_at=now,
            heartbeat_at=now,
            # Never outlives the lease (ADR-067 amendment, 2026-11-24).
            expires_at=min(now + timedelta(seconds=self._presence_ttl_seconds), lease.expires_at),
            presence_version=previous.presence_version + 1 if previous else 1,
        )
        self._presences[key] = presence
        self._leases[key] = lease
        self._lease_ttl[key] = lease.expires_at - lease.issued_at
        return presence

    def _valid_lease(self, lease: AgentLease, now: datetime) -> AgentLease:
        """Return the stored lease this caller holds, or raise.

        The lease is the proof of registration, so the supplied ``lease_id``
        must match the one issued: a caller who merely knows an agent and
        instance id cannot renew, write, or unregister on that agent's behalf.
        """

        key = (lease.agent_id, lease.instance_id)
        stored = self._leases.get(key)
        if stored is None or stored.is_expired(now):
            raise LeaseExpiredError(lease.agent_id, lease.instance_id)
        if stored.lease_id != lease.lease_id:
            raise LeaseMismatchError(lease.agent_id, lease.instance_id)
        return stored

    def _live_presence(self, lease: AgentLease, now: datetime) -> AgentPresence:
        presence = self._presences.get((lease.agent_id, lease.instance_id))
        if presence is None or presence.is_expired(now):
            raise LeaseExpiredError(lease.agent_id, lease.instance_id)
        return presence

    async def renew(self, lease: AgentLease) -> AgentPresence:
        self._check_available()
        async with self._lock:
            key = (lease.agent_id, lease.instance_id)
            now = self._clock()
            stored_lease = self._valid_lease(lease, now)
            existing = self._live_presence(lease, now)
            # A heartbeat extends the lease; a session that keeps renewing on
            # time is never forced to re-register.
            renewed_lease = replace(
                stored_lease,
                expires_at=now + self._lease_ttl.get(key, stored_lease.expires_at - now),
            )
            self._leases[key] = renewed_lease
            # ... and keeps the committed context alive with it.
            context = self._contexts.get(key)
            if context is not None and not context.is_expired(now):
                self._contexts[key] = replace(
                    context, expires_at=now + timedelta(seconds=self._context_ttl_seconds)
                )
            renewed = replace(
                existing,
                heartbeat_at=now,
                # Never outlives the lease it was renewed under.
                expires_at=min(
                    now + timedelta(seconds=self._presence_ttl_seconds),
                    renewed_lease.expires_at,
                ),
                presence_version=existing.presence_version + 1,
            )
            self._presences[key] = renewed
            return renewed

    async def set_status(self, lease: AgentLease, status: AgentStatus) -> AgentPresence:
        self._check_available()
        async with self._lock:
            key = (lease.agent_id, lease.instance_id)
            now = self._clock()
            self._valid_lease(lease, now)
            existing = self._live_presence(lease, now)
            updated = replace(
                existing, status=status, presence_version=existing.presence_version + 1
            )
            self._presences[key] = updated
            return updated

    async def unregister(self, lease: AgentLease) -> None:
        self._check_available()
        async with self._lock:
            key = (lease.agent_id, lease.instance_id)
            stored = self._leases.get(key)
            if stored is None or stored.lease_id != lease.lease_id:
                # Idempotent for the holder, inert for anyone else: with no
                # stored lease there is no proof this caller owns the state.
                return
            self._presences.pop(key, None)
            self._contexts.pop(key, None)
            self._leases.pop(key, None)
            self._lease_ttl.pop(key, None)
            self._context_version_counter.pop(key, None)

    async def put_context(
        self,
        lease: AgentLease,
        expected_version: int | None,
        draft: ActiveContextDraft,
    ) -> ActiveContext:
        self._check_available()
        check_context_size(draft)
        async with self._lock:
            key = (lease.agent_id, lease.instance_id)
            now = self._clock()
            self._valid_lease(lease, now)
            presence = self._live_presence(lease, now)

            current_version = self._context_version_counter.get(key, 0)
            if expected_version is not None and expected_version != current_version:
                raise ContextVersionConflictError(expected_version, current_version)

            new_version = current_version + 1
            self._context_version_counter[key] = new_version

            group_id = (
                presence.identity.memory_group_ids[0]
                if presence.identity.memory_group_ids
                else "default"
            )
            context = ActiveContext(
                agent_id=lease.agent_id,
                instance_id=lease.instance_id,
                role=presence.identity.role,
                deployment_id=self._deployment.deployment_id,
                group_id=group_id,
                draft=draft,
                version=new_version,
                updated_at=now,
                expires_at=now + timedelta(seconds=self._context_ttl_seconds),
            )
            self._contexts[key] = context
            return context

    def _readable_context(
        self, key: tuple[str, str], now: datetime, authorized_group_ids: frozenset[str] | None
    ) -> ActiveContext | None:
        context = self._contexts.get(key)
        presence = self._presences.get(key)
        if context is None or context.is_expired(now):
            return None
        # A context outlives nothing: once its owner's presence is gone it is
        # not current state, whatever its own expiry says.
        if presence is None or presence.is_expired(now):
            return None
        scope = AgentScope(
            self._deployment.deployment_id, authorized_group_ids=authorized_group_ids
        )
        if not scope.permits_groups(presence.identity.memory_group_ids):
            return None
        return context

    async def get_context(
        self,
        agent_id: str,
        instance_id: str | None = None,
        *,
        authorized_group_ids: frozenset[str] | None = None,
    ) -> ActiveContext | None:
        self._check_available()
        async with self._lock:
            now = self._clock()
            if instance_id is not None:
                return self._readable_context((agent_id, instance_id), now, authorized_group_ids)
            candidates = [
                ctx
                for (aid, iid) in sorted(self._contexts)
                if aid == agent_id
                and (ctx := self._readable_context((aid, iid), now, authorized_group_ids))
            ]
            if not candidates:
                return None
            return max(candidates, key=lambda c: c.updated_at)

    async def get_presence(
        self, agent_id: str, instance_id: str | None = None
    ) -> AgentPresence | None:
        self._check_available()
        async with self._lock:
            now = self._clock()
            if instance_id is not None:
                presence = self._presences.get((agent_id, instance_id))
                if presence is None or presence.is_expired(now):
                    return None
                return presence
            candidates = [
                self._presences[(aid, iid)]
                for (aid, iid) in sorted(self._presences)
                if aid == agent_id and not self._presences[(aid, iid)].is_expired(now)
            ]
            if not candidates:
                return None
            return max(candidates, key=lambda p: p.heartbeat_at)

    async def list_active(
        self, scope: AgentScope, cursor: str | None, limit: int
    ) -> _InMemoryAgentPage:
        self._check_available()
        if limit < 1:
            raise InvalidLimitError("limit must be at least 1")
        scope.check_authorized()
        after = decode_cursor(cursor) if cursor is not None else None
        async with self._lock:
            now = self._clock()
            matches = [
                self._presences[key]
                for key in sorted(self._presences)
                if (after is None or key > after)
                and not self._presences[key].is_expired(now)
                and self._matches_scope(self._presences[key], scope)
            ]
            page_items = tuple(matches[:limit])
            next_cursor = None
            if len(matches) > limit:
                last = page_items[-1]
                next_cursor = encode_cursor(last.identity.agent_id, last.identity.instance_id)
            return _InMemoryAgentPage(items=page_items, next_cursor=next_cursor)

    async def health(
        self,
    ) -> _InMemoryStoreHealth:  # NOSONAR(S7503) - ActiveStore port requires async
        if self._simulate_unavailable:
            return _InMemoryStoreHealth(connectivity="unavailable")
        return _InMemoryStoreHealth()

    async def close(self) -> None:  # NOSONAR(S7503) - ActiveStore port requires async
        return None


class _Closed:
    """Queue sentinel: the bus closed or went down under a running iterator."""

    def __init__(self, reason: str) -> None:
        self.reason = reason


class InMemoryAwarenessBus:
    """Deterministic in-memory `AwarenessBus` implementation.

    Uses one `asyncio.Queue` per active subscription. Publishing to a
    scope with no active subscriptions is a no-op success, matching
    the at-most-once, fire-and-forget semantics of the Redis adapter.
    """

    def __init__(
        self,
        deployment: ActiveDeployment,
        *,
        simulate_unavailable: bool = False,
        max_queue_size: int = 1000,
    ) -> None:
        self._deployment = deployment
        self._simulate_unavailable = simulate_unavailable
        self._max_queue_size = max_queue_size
        self._subscribers: list[tuple[AgentScope, asyncio.Queue[AgentEvent | _Closed]]] = []
        self._lock = asyncio.Lock()

    def set_unavailable(self, value: bool) -> None:
        """Toggle simulated backend unavailability for outage tests.

        Going unavailable ends every running subscription with
        `SubscriptionClosedError`, as a dropped Redis connection does.
        """
        self._simulate_unavailable = value
        if value:
            self._wake_all("in-memory awareness bus became unavailable")

    def _wake_all(self, reason: str) -> None:
        for _scope, queue in self._subscribers:
            # Never blocks: a full queue drops its oldest event to make room,
            # because the closing signal must reach the iterator.
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(_Closed(reason))
        self._subscribers.clear()

    def _matches(self, scope: AgentScope, event: AgentEvent) -> bool:
        if event.deployment_id != scope.deployment_id:
            return False
        if scope.role is not None and event.role != scope.role:
            return False
        if not scope.permits_event_group(event.group_id):
            return False
        # group_id=None is the deployment-wide leg only, never a wildcard over
        # every group: identical to the Redis adapter's channel partitioning.
        return event.group_id == scope.group_id

    def _check_available(self) -> None:
        if self._simulate_unavailable:
            raise ActiveMemoryUnavailableError(
                f"in-memory awareness bus for deployment "
                f"{self._deployment.deployment_id!r} is simulated unavailable"
            )

    async def publish(self, event: AgentEvent) -> None:
        self._check_available()
        if event.deployment_id != self._deployment.deployment_id:
            raise DeploymentMismatchError(
                f"event deployment_id={event.deployment_id!r} is not this bus's deployment"
            )
        async with self._lock:
            for scope, queue in self._subscribers:
                if self._matches(scope, event):
                    if queue.full():
                        # At-most-once semantics: drop rather than block or
                        # raise. This mirrors Redis Pub/Sub's lossy behavior
                        # under slow-consumer backpressure.
                        continue
                    queue.put_nowait(event)

    async def open_subscription(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        self._check_available()
        subscription.scope.check_authorized()
        queue: asyncio.Queue[AgentEvent | _Closed] = asyncio.Queue(maxsize=self._max_queue_size)
        entry = (subscription.scope, queue)
        async with self._lock:
            self._subscribers.append(entry)
        return self._stream(entry)

    async def _stream(
        self, entry: tuple[AgentScope, asyncio.Queue[AgentEvent | _Closed]]
    ) -> AsyncIterator[AgentEvent]:
        _scope, queue = entry
        try:
            while True:
                item = await queue.get()
                if isinstance(item, _Closed):
                    raise SubscriptionClosedError(item.reason)
                yield item
        finally:
            async with self._lock:
                if entry in self._subscribers:
                    self._subscribers.remove(entry)

    async def subscribe(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        stream = await self.open_subscription(subscription)
        async for event in stream:
            yield event

    async def health(
        self,
    ) -> _InMemoryAwarenessHealth:  # NOSONAR(S7503) - AwarenessBus port requires async
        if self._simulate_unavailable:
            return _InMemoryAwarenessHealth(connectivity="unavailable")
        return _InMemoryAwarenessHealth()

    async def close(self) -> None:
        async with self._lock:
            self._wake_all("in-memory awareness bus closed")
