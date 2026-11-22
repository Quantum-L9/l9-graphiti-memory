"""SES-08 regression: re-registration announces the old instance and surfaces context loss.

Before the fix `_reregister` replaced the instance id, unregistered the old
lease silently, and dropped the context written for the old instance: peers
heard no AGENT_UNREGISTERED for it and the consumer's ``expected_version``
quietly stopped meaning anything.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from l9_graphite_memory.active import ActiveSessionSignalKind
from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState
from l9_graphite_memory.active.models import (
    AgentEvent,
    AgentEventType,
    AgentScope,
    AgentStatus,
    AgentSubscription,
)

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-08",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


async def test_reregistration_announces_the_old_instance_and_signals_context_loss() -> None:
    clock = _Clock()
    store = InMemoryActiveStore(_DEPLOYMENT, clock=clock)
    bus = InMemoryAwarenessBus(_DEPLOYMENT)
    client = ActiveAgentClient(
        store=store,
        bus=bus,
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=clock,
        heartbeat_interval_seconds=1,
        lease_ttl_seconds=3,
    )
    events: list[AgentEvent] = []

    async def collect() -> None:
        subscription = AgentSubscription(scope=AgentScope(deployment_id=_DEPLOYMENT.deployment_id))
        async for event in bus.subscribe(subscription):
            events.append(event)

    collector = asyncio.ensure_future(collect())
    await asyncio.sleep(0)
    try:
        async with client.open_session(
            agent_id="agent-ses-08", role="worker", principal_id="p"
        ) as session:
            written = await session.replace_context(objective="o", status=AgentStatus.ACTIVE)
            old_instance = session.instance_id

            clock.now += timedelta(seconds=4)
            await session._heartbeat_once()

            assert session.state is ActiveAgentSessionState.ACTIVE
            assert session.instance_id != old_instance
            await asyncio.sleep(0)
            unregistered = [
                e
                for e in events
                if e.event_type is AgentEventType.AGENT_UNREGISTERED
                and e.instance_id == old_instance
            ]
            assert unregistered, "peers were not told the old instance is gone"

            lost = [s for s in session.signals() if s.kind is ActiveSessionSignalKind.CONTEXT_LOST]
            assert len(lost) == 1
            assert lost[0].instance_id == old_instance
            assert lost[0].new_instance_id == session.instance_id
            assert lost[0].previous_context == written

            # The new instance starts its own context history.
            replayed = await session.replace_context(objective="o", status=AgentStatus.ACTIVE)
            assert replayed.version == 1
    finally:
        collector.cancel()
