"""SES-06 regression: close() always reaches CLOSED and releases every lease.

Before the fix `close()` from REGISTERING, RESYNCHRONIZING or RE_REGISTERING
swallowed the illegal DRAINING/CLOSED transition and left the session in a
non-terminal state, and a registration the store committed before the
session recorded its lease was never released.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState, SessionLifecycle
from l9_graphite_memory.active.models import AgentIdentity, AgentLease, AgentPresence

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-06",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


class _GatedRegisterStore(InMemoryActiveStore):
    """Commits a registration, then waits on a gate before returning it.

    Both registration paths are gated: the base client registers through
    ``register`` and the fixed client through the store-minted
    ``register_lease`` (SES-01).
    """

    def __init__(self) -> None:
        super().__init__(_DEPLOYMENT, clock=_clock)
        self.committed = asyncio.Event()
        self.gate = asyncio.Event()

    async def register(self, identity: AgentIdentity, lease: AgentLease) -> AgentPresence:
        presence = await super().register(identity, lease)
        self.committed.set()
        await self.gate.wait()
        return presence

    async def register_lease(self, identity: AgentIdentity, **kwargs: int):  # type: ignore[no-untyped-def]
        grant = await super().register_lease(identity, **kwargs)  # type: ignore[misc]
        self.committed.set()
        await self.gate.wait()
        return grant


def _client(store: InMemoryActiveStore) -> ActiveAgentClient:
    return ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
    )


def _session(client: ActiveAgentClient):
    from l9_graphite_memory.active.client import ActiveAgentSession

    return ActiveAgentSession(
        store=client._store,
        bus=client._bus,
        deployment_id=client._deployment_id,
        agent_id="agent-ses-06",
        role="worker",
        principal_id="principal-ses-06",
        group_ids=(),
        session_id=None,
        capabilities=frozenset(),
        clock=_clock,
        runtime_config=client._runtime_config,
    )


@pytest.mark.parametrize(
    "path",
    [
        (ActiveAgentSessionState.REGISTERING,),
        (
            ActiveAgentSessionState.REGISTERING,
            ActiveAgentSessionState.ACTIVE,
            ActiveAgentSessionState.DEGRADED,
            ActiveAgentSessionState.RESYNCHRONIZING,
        ),
        (
            ActiveAgentSessionState.REGISTERING,
            ActiveAgentSessionState.ACTIVE,
            ActiveAgentSessionState.RE_REGISTERING,
        ),
    ],
)
def test_every_lease_holding_state_can_drain_to_closed(
    path: tuple[ActiveAgentSessionState, ...],
) -> None:
    lifecycle = SessionLifecycle()
    for state in path:
        lifecycle.transition_to(state)
    lifecycle.transition_to(ActiveAgentSessionState.DRAINING)
    lifecycle.transition_to(ActiveAgentSessionState.CLOSED)
    assert lifecycle.is_terminal()


def test_a_session_never_started_closes_through_a_declared_edge() -> None:
    lifecycle = SessionLifecycle()
    lifecycle.transition_to(ActiveAgentSessionState.CLOSED)
    assert lifecycle.state is ActiveAgentSessionState.CLOSED


async def test_close_during_registration_reaches_closed_and_releases_the_lease() -> None:
    store = _GatedRegisterStore()
    session = _session(_client(store))

    start = asyncio.ensure_future(session.start())
    await store.committed.wait()
    assert session.state is ActiveAgentSessionState.REGISTERING

    closing = asyncio.ensure_future(session.close())
    await asyncio.sleep(0)
    store.gate.set()
    await closing
    assert session.state is ActiveAgentSessionState.CLOSED

    with pytest.raises(ActiveMemoryUnavailableError):
        await start
    assert session.state is ActiveAgentSessionState.CLOSED
    assert await store.get_presence("agent-ses-06", session.instance_id) is None


async def test_a_cancelled_registration_the_store_committed_is_released_on_close() -> None:
    store = _GatedRegisterStore()
    session = _session(_client(store))

    start = asyncio.ensure_future(session.start())
    await store.committed.wait()
    start.cancel()
    with pytest.raises(asyncio.CancelledError):
        await start
    assert await store.get_presence("agent-ses-06", session.instance_id) is not None

    closing = asyncio.ensure_future(session.close())
    await asyncio.sleep(0)
    store.gate.set()
    await closing
    assert session.state is ActiveAgentSessionState.CLOSED
    assert await store.get_presence("agent-ses-06", session.instance_id) is None
