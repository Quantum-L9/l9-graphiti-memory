# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_22.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-22: a transparent reconnect yields a catch-up marker, never silence.

redis-py re-subscribes on its own after a dropped connection; events published
in the gap are lost. The bus must say so (ports.py AwarenessBus.subscribe).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.models import (
    AgentEvent,
    AgentEventType,
    AgentScope,
    AgentSubscription,
    is_catch_up_marker,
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


@pytest.fixture
async def retrying_bus(deployment):
    import redis.asyncio as redis
    from redis.asyncio.retry import Retry
    from redis.backoff import NoBackoff

    from tests.conformance.active.conftest import ConformanceRedisAwarenessBus, redis_test_url

    client = redis.from_url(redis_test_url(), decode_responses=True, retry=Retry(NoBackoff(), 3))
    bus = ConformanceRedisAwarenessBus(
        redis_test_url(),
        deployment,
        channel_prefix=f"l9gm:conformance:{uuid.uuid4().hex}",
        client=client,
    )
    try:
        yield bus
    finally:
        await bus.close()


async def _drop_subscribers(bus) -> None:
    import redis.asyncio as redis

    from tests.conformance.active.conftest import redis_test_url

    killer = redis.from_url(redis_test_url(), decode_responses=True)
    try:
        await killer.execute_command("CLIENT", "KILL", "TYPE", "pubsub")
    finally:
        await killer.aclose()


@pytest.mark.asyncio
async def test_transparent_reconnect_yields_a_catch_up_marker(retrying_bus) -> None:
    stream = await retrying_bus.open_subscription(_scope("team"))
    await retrying_bus.publish(_event("team", event_id="before"))
    first = await asyncio.wait_for(stream.__anext__(), timeout=5.0)
    assert first.event_id == "before"
    await _drop_subscribers(retrying_bus)
    marker = await asyncio.wait_for(stream.__anext__(), timeout=10.0)
    assert is_catch_up_marker(marker)
    assert marker.deployment_id == "conformance-test"
    assert marker.group_id == "team"
    await retrying_bus.publish(_event("team", event_id="after"))
    after = await asyncio.wait_for(stream.__anext__(), timeout=5.0)
    assert after.event_id == "after"
    await stream.aclose()


@pytest.mark.asyncio
async def test_a_drop_without_reconnect_raises_the_typed_error(redis_bus) -> None:
    stream = await redis_bus.open_subscription(_scope("team"))
    pending = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.05)
    await _drop_subscribers(redis_bus)
    with pytest.raises(ActiveMemoryUnavailableError):
        await asyncio.wait_for(pending, timeout=10.0)
