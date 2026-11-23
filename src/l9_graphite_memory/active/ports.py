# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/active/ports.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Storage and awareness ports for the active-memory subsystem.

Implements the port definitions from the build plan Phase 1/2. These
are `Protocol` definitions with no implementation; concrete adapters
(in-memory reference, Redis, null) live in
`l9_graphite_memory.active.inmemory`, `l9_graphite_memory.active.redis_adapters`
and `l9_graphite_memory.active.null_adapters`, and MUST all pass the shared
conformance suite in `tests/conformance/active/`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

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
)


class ActiveStoreHealth(Protocol):
    """Structural health-check result for an `ActiveStore` backend."""

    backend: str
    connectivity: str
    authentication: str


class ActiveAgentPage(Protocol):
    """One page of active-agent discovery results."""

    items: tuple[AgentPresence, ...]
    next_cursor: str | None


class ActiveStore(Protocol):
    """Storage port for agent presence, leases, and active context.

    All methods are async. Implementations MUST enforce deployment
    isolation transparently (callers never supply deployment_id
    directly to these methods; it is bound at construction time).
    """

    async def register_lease(
        self,
        identity: AgentIdentity,
        *,
        lease_ttl_seconds: int,
        heartbeat_interval_seconds: int,
    ) -> LeaseGrant:
        """Register an agent instance under a lease the store mints.

        The store generates the ``lease_id`` and stamps ``issued_at`` and
        ``expires_at`` from its own clock, then stores presence and lease in
        one atomic step. A different live lease for the same
        ``(agent_id, instance_id)`` is never overwritten.

        Raises:
            LeaseHeldError: if a different, unexpired lease holds the instance.
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def register(self, identity: AgentIdentity, lease: AgentLease) -> AgentPresence:
        """Register an agent instance under a caller-proposed lease id.

        Compatibility path for callers that still build their own
        `AgentLease` (ADR-067 amendment, 2026-11-22); new callers use
        `register_lease`. The proposed ``lease_id`` is accepted only when no
        different live lease holds the instance; re-registering under the
        lease id already held is allowed. Lease authorization and the write
        happen in one atomic step.

        Raises:
            LeaseHeldError: if a different, unexpired lease holds the instance.
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def renew(self, lease: AgentLease) -> AgentPresence:
        """Renew an existing lease's heartbeat and expiry.

        Raises:
            LeaseExpiredError: if the lease has already expired.
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def set_status(self, lease: AgentLease, status: AgentStatus) -> AgentPresence:
        """Record this instance's operating status on its presence record.

        Lease-verified and atomic like `renew`; it does not extend the lease.

        Raises:
            LeaseExpiredError: if the lease is missing or has expired
                (`LeaseMismatchError` if another lease holds the instance).
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def unregister(self, lease: AgentLease) -> None:
        """Gracefully remove presence and context for this instance.

        Must be idempotent: unregistering an already-unregistered or
        expired lease must not raise. Removes this instance's presence and
        context when the stored lease carries this lease's ``lease_id``,
        and when no lease is stored: a lapsed lease record is not another
        holder, and the previous incarnation must not stay listed. A
        different stored lease is a no-op.
        """
        ...

    async def put_context(
        self,
        lease: AgentLease,
        expected_version: int | None,
        draft: ActiveContextDraft,
    ) -> ActiveContext:
        """Atomically replace the current context with `draft`.

        Raises:
            ContextVersionConflictError: if `expected_version` is
                supplied and does not match the current stored version.
            LeaseExpiredError: if the lease has expired.
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def get_context(
        self,
        agent_id: str,
        instance_id: str | None = None,
        *,
        authorized_group_ids: frozenset[str] | None = None,
    ) -> ActiveContext | None:
        """Return the current context, or None if absent, expired or not visible.

        A context is current only while its owner's presence is live. With
        ``instance_id=None`` the most recently updated readable context of
        any instance of ``agent_id`` is returned. With
        ``authorized_group_ids`` set, a context whose owner is in groups none
        of which are authorized is not returned (ADR-065 amendment,
        2026-11-22, D1′).
        """
        ...

    async def get_presence(
        self, agent_id: str, instance_id: str | None = None
    ) -> AgentPresence | None:
        """Return the current presence record, or None if absent/expired.

        With ``instance_id=None`` the most recently heartbeating live instance
        of ``agent_id`` is returned.
        """
        ...

    async def list_active(
        self, scope: AgentScope, cursor: str | None, limit: int
    ) -> ActiveAgentPage:
        """Return one page of active agents matching `scope`.

        Implementations MUST discard expired presence records rather
        than relying solely on backend TTL propagation timing. Pages are in
        ``(agent_id, instance_id)`` order; ``cursor`` is an opaque value a
        previous page returned and the next page starts strictly after the
        instance it names. ``next_cursor`` is set only when a further match
        exists. ``scope.authorized_group_ids`` is enforced as on `get_context`.

        Raises:
            InvalidCursorError: if ``cursor`` was not issued by a store.
            InvalidLimitError: if ``limit`` is below 1.
            ScopeAuthorizationError: if ``scope.group_id`` is outside
                ``scope.authorized_group_ids``.
        """
        ...

    async def health(self) -> ActiveStoreHealth:
        """Return a structural health snapshot of this store backend."""
        ...

    async def close(self) -> None:
        """Release any held connections/resources. Must be idempotent."""
        ...


class AwarenessHealth(Protocol):
    """Structural health-check result for an `AwarenessBus` backend."""

    backend: str
    connectivity: str


class AwarenessBus(Protocol):
    """Best-effort, at-most-once notification port.

    Implementations MUST treat delivery as lossy: a publish failure or
    a disconnected subscriber must never be treated as a correctness
    failure of the active-memory subsystem. Current truth always lives
    in `ActiveStore`, never in the awareness bus.
    """

    async def publish(self, event: AgentEvent) -> None:
        """Publish an event. Must not raise on "no subscribers".

        Raises:
            DeploymentMismatchError: if ``event.deployment_id`` is not the
                deployment this bus is bound to.
            ActiveMemoryUnavailableError: if the backend cannot be reached.
        """
        ...

    async def open_subscription(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        """Subscribe eagerly and return the event iterator once delivery is live.

        When this coroutine returns, the subscription is established at the
        backend: every event published afterwards is delivered (subject to the
        bus's lossy contract) even before the caller first iterates. Use it
        when a caller must not lose events published between subscribing and
        iterating; `subscribe` remains the lazy form. Events are filtered as
        `subscribe` filters them.
        """
        ...

    def subscribe(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        """Return an async iterator yielding events matching the scope.

        Scope semantics, identical on every adapter: a ``group_id`` selects
        that group's leg only; ``group_id=None`` selects the deployment-wide
        leg only (events published with ``group_id=None``), never every
        group (ADR-065 amendment, D1′). ``authorized_group_ids`` is enforced.
        A malformed frame is skipped and counted, never yielded. When the bus
        itself closes or becomes unavailable, a running iterator raises
        `SubscriptionClosedError`.

        Implementations MUST support safe reconnection: if the
        underlying transport disconnects, the iterator must either
        raise a typed error the caller can catch to trigger
        resynchronization, or transparently reconnect and yield a
        catch-up marker event — but MUST NOT silently fabricate missed
        events. The Redis adapter does the latter: after a reconnect it
        yields `models.catch_up_marker` (`models.is_catch_up_marker`).
        """
        ...

    async def health(self) -> AwarenessHealth:
        """Return a structural health snapshot of this bus backend."""
        ...

    async def close(self) -> None:
        """Release any held connections/resources. Must be idempotent."""
        ...
