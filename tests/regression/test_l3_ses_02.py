"""SES-02 regression: a session reads and hears only the groups it is authorized for.

Before the fix `get_peer_context`, `list_active` and `subscribe` passed no
group authorization to the ports, so a session saw every agent and context
of the deployment, and a group-scoped session also published its events on
the deployment-wide leg every subscriber receives (ADR-065 amendment, D1').
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.errors import ScopeAuthorizationError
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import (
    AgentEvent,
    AgentScope,
    AgentStatus,
    AgentSubscription,
)

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-02",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


async def test_reads_and_subscriptions_stay_inside_the_authorized_groups() -> None:
    store = InMemoryActiveStore(_DEPLOYMENT, clock=_clock)
    bus = InMemoryAwarenessBus(_DEPLOYMENT)
    client = ActiveAgentClient(
        store=store,
        bus=bus,
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )
    wire: list[AgentEvent] = []

    async def tap(group_id: str | None) -> None:
        scope = AgentScope(deployment_id=_DEPLOYMENT.deployment_id, group_id=group_id)
        async for event in bus.subscribe(AgentSubscription(scope=scope)):
            wire.append(event)

    # One unauthorized tap per leg: the deployment-wide leg and each group's.
    tappers = [asyncio.ensure_future(tap(leg)) for leg in (None, "g1", "g2")]
    await asyncio.sleep(0)
    try:
        async with (
            client.open_session(
                agent_id="alpha", role="r", principal_id="p", group_ids=("g1",)
            ) as alpha,
            client.open_session(
                agent_id="bravo", role="r", principal_id="p", group_ids=("g2",)
            ) as bravo,
            client.open_session(agent_id="public", role="r", principal_id="p") as public,
        ):
            await bravo.replace_context(objective="secret", status=AgentStatus.ACTIVE)
            await public.replace_context(objective="open", status=AgentStatus.ACTIVE)

            seen = {p.identity.agent_id for p in await alpha.list_active()}
            assert seen == {"alpha", "public"}
            assert await alpha.get_peer_context("bravo", bravo.instance_id) is None
            assert await alpha.get_peer_context("public", public.instance_id) is not None
            with pytest.raises(ScopeAuthorizationError):
                await alpha.list_active(group_id="g2")
            with pytest.raises(ScopeAuthorizationError):
                await anext(alpha.subscribe(group_id="g2"))

            await asyncio.sleep(0)
            bravo_events = [e for e in wire if e.agent_id == "bravo"]
            assert bravo_events
            assert {e.group_id for e in bravo_events} == {"g2"}, (
                "a group-scoped agent published on the deployment-wide leg"
            )
            public_events = [e for e in wire if e.agent_id == "public"]
            assert {e.group_id for e in public_events} == {None}
    finally:
        for tapper in tappers:
            tapper.cancel()
