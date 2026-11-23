# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/active/client.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Stable external SDK surface for the active-memory subsystem.

`ActiveAgentClient` and `ActiveAgentSession` are the ONLY supported
integration points for external consumer applications (per ADR-067).
Consumers MUST NOT import `l9_graphite_memory.active.inmemory` or any
future Redis adapter module directly; those are internal implementation
details subject to change without a major version bump.

This module depends only on the ports defined in
`l9_graphite_memory.active.ports`, so it works identically against the
in-memory reference adapter, the null adapter, or a Redis adapter,
without any consumer-specific branching.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from l9_graphite_memory.active.errors import (
    ActiveMemoryUnavailableError,
    LeaseExpiredError,
    SubscriptionClosedError,
)
from l9_graphite_memory.active.lifecycle import (
    ActiveAgentSessionState,
    SessionLifecycle,
)
from l9_graphite_memory.active.models import (
    ActiveContext,
    ActiveContextDraft,
    ActiveObservation,
    AgentEvent,
    AgentEventType,
    AgentIdentity,
    AgentLease,
    AgentPresence,
    AgentScope,
    AgentStatus,
    AgentSubscription,
    LeaseGrant,
)
from l9_graphite_memory.active.ports import ActiveStore, AwarenessBus

logger = logging.getLogger("l9_graphite_memory.active.client")

Clock = Callable[[], datetime]


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(slots=True)
class _SessionRuntimeConfig:
    heartbeat_interval_seconds: int
    lease_ttl_seconds: int
    heartbeat_failure_threshold: int
    resync_backoff_seconds: float


@dataclass(slots=True)
class ActiveMemoryHealth:
    """Independent health of the active store and the awareness bus.

    ``store`` and ``bus`` carry each adapter's own probe result (or the
    typed failure that stopped it). ``healthy`` is true only when both
    probes completed; a disabled binding is never healthy, it is simply
    not selected (``enabled`` is false), so a deployment that requires
    active memory cannot read a null adapter as green.
    """

    enabled: bool
    backend: str
    healthy: bool
    store: dict[str, object]
    bus: dict[str, object]
    deployment: dict[str, object]
    error: str | None = None


@dataclass(slots=True)
class ActiveMemoryBinding:
    """One configured active-memory runtime: adapters, identity and policy.

    Built by `l9_graphite_memory.adapters.factory.build_active_memory` from
    `MemorySettings` and held by `MemoryRuntime`. It is the only supported
    way a consumer obtains an `ActiveAgentClient` against a configured
    backend (ADR-067): the consumer calls `client()` and never instantiates
    an adapter. The binding also answers independent readiness for the
    store and the bus, which is how the deployment proves the Redis leg is
    real rather than inferring it from an installed symbol.
    """

    backend: str
    enabled: bool
    required: bool
    deployment_id: str
    trust_domain: str
    environment: str
    store: ActiveStore
    bus: AwarenessBus
    credential_source: str | None = None
    heartbeat_interval_seconds: int = 10
    lease_ttl_seconds: int = 30
    heartbeat_failure_threshold: int = 3
    resync_backoff_seconds: float = 1.0

    def client(self, *, clock: Clock = _default_clock) -> ActiveAgentClient:
        """Construct a session client bound to this deployment's adapters."""

        return ActiveAgentClient(
            store=self.store,
            bus=self.bus,
            deployment_id=self.deployment_id,
            clock=clock,
            heartbeat_interval_seconds=self.heartbeat_interval_seconds,
            lease_ttl_seconds=self.lease_ttl_seconds,
            heartbeat_failure_threshold=self.heartbeat_failure_threshold,
            resync_backoff_seconds=self.resync_backoff_seconds,
        )

    def describe(self) -> dict[str, object]:
        """Non-secret description for receipts and readiness output."""

        return {
            "backend": self.backend,
            "enabled": self.enabled,
            "required": self.required,
            "deployment_id": self.deployment_id,
            "trust_domain": self.trust_domain,
            "environment": self.environment,
            "credential_source": self.credential_source,
        }

    async def health(self) -> ActiveMemoryHealth:
        """Probe the store and the bus independently; never raise."""

        store_result = await _probe(self.store.health)
        bus_result = await _probe(self.bus.health)
        failures = [r["error"] for r in (store_result, bus_result) if r.get("error")]
        return ActiveMemoryHealth(
            enabled=self.enabled,
            backend=self.backend,
            healthy=self.enabled and not failures,
            store=store_result,
            bus=bus_result,
            deployment=self.describe(),
            error="; ".join(str(f) for f in failures) or None,
        )

    async def close(self) -> None:
        """Release both adapters; a connection already torn down is not a failure."""

        for name, adapter in (("store", self.store), ("bus", self.bus)):
            try:
                await adapter.close()
            except (ActiveMemoryUnavailableError, RuntimeError, OSError) as exc:
                logger.debug("active-memory %s close reported %s", name, exc)


async def _probe(probe: Callable[[], Awaitable[object]]) -> dict[str, object]:
    """Run one adapter health probe and flatten its structural result.

    `ActiveMemoryBinding.health` promises never to raise, so every ordinary
    failure of a probe (not only the typed unavailability) is folded into
    the result. Cancellation still propagates (SES-11).
    """

    try:
        result = await probe()
    except ActiveMemoryUnavailableError as exc:
        return {"connectivity": "unavailable", "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - health must report, never raise
        return {"connectivity": "unavailable", "error": f"{type(exc).__name__}: {exc}"}
    snapshot: dict[str, object] = {}
    for name in ("backend", "connectivity", "authentication", "capabilities", "error"):
        value = getattr(result, name, None)
        if value is not None:
            snapshot[name] = list(value) if isinstance(value, tuple) else value
    if snapshot.get("connectivity") != "healthy" and "error" not in snapshot:
        snapshot["error"] = f"connectivity={snapshot.get('connectivity', 'unknown')}"
    return snapshot


LIST_ACTIVE_PAGE_SIZE = 100
"""Page size `ActiveAgentSession.list_active` requests from the store."""

LIST_ACTIVE_MAX_PEERS = 1000
"""Most peers one `ActiveAgentSession.list_active` call returns (SES-03)."""


class ActivePeers(tuple[AgentPresence, ...]):
    """The peers `list_active` returned, with an explicit truncation flag.

    A plain tuple to every existing caller; ``truncated`` is True when more
    peers matched than ``LIST_ACTIVE_MAX_PEERS`` and the rest were not read.
    """

    truncated: bool = False


class ActiveSessionSignalKind(str, Enum):
    """What a session reports to its consumer outside the call path."""

    HEARTBEAT_RESTARTED = "heartbeat_restarted"
    """The heartbeat failed unexpectedly and is being restarted (bounded)."""

    FAILED = "failed"
    """Supervision gave up; the session is FAILED and rejects writes."""

    CONTEXT_LOST = "context_lost"
    """Re-registration replaced the instance; its context did not survive."""


@dataclass(frozen=True, slots=True)
class ActiveSessionSignal:
    """A typed, observable event a session raises about itself (ADR-067).

    ``instance_id`` is the instance the signal concerns: for
    ``CONTEXT_LOST`` that is the old instance, and ``new_instance_id`` the
    one that replaced it. ``previous_context`` is the last context this
    session committed for the old instance, so the consumer can replay it;
    any ``expected_version`` it held for that context no longer applies.
    """

    kind: ActiveSessionSignalKind
    agent_id: str
    instance_id: str
    occurred_at: datetime
    new_instance_id: str | None = None
    previous_context: ActiveContext | None = None
    error: BaseException | None = None
    attempt: int | None = None


class ActiveSessionFailedError(ActiveMemoryUnavailableError):
    """The session's background supervision gave up and the session is FAILED.

    Reported by `ActiveAgentSession.background_exception()` and carried by
    the ``FAILED`` signal; ``__cause__`` is the failure that exhausted the
    restart bound. A FAILED session rejects writes until it is closed.
    """

    def __init__(self, agent_id: str, instance_id: str, attempts: int) -> None:
        self.agent_id = agent_id
        self.instance_id = instance_id
        self.attempts = attempts
        super().__init__(
            f"active-memory session failed for agent_id={agent_id!r} "
            f"instance_id={instance_id!r} after {attempts} heartbeat failure(s)"
        )


SignalListener = Callable[[ActiveSessionSignal], None]


_DEDUP_WINDOW = 1024
"""How many recent event ids a merged subscription remembers (SES-09)."""


async def _aclose(stream: AsyncIterator[AgentEvent]) -> None:
    closer = getattr(stream, "aclose", None)
    if closer is not None:
        try:
            await closer()
        except Exception as exc:  # noqa: BLE001 - closing a leg must not mask the caller's error
            logger.debug("awareness leg close reported %s", exc)


class SessionSubscription:
    """A live, merged awareness subscription handed out by a session (SES-04).

    One bus subscription per leg feeds a single iterator; an event that
    arrives on several legs (one `event_id`) is yielded once. It ends with
    `SubscriptionClosedError` when the session closes or `aclose()` is
    called, and re-raises the first error any leg raises.
    """

    def __init__(
        self,
        streams: list[AsyncIterator[AgentEvent]],
        *,
        on_close: Callable[[SessionSubscription], None],
    ) -> None:
        self._streams = streams
        self._on_close = on_close
        self._queue: asyncio.Queue[AgentEvent | BaseException] = asyncio.Queue()
        self._recent: dict[str, None] = {}
        self._closed = False
        self._pumps = [asyncio.ensure_future(self._pump(stream)) for stream in streams]

    async def _pump(self, stream: AsyncIterator[AgentEvent]) -> None:
        try:
            async for event in stream:
                self._queue.put_nowait(event)
            self._queue.put_nowait(SubscriptionClosedError("awareness leg ended"))
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - every leg failure reaches the reader
            self._queue.put_nowait(exc)

    def __aiter__(self) -> SessionSubscription:
        return self

    async def __anext__(self) -> AgentEvent:
        while True:
            if self._closed and self._queue.empty():
                raise SubscriptionClosedError("session subscription closed")
            item = await self._queue.get()
            if isinstance(item, BaseException):
                await self.aclose()
                raise item
            if item.event_id in self._recent:
                continue
            self._recent[item.event_id] = None
            if len(self._recent) > _DEDUP_WINDOW:
                del self._recent[next(iter(self._recent))]
            return item

    async def aclose(self) -> None:
        """End the subscription and release every leg; idempotent."""

        if self._closed:
            return
        self._closed = True
        for pump in self._pumps:
            pump.cancel()
        await asyncio.gather(*self._pumps, return_exceptions=True)
        for stream in self._streams:
            await _aclose(stream)
        self._queue.put_nowait(SubscriptionClosedError("session subscription closed"))
        self._on_close(self)


class ActiveAgentClient:
    """Entry point for constructing external-runtime active-memory sessions.

    Instances are constructed through `ActiveMemoryBinding.client()`, the
    binding `l9_graphite_memory.adapters.factory.build_active_memory` yields
    from settings, and are bound to exactly one `ActiveStore`/`AwarenessBus`
    pair for one deployment. External consumer code receives an
    already-constructed `ActiveAgentClient` and never instantiates adapters
    itself.
    """

    def __init__(
        self,
        *,
        store: ActiveStore,
        bus: AwarenessBus,
        deployment_id: str,
        clock: Clock = _default_clock,
        heartbeat_interval_seconds: int = 10,
        lease_ttl_seconds: int = 30,
        heartbeat_failure_threshold: int = 3,
        resync_backoff_seconds: float = 1.0,
    ) -> None:
        self._store = store
        self._bus = bus
        self._deployment_id = deployment_id
        self._clock = clock
        self._runtime_config = _SessionRuntimeConfig(
            heartbeat_interval_seconds=heartbeat_interval_seconds,
            lease_ttl_seconds=lease_ttl_seconds,
            heartbeat_failure_threshold=heartbeat_failure_threshold,
            resync_backoff_seconds=resync_backoff_seconds,
        )

    @asynccontextmanager
    async def open_session(
        self,
        *,
        agent_id: str,
        role: str,
        principal_id: str,
        group_ids: tuple[str, ...] = (),
        session_id: str | None = None,
        capabilities: frozenset[str] = frozenset(),
    ) -> AsyncIterator[ActiveAgentSession]:
        """Open a supervised active-agent session as an async context manager.

        On exit (including exception), the session transitions through
        DRAINING to CLOSED, unregistering its lease and stopping all
        background tasks. This is the only supported way to obtain an
        `ActiveAgentSession`.
        """
        session = ActiveAgentSession(
            store=self._store,
            bus=self._bus,
            deployment_id=self._deployment_id,
            agent_id=agent_id,
            role=role,
            principal_id=principal_id,
            group_ids=group_ids,
            session_id=session_id,
            capabilities=capabilities,
            clock=self._clock,
            runtime_config=self._runtime_config,
        )
        try:
            await session.start()
            yield session
        finally:
            await session.close()

    async def close(self) -> None:
        """Release the underlying store and bus resources.

        Must be called once during application shutdown after all
        sessions have been closed. The bus is closed even when closing the
        store raises (SES-11).
        """
        try:
            await self._store.close()
        finally:
            await self._bus.close()


class ActiveAgentSession:
    """One external agent's supervised active-memory session.

    Manages: registration, heartbeat renewal, context writes, peer
    discovery, event subscription, degradation detection, reconnect and
    resynchronization, and graceful shutdown. See ADR-067 for the full
    state machine and background-task supervision requirements.
    """

    def __init__(
        self,
        *,
        store: ActiveStore,
        bus: AwarenessBus,
        deployment_id: str,
        agent_id: str,
        role: str,
        principal_id: str,
        group_ids: tuple[str, ...],
        session_id: str | None,
        capabilities: frozenset[str],
        clock: Clock,
        runtime_config: _SessionRuntimeConfig,
    ) -> None:
        self._store = store
        self._bus = bus
        self._deployment_id = deployment_id
        self._agent_id = agent_id
        self._role = role
        self._principal_id = principal_id
        self._group_ids = group_ids
        self._session_id = session_id
        self._capabilities = capabilities
        self._clock = clock
        self._runtime_config = runtime_config

        self._lifecycle = SessionLifecycle()
        self._instance_id = self._generate_instance_id()
        self._lease: AgentLease | None = None
        # A registration in flight at the store. It runs shielded, so a
        # cancelled start() cannot drop a lease the store has already minted:
        # close() awaits it and releases the lease it returned (SES-06).
        self._pending_registration: asyncio.Future[LeaseGrant] | None = None
        self._last_context: ActiveContext | None = None
        self._signals: list[ActiveSessionSignal] = []
        self._signal_listeners: list[SignalListener] = []
        self._subscriptions: set[SessionSubscription] = set()
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._heartbeat_failures = 0
        # One heartbeat at a time. The supervised loop is not the only caller
        # of `_heartbeat_once()`, and a renew, resynchronization or
        # re-registration suspends on the store between lifecycle transitions.
        # Two unserialized heartbeats that both saw an expired lease both
        # entered `_reregister()`, and the second attempted the illegal
        # RE_REGISTERING -> RE_REGISTERING edge. Under this lock the later
        # heartbeat runs after the earlier one finished and renews the lease
        # that re-registration issued.
        self._heartbeat_lock = asyncio.Lock()
        self._background_exception: BaseException | None = None
        self._closed = asyncio.Event()

    @staticmethod
    def _generate_instance_id() -> str:
        return uuid.uuid4().hex

    @property
    def state(self) -> ActiveAgentSessionState:
        """Current lifecycle state of this session."""
        return self._lifecycle.state

    @property
    def instance_id(self) -> str:
        """This session's current process-incarnation identifier.

        Changes on every re-registration; the `agent_id` remains stable.
        """
        return self._instance_id

    def background_exception(self) -> BaseException | None:
        """Return any exception raised by a supervised background task.

        External runtimes MUST poll this (or check it after `close()`)
        to avoid silently losing heartbeat/subscription failures.
        """
        return self._background_exception

    def signals(self) -> tuple[ActiveSessionSignal, ...]:
        """Every signal this session has raised, oldest first.

        The pull form of `add_signal_listener`: a consumer that polls
        `background_exception()` can read the same events here.
        """
        return tuple(self._signals)

    def add_signal_listener(self, listener: SignalListener) -> None:
        """Call ``listener`` synchronously with every later signal.

        A listener that raises is logged and never breaks supervision.
        """
        self._signal_listeners.append(listener)

    def _emit(
        self,
        kind: ActiveSessionSignalKind,
        *,
        instance_id: str | None = None,
        new_instance_id: str | None = None,
        previous_context: ActiveContext | None = None,
        error: BaseException | None = None,
        attempt: int | None = None,
    ) -> None:
        signal = ActiveSessionSignal(
            kind=kind,
            agent_id=self._agent_id,
            instance_id=instance_id or self._instance_id,
            occurred_at=self._clock(),
            new_instance_id=new_instance_id,
            previous_context=previous_context,
            error=error,
            attempt=attempt,
        )
        self._signals.append(signal)
        logger.warning(
            "active-memory session signal %s for agent_id=%s instance_id=%s",
            kind.value,
            self._agent_id,
            signal.instance_id,
        )
        for listener in tuple(self._signal_listeners):
            try:
                listener(signal)
            except Exception as exc:  # noqa: BLE001 - a listener must not stop supervision
                logger.warning(
                    "active-memory signal listener failed for agent_id=%s: %s",
                    self._agent_id,
                    exc,
                )

    async def start(self) -> None:
        """Register this agent instance and start heartbeat supervision.

        Raises:
            ActiveMemoryUnavailableError: if registration fails because
                the backend cannot be reached, or the session was closed
                while it registered.
        """
        self._lifecycle.transition_to(ActiveAgentSessionState.REGISTERING)
        try:
            await self._register()
        except ActiveMemoryUnavailableError:
            if self._lifecycle.state is ActiveAgentSessionState.REGISTERING:
                self._lifecycle.transition_to(ActiveAgentSessionState.FAILED)
            raise
        self._lifecycle.transition_to(ActiveAgentSessionState.ACTIVE)
        await self._publish_status(AgentStatus.ACTIVE)
        self._heartbeat_task = asyncio.ensure_future(self._heartbeat_loop())

    async def _register(self) -> None:
        identity = AgentIdentity(
            agent_id=self._agent_id,
            instance_id=self._instance_id,
            role=self._role,
            principal_id=self._principal_id,
            capabilities=self._capabilities,
            session_id=self._session_id,
            memory_group_ids=self._group_ids,
        )
        # The store mints the lease (ADR-067 amendment, ADP-01): its id and
        # validity window come from the store, never from this client (SES-01).
        pending = asyncio.ensure_future(
            self._store.register_lease(
                identity,
                lease_ttl_seconds=self._runtime_config.lease_ttl_seconds,
                heartbeat_interval_seconds=self._runtime_config.heartbeat_interval_seconds,
            )
        )
        self._pending_registration = pending
        try:
            grant = await asyncio.shield(pending)
        except asyncio.CancelledError:
            # The registration keeps running; close() collects and releases it.
            raise
        except BaseException:
            self._pending_registration = None
            raise
        self._pending_registration = None
        if self._closed.is_set():
            # close() ran while the store was registering. Releasing is
            # idempotent for the lease holder, so this is safe even when
            # close() already collected the same registration (SES-06).
            await self._release(grant.lease)
            raise ActiveMemoryUnavailableError(
                f"session for agent_id={self._agent_id!r} closed during registration"
            )
        self._lease = grant.lease
        self._heartbeat_failures = 0
        await self._announce(AgentEventType.AGENT_REGISTERED, grant.presence.presence_version)

    async def _collect_pending_registration(self) -> None:
        """Release the lease of a registration still in flight at close()."""

        pending, self._pending_registration = self._pending_registration, None
        if pending is None:
            return
        try:
            grant = await asyncio.wait_for(
                asyncio.shield(pending), timeout=self._runtime_config.lease_ttl_seconds
            )
        except asyncio.TimeoutError:
            # A registration that has not answered within one lease TTL is
            # abandoned; any lease it minted lapses on its own.
            pending.cancel()
            return
        except Exception as exc:  # noqa: BLE001 - nothing was registered to release
            logger.debug("in-flight registration for %s ended with %s", self._agent_id, exc)
            return
        await self._release(grant.lease)

    async def _release(self, lease: AgentLease) -> bool:
        """Unregister ``lease`` best effort; True when the store accepted it."""

        try:
            await self._store.unregister(lease)
        except ActiveMemoryUnavailableError as exc:
            logger.warning(
                "failed to unregister lease for agent_id=%s instance_id=%s; "
                "lease will expire naturally: %s",
                lease.agent_id,
                lease.instance_id,
                exc,
            )
            return False
        return True

    async def _announce(
        self,
        event_type: AgentEventType,
        state_version: int | None,
        *,
        instance_id: str | None = None,
    ) -> None:
        """Publish a lifecycle pointer on the awareness bus, best effort.

        The bus is lossy by contract (`AwarenessBus`): a publish failure is
        logged and never fails the store operation it follows. One event per
        requested group, plus the deployment-wide channel, so a peer
        subscribed to either sees the pointer and re-reads current state.
        """

        now = self._clock()
        # A group-scoped agent publishes only on its groups' legs: the
        # deployment-wide leg reaches every subscriber of the deployment and
        # must carry nothing group-private (ADR-065 amendment, D1'; SES-02).
        legs: tuple[str | None, ...] = self._group_ids if self._group_ids else (None,)
        # Every leg carries the same event id: one logical event, so a
        # subscriber that merges legs (`ActiveAgentSession.subscribe`) can
        # drop the copies (SES-09).
        event_id = uuid.uuid4().hex
        for group_id in legs:
            event = AgentEvent(
                event_id=event_id,
                event_type=event_type,
                agent_id=self._agent_id,
                instance_id=instance_id or self._instance_id,
                role=self._role,
                deployment_id=self._deployment_id,
                occurred_at=now,
                group_id=group_id,
                state_version=state_version,
            )
            try:
                await self._bus.publish(event)
            except ActiveMemoryUnavailableError as exc:
                logger.debug(
                    "awareness publish skipped for agent_id=%s event=%s: %s",
                    self._agent_id,
                    event_type.value,
                    exc,
                )

    async def _heartbeat_loop(self) -> None:
        """Supervise the heartbeat; restart it on failure, within a bound.

        A typed unavailability is absorbed inside `_heartbeat_once()`. Any
        other failure used to end this loop for good with the session left
        rejecting writes and no further renewals (SES-07). Now each such
        failure is recorded, the session degrades, and the loop restarts
        after ``resync_backoff_seconds * attempt``; after
        ``heartbeat_failure_threshold`` consecutive failures the session
        moves to FAILED and raises the ``FAILED`` signal.
        """

        interval = self._runtime_config.heartbeat_interval_seconds
        bound = max(1, self._runtime_config.heartbeat_failure_threshold)
        consecutive = 0
        while not self._closed.is_set():
            await asyncio.sleep(interval)
            if self._closed.is_set():
                return
            try:
                await self._heartbeat_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - must observe all failures
                consecutive += 1
                if not self._heartbeat_failed(exc, consecutive, bound):
                    return
                await asyncio.sleep(self._runtime_config.resync_backoff_seconds * consecutive)
                continue
            except BaseException as exc:  # noqa: BLE001 # NOSONAR(S5754)
                self._heartbeat_failed(exc, bound, bound)
                return
            consecutive = 0

    def _heartbeat_failed(self, exc: BaseException, attempt: int, bound: int) -> bool:
        """Record one unexpected heartbeat failure; True when it may restart."""

        self._background_exception = exc
        logger.warning(
            "active-memory heartbeat failed for agent_id=%s instance_id=%s (%d/%d): %s",
            self._agent_id,
            self._instance_id,
            attempt,
            bound,
            exc,
        )
        if self._closed.is_set() or self._lifecycle.state in (
            ActiveAgentSessionState.DRAINING,
            ActiveAgentSessionState.FAILED,
            ActiveAgentSessionState.CLOSED,
        ):
            return False
        self._enter_degraded()
        if attempt < bound:
            self._emit(ActiveSessionSignalKind.HEARTBEAT_RESTARTED, error=exc, attempt=attempt)
            return True
        self._lifecycle.transition_to(ActiveAgentSessionState.FAILED)
        failure = ActiveSessionFailedError(self._agent_id, self._instance_id, attempt)
        failure.__cause__ = exc
        self._background_exception = failure
        self._emit(ActiveSessionSignalKind.FAILED, error=failure, attempt=attempt)
        return False

    def _enter_degraded(self) -> None:
        """Move to DEGRADED from any state that can still recover there."""

        if self._lifecycle.state in (
            ActiveAgentSessionState.ACTIVE,
            ActiveAgentSessionState.RESYNCHRONIZING,
            ActiveAgentSessionState.RE_REGISTERING,
        ):
            self._lifecycle.transition_to(ActiveAgentSessionState.DEGRADED)

    async def _heartbeat_once(self) -> None:
        async with self._heartbeat_lock:
            await self._heartbeat_once_locked()

    async def _heartbeat_once_locked(self) -> None:
        if self._lease is None:
            if self._lifecycle.state is ActiveAgentSessionState.DEGRADED:
                # A re-registration released the old lease and could not
                # register the new instance; try again rather than renew a
                # lease that no longer exists.
                await self._reregister()
                return
            raise ActiveMemoryUnavailableError(
                f"session for agent_id={self._agent_id!r} holds no lease in state "
                f"{self._lifecycle.state.value!r}"
            )
        try:
            await self._store.renew(self._lease)
            self._heartbeat_failures = 0
            if self._lifecycle.state is ActiveAgentSessionState.DEGRADED:
                await self._resynchronize()
        except LeaseExpiredError:
            if self._lifecycle.state is ActiveAgentSessionState.DRAINING:
                # Shutdown is under way; the lease lapsing now is the
                # expected end state, not a reason to register again.
                return
            await self._reregister()
        except ActiveMemoryUnavailableError:
            self._heartbeat_failures += 1
            if (
                self._heartbeat_failures >= self._runtime_config.heartbeat_failure_threshold
                and self._lifecycle.state is ActiveAgentSessionState.ACTIVE
            ):
                self._lifecycle.transition_to(ActiveAgentSessionState.DEGRADED)

    async def _resynchronize(self) -> None:
        self._lifecycle.transition_to(ActiveAgentSessionState.RESYNCHRONIZING)
        try:
            presence = await self._store.get_presence(self._agent_id, self._instance_id)
            if presence is None:
                await self._reregister()
                return
            self._lifecycle.transition_to(ActiveAgentSessionState.ACTIVE)
        except ActiveMemoryUnavailableError:
            self._lifecycle.transition_to(ActiveAgentSessionState.DEGRADED)

    async def _reregister(self) -> None:
        if self._lifecycle.state is ActiveAgentSessionState.DEGRADED:
            # ADR-067: a degraded session recovers through RESYNCHRONIZING,
            # and only an expired lease found there leads to RE_REGISTERING.
            # An outage longer than the lease TTL reaches here with the lease
            # already rejected, so the resynchronization step is the
            # transition itself; skipping it was an illegal edge that ended
            # the heartbeat loop for good.
            self._lifecycle.transition_to(ActiveAgentSessionState.RESYNCHRONIZING)
        self._lifecycle.transition_to(ActiveAgentSessionState.RE_REGISTERING)
        previous = self._lease
        previous_instance_id = self._instance_id
        previous_context = self._last_context
        self._instance_id = self._generate_instance_id()
        if previous is not None:
            # The old incarnation is gone with its lease, but its presence and
            # context keys may outlive it until their own TTL (a backend that
            # persisted through the outage keeps them). Clear them so peers
            # do not list two instances of one agent. Unregister removes that
            # previous presence even when the lease record has already lapsed,
            # and stays inert only when a different lease holds the instance.
            try:
                await self._store.unregister(previous)
            except ActiveMemoryUnavailableError as exc:
                logger.debug("stale presence cleanup deferred for %s: %s", self._agent_id, exc)
            self._lease = None
            self._last_context = None
            # Peers learn the old instance is gone, and the consumer learns
            # its context went with it and must be rewritten (SES-08).
            await self._announce(
                AgentEventType.AGENT_UNREGISTERED, None, instance_id=previous_instance_id
            )
            self._emit(
                ActiveSessionSignalKind.CONTEXT_LOST,
                instance_id=previous_instance_id,
                new_instance_id=self._instance_id,
                previous_context=previous_context,
            )
        try:
            await self._register()
        except ActiveMemoryUnavailableError:
            self._lifecycle.transition_to(ActiveAgentSessionState.DEGRADED)
            return
        self._lifecycle.transition_to(ActiveAgentSessionState.RESYNCHRONIZING)
        self._lifecycle.transition_to(ActiveAgentSessionState.ACTIVE)
        await self._publish_status(AgentStatus.ACTIVE)

    async def _publish_status(self, status: AgentStatus) -> None:
        """Record ``status`` on this instance's presence, best effort (SES-05).

        Presence status is informational for peers; failing to record it
        never fails the lifecycle step it follows.
        """

        lease = self._lease
        if lease is None:
            return
        try:
            await self._store.set_status(lease, status)
        except (ActiveMemoryUnavailableError, LeaseExpiredError) as exc:
            logger.warning(
                "active-memory status %s not recorded for agent_id=%s instance_id=%s: %s",
                status.value,
                self._agent_id,
                lease.instance_id,
                exc,
            )

    @property
    def authorized_group_ids(self) -> frozenset[str]:
        """The groups this session may read and subscribe to (D1', SES-02).

        They are the groups the session was opened with, which the consumer
        derives from the authenticated principal's grants. Agents in no
        group are deployment-public and always visible.
        """
        return frozenset(self._group_ids)

    async def replace_context(
        self,
        *,
        objective: str | None,
        status: AgentStatus,
        working_on: tuple[str, ...] = (),
        blockers: tuple[str, ...] = (),
        expected_version: int | None = None,
        observations: tuple[ActiveObservation, ...] = (),
        graph_references: tuple[str, ...] = (),
    ) -> ActiveContext:
        """Atomically replace this session's active context.

        ``observations`` and ``graph_references`` complete the
        `ActiveContextDraft` the store accepts; both default to empty, as
        before (SES-10).

        Raises:
            ActiveMemoryUnavailableError: if the session is not in the
                ACTIVE state, or if the backend cannot be reached.
            ContextVersionConflictError: if `expected_version` does not
                match the currently stored version.
            LeaseExpiredError: if the lease has expired; caller should
                allow the session to re-register before retrying.
        """
        if not self._lifecycle.can_write():
            raise ActiveMemoryUnavailableError(
                f"cannot write context while session is in state {self._lifecycle.state.value!r}"
            )
        if self._lease is None:
            raise ActiveMemoryUnavailableError(
                f"cannot write context: session for agent_id={self._agent_id!r} holds no lease"
            )
        draft = ActiveContextDraft(
            objective=objective,
            status=status,
            working_on=working_on,
            blockers=blockers,
            observations=observations,
            graph_references=graph_references,
        )
        context = await self._store.put_context(self._lease, expected_version, draft)
        self._last_context = context
        await self._announce(AgentEventType.AGENT_CONTEXT_UPDATED, context.version)
        return context

    async def get_peer_context(self, agent_id: str, instance_id: str) -> ActiveContext | None:
        """Read another agent instance's current context, or None if absent/expired.

        Discovery comes from `list_active()`; this reads the content a peer
        committed with `replace_context()`. It is a read of shared state,
        permitted in every non-terminal session state.
        """

        if self._lifecycle.state in (
            ActiveAgentSessionState.CLOSED,
            ActiveAgentSessionState.FAILED,
            ActiveAgentSessionState.NEW,
        ):
            raise ActiveMemoryUnavailableError(
                f"cannot read peer context while session is in state {self.state.value!r}"
            )
        return await self._store.get_context(
            agent_id, instance_id, authorized_group_ids=self.authorized_group_ids
        )

    async def list_active(
        self, *, group_id: str | None = None, roles: frozenset[str] | None = None
    ) -> ActivePeers:
        """Return currently active peers matching the given filters.

        Only peers visible to this session's `authorized_group_ids` are
        returned, and a ``group_id`` outside them raises
        `ScopeAuthorizationError` (SES-02). Pages are drained up to
        ``LIST_ACTIVE_MAX_PEERS``; when more peers exist the result's
        ``truncated`` is True (SES-03). The result is a tuple, as before.

        Note: `roles` filtering beyond a single role is applied
        client-side over the drained pages; the underlying port supports a
        single role filter per call.
        """
        scope = AgentScope(
            deployment_id=self._deployment_id,
            group_id=group_id,
            role=next(iter(roles)) if roles and len(roles) == 1 else None,
            authorized_group_ids=self.authorized_group_ids,
        )
        collected: list[AgentPresence] = []
        cursor: str | None = None
        truncated = False
        while True:
            remaining = LIST_ACTIVE_MAX_PEERS - len(collected)
            page = await self._store.list_active(
                scope, cursor=cursor, limit=min(LIST_ACTIVE_PAGE_SIZE, remaining)
            )
            collected.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
            if len(collected) >= LIST_ACTIVE_MAX_PEERS:
                truncated = True
                logger.warning(
                    "active-memory list_active truncated at %d peers for agent_id=%s",
                    LIST_ACTIVE_MAX_PEERS,
                    self._agent_id,
                )
                break
        items = collected
        if roles and len(roles) != 1:
            items = [p for p in collected if p.identity.role in roles]
        peers = ActivePeers(items)
        peers.truncated = truncated
        return peers

    async def open_subscription(self, *, group_id: str | None = None) -> SessionSubscription:
        """Subscribe eagerly; when this returns, delivery is live on every leg.

        Events published after it returns are delivered (subject to the bus's
        lossy contract) even before the first iteration (ADP-26 ready signal,
        SES-04). With ``group_id`` the subscription covers that group, which
        must be one of `authorized_group_ids`. Without it, it covers every leg
        this session may hear: the deployment-wide leg and each authorized
        group's leg, merged, with the per-leg copies of one event dropped
        (SES-09). `close()` ends it with `SubscriptionClosedError`.

        Raises:
            ActiveMemoryUnavailableError: if the session is NEW, FAILED or
                closed, or the bus cannot be reached.
            ScopeAuthorizationError: if ``group_id`` is not authorized.
        """
        if self._closed.is_set() or self._lifecycle.state in (
            ActiveAgentSessionState.NEW,
            ActiveAgentSessionState.FAILED,
            ActiveAgentSessionState.CLOSED,
        ):
            raise ActiveMemoryUnavailableError(
                f"cannot subscribe while session is in state {self._lifecycle.state.value!r}"
            )
        authorized = self.authorized_group_ids
        legs: tuple[str | None, ...] = (
            (group_id,) if group_id is not None else (None, *sorted(authorized))
        )
        streams: list[AsyncIterator[AgentEvent]] = []
        try:
            for leg in legs:
                scope = AgentScope(
                    deployment_id=self._deployment_id,
                    group_id=leg,
                    authorized_group_ids=authorized,
                )
                streams.append(await self._bus.open_subscription(AgentSubscription(scope=scope)))
        except BaseException:
            for stream in streams:
                await _aclose(stream)
            raise
        subscription = SessionSubscription(streams, on_close=self._subscriptions.discard)
        self._subscriptions.add(subscription)
        return subscription

    async def subscribe(self, *, group_id: str | None = None) -> AsyncIterator[AgentEvent]:
        """Subscribe to awareness events scoped to this deployment.

        This is a best-effort, at-most-once stream (see `AwarenessBus`).
        Consumers MUST treat gaps as expected and re-read current state
        via `list_active()` / context reads rather than assuming
        delivery completeness. Legs and refusals are those of
        `open_subscription`, which this lazy form opens on first iteration.
        """
        subscription = await self.open_subscription(group_id=group_id)
        try:
            async for event in subscription:
                yield event
        finally:
            await subscription.aclose()

    async def drain(self) -> None:
        """Begin graceful shutdown: stop writes, keep lease until close()."""
        if self._lifecycle.state in (
            ActiveAgentSessionState.ACTIVE,
            ActiveAgentSessionState.DEGRADED,
        ):
            self._lifecycle.transition_to(ActiveAgentSessionState.DRAINING)
            await self._publish_status(AgentStatus.DRAINING)
            await self._announce(AgentEventType.AGENT_DRAINING, None)

    async def _cancel_heartbeat_task(self) -> None:
        if self._heartbeat_task is None:
            return
        self._heartbeat_task.cancel()
        try:
            await self._heartbeat_task
        except asyncio.CancelledError:  # NOSONAR(S7497)
            # Expected: we just cancelled this task ourselves above, and this
            # `close()` coroutine is not itself being cancelled, so the
            # cancellation does not need to propagate further.
            pass

    async def _unregister_lease(self) -> None:
        # Every lease-holding state has a DRAINING edge (SES-06); FAILED
        # closes directly and keeps its lease release below.
        if self._lifecycle.state not in (
            ActiveAgentSessionState.DRAINING,
            ActiveAgentSessionState.FAILED,
        ):
            self._lifecycle.transition_to(ActiveAgentSessionState.DRAINING)
        await self._collect_pending_registration()
        lease, self._lease = self._lease, None
        if lease is not None and await self._release(lease):
            await self._announce(
                AgentEventType.AGENT_UNREGISTERED, None, instance_id=lease.instance_id
            )

    def _finalize_closed_state(self) -> None:
        state = self._lifecycle.state
        if state is ActiveAgentSessionState.CLOSED:
            return
        if state not in (
            ActiveAgentSessionState.NEW,
            ActiveAgentSessionState.DRAINING,
            ActiveAgentSessionState.FAILED,
        ):
            self._lifecycle.transition_to(ActiveAgentSessionState.DRAINING)
        self._lifecycle.transition_to(ActiveAgentSessionState.CLOSED)

    async def close(self) -> None:
        """Idempotently stop background tasks and unregister the lease."""
        if self._closed.is_set():
            return
        self._closed.set()

        await self._cancel_heartbeat_task()
        for subscription in tuple(self._subscriptions):
            await subscription.aclose()
        try:
            if self._lifecycle.state not in (
                ActiveAgentSessionState.CLOSED,
                ActiveAgentSessionState.NEW,
            ):
                await self._unregister_lease()
        finally:
            self._finalize_closed_state()
