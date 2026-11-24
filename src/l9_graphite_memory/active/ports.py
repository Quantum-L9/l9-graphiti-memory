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
`l9_graphite_memory.active.adapters` and MUST all pass the shared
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

    async def unregister(self, lease: AgentLease) -> None:
        """Gracefully remove presence and context for this instance.

        Must be idempotent: unregistering an already-unregistered or
        expired lease must not raise. Removes state only when the stored
        lease carries this lease's ``lease_id``; with no stored lease, or a
        different one, it is a no-op.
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
        self, agent_id: str, instance_id: str | None = None
    ) -> ActiveContext | None:
        """Return the current context, or None if absent/expired."""
        ...

    async def get_presence(
        self, agent_id: str, instance_id: str | None = None
    ) -> AgentPresence | None:
        """Return the current presence record, or None if absent/expired."""
        ...

    async def list_active(
        self, scope: AgentScope, cursor: str | None, limit: int
    ) -> ActiveAgentPage:
        """Return one page of active agents matching `scope`.

        Implementations MUST discard expired presence records rather
        than relying solely on backend TTL propagation timing.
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
        """Publish an event. Must not raise on "no subscribers"."""
        ...

    def subscribe(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        """Return an async iterator yielding events matching the scope.

        Implementations MUST support safe reconnection: if the
        underlying transport disconnects, the iterator must either
        raise a typed error the caller can catch to trigger
        resynchronization, or transparently reconnect and yield a
        catch-up marker event — but MUST NOT silently fabricate missed
        events.
        """
        ...

    async def health(self) -> AwarenessHealth:
        """Return a structural health snapshot of this bus backend."""
        ...

    async def close(self) -> None:
        """Release any held connections/resources. Must be idempotent."""
        ...
