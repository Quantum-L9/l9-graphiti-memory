# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_24_subscribe.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-24: bus health proves SUBSCRIBE, reported as ``subscribe_proven``.

Per the CTO decision the capability list stays ``["ping", "publish"]``.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from l9_graphite_memory.active.redis_adapters import RedisAwarenessBus


@pytest.mark.asyncio
async def test_live_bus_health_proves_subscribe(deployment) -> None:
    from tests.conformance.active.conftest import redis_test_url

    bus = RedisAwarenessBus(
        redis_test_url(), deployment, channel_prefix=f"l9gm:conformance:{uuid.uuid4().hex}"
    )
    try:
        health = await bus.health()
    finally:
        await bus.close()
    assert health.subscribe_proven is True
    assert list(health.capabilities) == ["ping", "publish"]


class _RefusingPubSub:
    async def subscribe(self, *_args: Any) -> None:
        from redis.exceptions import NoPermissionError

        raise NoPermissionError("No permissions to access a channel")

    async def aclose(self) -> None:
        return None


class _Client:
    async def ping(self) -> bool:
        return True

    async def publish(self, *_args: Any) -> int:
        return 0

    def pubsub(self) -> _RefusingPubSub:
        return _RefusingPubSub()


@pytest.mark.asyncio
async def test_a_refused_subscribe_is_reported(deployment) -> None:
    bus = RedisAwarenessBus("redis://unused", deployment, client=_Client())
    health = await bus.health()
    assert health.subscribe_proven is False
    assert list(health.capabilities) == ["ping", "publish"]
