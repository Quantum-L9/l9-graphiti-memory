# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_xl_03.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-23

"""L3-XL-03: active-memory TTLs must outlive the heartbeat that refreshes them.

``MemorySettings`` already refused a lease TTL that did not exceed the
heartbeat interval. It accepted a presence TTL at or below the heartbeat
interval, so every session would drop out of presence between two
heartbeats, and a context TTL shorter than the presence TTL, so a session
could stay present after its context had expired.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from l9_graphite_memory.config.models import MemorySettings

_REDIS = {
    "active_memory_backend": "redis",
    "active_deployment_id": "fleet-a",
    "active_trust_domain": "org",
    "active_redis_url_env": "L9_TEST_REDIS_URL",
}


def test_defaults_are_accepted() -> None:
    settings = MemorySettings(**_REDIS)

    assert settings.active_context_ttl_seconds == 60
    assert settings.active_presence_ttl_seconds == 30
    assert settings.active_heartbeat_interval_seconds == 10


@pytest.mark.parametrize("presence_ttl", [5, 10])
def test_presence_ttl_must_exceed_heartbeat_interval(presence_ttl: int) -> None:
    with pytest.raises(
        ValidationError,
        match="active_presence_ttl_seconds must exceed active_heartbeat_interval_seconds",
    ):
        MemorySettings(
            **_REDIS,
            active_heartbeat_interval_seconds=10,
            active_presence_ttl_seconds=presence_ttl,
        )


def test_presence_ttl_above_heartbeat_interval_is_accepted() -> None:
    settings = MemorySettings(
        **_REDIS,
        active_heartbeat_interval_seconds=10,
        active_presence_ttl_seconds=11,
    )

    assert settings.active_presence_ttl_seconds == 11


def test_context_ttl_must_not_be_shorter_than_presence_ttl() -> None:
    with pytest.raises(
        ValidationError,
        match="active_context_ttl_seconds must be at least active_presence_ttl_seconds",
    ):
        MemorySettings(
            **_REDIS,
            active_presence_ttl_seconds=30,
            active_context_ttl_seconds=29,
        )


def test_context_ttl_equal_to_presence_ttl_is_accepted() -> None:
    settings = MemorySettings(
        **_REDIS,
        active_presence_ttl_seconds=30,
        active_context_ttl_seconds=30,
    )

    assert settings.active_context_ttl_seconds == 30


def test_ttls_are_not_checked_when_active_memory_is_off() -> None:
    settings = MemorySettings(
        active_heartbeat_interval_seconds=10,
        active_presence_ttl_seconds=5,
        active_context_ttl_seconds=1,
    )

    assert settings.active_memory_backend != "redis"
