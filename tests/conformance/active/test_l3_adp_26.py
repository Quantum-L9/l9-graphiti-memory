# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_26.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-26: an eager subscription delivers events published before first iteration."""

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
async def test_open_subscription_is_live_on_return(bus) -> None:
    stream = await bus.open_subscription(_scope("team"))
    await bus.publish(_event("team", event_id="early"))
    event = await asyncio.wait_for(stream.__anext__(), timeout=5.0)
    assert event.event_id == "early"
    await stream.aclose()
