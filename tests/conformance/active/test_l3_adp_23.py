# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_23.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-23: closing or losing the bus wakes running subscribers with a typed error."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError, SubscriptionClosedError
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


async def _next_after(bus, action):
    stream = await bus.open_subscription(_scope("team"))
    pending = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.05)
    await action()
    return await asyncio.wait_for(pending, timeout=5.0)


@pytest.mark.asyncio
async def test_close_wakes_a_blocked_subscriber(bus) -> None:
    with pytest.raises(SubscriptionClosedError):
        await _next_after(bus, bus.close)


@pytest.mark.asyncio
async def test_in_memory_outage_wakes_a_blocked_subscriber(deployment) -> None:
    from l9_graphite_memory.active.inmemory import InMemoryAwarenessBus

    bus = InMemoryAwarenessBus(deployment)

    async def go_down():
        bus.set_unavailable(True)

    with pytest.raises(ActiveMemoryUnavailableError):
        await _next_after(bus, go_down)
