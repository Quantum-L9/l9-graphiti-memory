"""SES-04 regression: subscribe refuses dead sessions, is live when opened, ends on close.

Before the fix `subscribe` worked in any state (a NEW, FAILED or CLOSED
session could still subscribe), opened the bus subscription only on first
iteration so events published in between were lost, and `close()` left
every iterator the session had handed out blocked forever.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.client import ActiveAgentClient, ActiveAgentSession
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState
from l9_graphite_memory.active.models import AgentEventType, AgentStatus

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-04",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)
_BOUND = 1.0


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


def _client() -> ActiveAgentClient:
    return ActiveAgentClient(
        store=InMemoryActiveStore(_DEPLOYMENT, clock=_clock),
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )


def _unstarted(client: ActiveAgentClient) -> ActiveAgentSession:
    return ActiveAgentSession(
        store=client._store,
        bus=client._bus,
        deployment_id=client._deployment_id,
        agent_id="never-started",
        role="r",
        principal_id="p",
        group_ids=(),
        session_id=None,
        capabilities=frozenset(),
        clock=_clock,
        runtime_config=client._runtime_config,
    )


async def _first_event(session: ActiveAgentSession) -> object:
    return await asyncio.wait_for(anext(session.subscribe()), timeout=_BOUND)


async def test_a_new_session_cannot_subscribe() -> None:
    session = _unstarted(_client())
    with pytest.raises(ActiveMemoryUnavailableError):
        await _first_event(session)


async def test_a_failed_or_closed_session_cannot_subscribe() -> None:
    client = _client()
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        session._lifecycle.transition_to(ActiveAgentSessionState.DEGRADED)
        session._lifecycle.transition_to(ActiveAgentSessionState.FAILED)
        with pytest.raises(ActiveMemoryUnavailableError):
            await _first_event(session)
    with pytest.raises(ActiveMemoryUnavailableError):
        await _first_event(session)


async def test_an_opened_subscription_receives_events_published_before_iteration() -> None:
    client = _client()
    async with (
        client.open_session(agent_id="reader", role="r", principal_id="p") as reader,
        client.open_session(agent_id="writer", role="r", principal_id="p") as writer,
    ):
        subscription = await reader.open_subscription()
        await writer.replace_context(objective="o", status=AgentStatus.ACTIVE)
        event = await asyncio.wait_for(anext(subscription), timeout=_BOUND)
        assert event.agent_id == "writer"
        assert event.event_type is AgentEventType.AGENT_CONTEXT_UPDATED


async def test_close_ends_every_iterator_the_session_handed_out() -> None:
    client = _client()
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:

        async def consume() -> None:
            async for _ in session.subscribe():
                pass

        consumer = asyncio.ensure_future(consume())
        for _ in range(5):
            await asyncio.sleep(0)
    with pytest.raises(ActiveMemoryUnavailableError):
        await asyncio.wait_for(consumer, timeout=_BOUND)
