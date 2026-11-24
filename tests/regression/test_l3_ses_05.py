"""SES-05 regression: the session publishes ACTIVE and DRAINING on its presence.

Before the fix a session's presence stayed STARTING for its whole life, so
peers could not tell a working agent from one still starting or shutting
down.
"""

from __future__ import annotations

from datetime import datetime, timezone

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import AgentStatus

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-05",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


async def test_presence_status_follows_the_session_lifecycle() -> None:
    store = InMemoryActiveStore(_DEPLOYMENT, clock=_clock)
    client = ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        presence = await store.get_presence("a", session.instance_id)
        assert presence is not None
        assert presence.status is AgentStatus.ACTIVE

        await session.drain()
        presence = await store.get_presence("a", session.instance_id)
        assert presence is not None
        assert presence.status is AgentStatus.DRAINING
