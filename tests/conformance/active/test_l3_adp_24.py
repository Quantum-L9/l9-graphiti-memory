# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_24.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-24: publish reports only transport failures as unavailability."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any

import pytest

from l9_graphite_memory.active import redis_adapters
from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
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


class _Client:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def publish(self, channel: str, payload: Any) -> int:
        if self.error:
            raise self.error
        return 0


def test_a_serialization_bug_is_not_masked(deployment, monkeypatch) -> None:
    bus = redis_adapters.RedisAwarenessBus("redis://unused", deployment, client=_Client())

    def broken(_value):
        raise TypeError("cannot serialise")

    monkeypatch.setattr(redis_adapters, "_dump", broken)
    with pytest.raises(TypeError):
        asyncio.run(bus.publish(_event("team")))


def test_a_transport_failure_is_unavailable(deployment) -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError

    bus = redis_adapters.RedisAwarenessBus(
        "redis://unused", deployment, client=_Client(RedisConnectionError("down"))
    )
    with pytest.raises(ActiveMemoryUnavailableError):
        asyncio.run(bus.publish(_event("team")))
