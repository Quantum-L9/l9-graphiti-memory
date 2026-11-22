# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_25.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-25: a bus refuses to publish an event of another deployment."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.errors import DeploymentMismatchError
from l9_graphite_memory.active.models import (
    AgentEvent,
    AgentEventType,
    AgentScope,
    AgentSubscription,
)


def _event(group_id=None, deployment_id="conformance-test", event_id=None):
    return AgentEvent(
        event_id=event_id or uuid.uuid4().hex,
        event_type=AgentEventType.AGENT_HEARTBEAT,
        agent_id="agent-x",
        instance_id="instance-1",
        role="researcher",
        deployment_id=deployment_id,
        occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        group_id=group_id,
    )


def _scope(group_id=None):
    return AgentSubscription(scope=AgentScope(deployment_id="conformance-test", group_id=group_id))


@pytest.mark.asyncio
async def test_publish_refuses_a_foreign_deployment(bus) -> None:
    with pytest.raises(DeploymentMismatchError):
        await bus.publish(_event("team", deployment_id="other-deployment"))
