# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_21.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-21: a malformed frame is skipped and counted; the subscription continues."""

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


@pytest.fixture
async def redis_bus(deployment):
    from tests.conformance.active.conftest import ConformanceRedisAwarenessBus, redis_test_url

    bus = ConformanceRedisAwarenessBus(
        redis_test_url(), deployment, channel_prefix=f"l9gm:conformance:{uuid.uuid4().hex}"
    )
    try:
        yield bus
    finally:
        await bus.close()


@pytest.mark.asyncio
async def test_malformed_frames_do_not_end_the_subscription(redis_bus) -> None:
    stream = await redis_bus.open_subscription(_scope("team"))
    channel = redis_bus._channel("team")
    for garbage in ("not json", '{"event_id": "x"}', '{"event_type": "bogus"}', "[]"):
        await redis_bus._live_client.publish(channel, garbage)
    await redis_bus.publish(_event("team", event_id="good-1"))
    event = await asyncio.wait_for(stream.__anext__(), timeout=5.0)
    assert event.event_id == "good-1"
    assert redis_bus.malformed_frames == 4
    await stream.aclose()
