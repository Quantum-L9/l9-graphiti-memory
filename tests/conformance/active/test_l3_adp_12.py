# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_12.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-12: Redis clients carry bounded timeouts; the bus never times out idle reads."""

from __future__ import annotations

from typing import Any

import pytest

from l9_graphite_memory.active import redis_adapters
from l9_graphite_memory.active.deployment import ActiveDeployment


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def from_url(self, url: str, **kwargs: Any) -> object:
        self.calls.append(kwargs)
        return object()


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    rec = _Recorder()
    import redis.asyncio

    monkeypatch.setattr(redis.asyncio, "from_url", rec.from_url)
    return rec


def test_store_client_has_connect_and_socket_timeouts(
    recorder, deployment: ActiveDeployment
) -> None:
    redis_adapters.RedisActiveStore("redis://localhost:6379/0", deployment)
    (kwargs,) = recorder.calls
    assert kwargs["socket_connect_timeout"] > 0
    assert kwargs["socket_timeout"] > 0


def test_bus_client_has_connect_timeout_and_health_check_but_no_read_timeout(
    recorder, deployment: ActiveDeployment
) -> None:
    redis_adapters.RedisAwarenessBus("redis://localhost:6379/0", deployment)
    (kwargs,) = recorder.calls
    assert kwargs["socket_connect_timeout"] > 0
    assert kwargs["health_check_interval"] > 0
    assert kwargs.get("socket_timeout") is None
