"""SES-09 regression: one logical event carries one event id across fan-out legs.

Before the fix `_announce` minted a fresh `event_id` for every leg, so a
subscriber that heard more than one leg could not tell one event from
several and saw each one repeatedly.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import (
    AgentEvent,
    AgentEventType,
    AgentScope,
    AgentStatus,
    AgentSubscription,
)

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-09",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


async def test_fan_out_legs_share_one_event_id_and_a_merged_reader_sees_it_once() -> None:
    bus = InMemoryAwarenessBus(_DEPLOYMENT)
    client = ActiveAgentClient(
        store=InMemoryActiveStore(_DEPLOYMENT, clock=_clock),
        bus=bus,
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )
    wire: list[AgentEvent] = []

    async def tap(group_id: str) -> None:
        scope = AgentScope(deployment_id=_DEPLOYMENT.deployment_id, group_id=group_id)
        async for event in bus.subscribe(AgentSubscription(scope=scope)):
            wire.append(event)

    tappers = [asyncio.ensure_future(tap(g)) for g in ("g1", "g2")]
    await asyncio.sleep(0)
    try:
        async with (
            client.open_session(
                agent_id="reader", role="r", principal_id="p", group_ids=("g1", "g2")
            ) as reader,
            client.open_session(
                agent_id="writer", role="r", principal_id="p", group_ids=("g1", "g2")
            ) as writer,
        ):
            received: list[AgentEvent] = []

            async def read() -> None:
                async for event in reader.subscribe():
                    received.append(event)

            readers = asyncio.ensure_future(read())
            for _ in range(5):
                await asyncio.sleep(0)
            await writer.replace_context(objective="o", status=AgentStatus.ACTIVE)
            for _ in range(10):
                await asyncio.sleep(0)

            legs = [
                e
                for e in wire
                if e.agent_id == "writer" and e.event_type is AgentEventType.AGENT_CONTEXT_UPDATED
            ]
            assert {e.group_id for e in legs} == {"g1", "g2"}
            assert len({e.event_id for e in legs}) == 1

            updates = [
                e
                for e in received
                if e.agent_id == "writer" and e.event_type is AgentEventType.AGENT_CONTEXT_UPDATED
            ]
            assert len(updates) == 1
            readers.cancel()
    finally:
        for tapper in tappers:
            tapper.cancel()
