# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_20.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-20: group_id=None selects the deployment-wide leg only, on every adapter.

In-memory treated it as a wildcard over every group while Redis subscribed to
the deployment-wide channel only. D1′ makes groups an authorization boundary,
so the wildcard is not the contract.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest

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
async def test_deployment_wide_subscription_sees_only_deployment_wide_events(bus) -> None:
    received = []

    async def consume():
        async for event in bus.subscribe(_scope(None)):
            received.append(event)
            return

    task = asyncio.ensure_future(consume())
    await asyncio.sleep(0.05)
    await bus.publish(_event("team"))
    await bus.publish(_event(None, event_id="global-1"))
    await asyncio.wait_for(task, timeout=5.0)
    assert [e.event_id for e in received] == ["global-1"]
