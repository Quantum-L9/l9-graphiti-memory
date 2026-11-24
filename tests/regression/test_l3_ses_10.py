"""SES-10 regression: replace_context can set observations and graph references.

Before the fix `replace_context` built an `ActiveContextDraft` from
objective, status, working_on and blockers only, so a session could never
publish the draft's ``observations`` or ``graph_references``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import ActiveObservation, AgentStatus

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-10",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


async def test_observations_and_graph_references_reach_the_store() -> None:
    store = InMemoryActiveStore(_DEPLOYMENT, clock=_clock)
    client = ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )
    observation = ActiveObservation(
        observation_id="obs-1",
        kind="constraint",
        summary="the parser rejects tabs",
        created_at=_clock(),
    )
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        written = await session.replace_context(
            objective="o",
            status=AgentStatus.ACTIVE,
            observations=(observation,),
            graph_references=("node:1",),
        )
        assert written.draft.observations == (observation,)
        assert written.draft.graph_references == ("node:1",)
        stored = await store.get_context("a", session.instance_id)
        assert stored is not None
        assert stored.draft.observations == (observation,)
        assert stored.draft.graph_references == ("node:1",)
