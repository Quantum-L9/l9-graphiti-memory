# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_16.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-16: the Redis probe reports whether it proved a credential.

``authentication`` defaults to "authenticated", so a no-auth server read as
authenticated. Per the CTO decision the value and readiness are unchanged and
the probe adds ``credential_presented``: True only when a password was sent.
"""

from __future__ import annotations

import uuid

import pytest

from l9_graphite_memory.active.redis_adapters import RedisActiveStore, RedisAwarenessBus


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("redis://localhost:6379/0", False),
        ("redis://user@localhost:6379/0", False),
        ("redis://user:secret@localhost:6379/0", True),
        ("rediss://:secret@localhost:6379/0", True),
    ],
)
@pytest.mark.asyncio
async def test_credential_presented_follows_the_url(deployment, url, expected) -> None:
    class _Client:
        async def ping(self) -> bool:
            return True

        async def publish(self, *_args) -> int:
            return 0

        def pubsub(self):
            # The bus probe also proves SUBSCRIBE (ADP-24); a refused one is
            # reported in its own field and leaves this test's subject alone.
            from redis.exceptions import NoPermissionError

            class _PubSub:
                async def subscribe(self, *_args) -> None:
                    raise NoPermissionError("probe")

                async def aclose(self) -> None:
                    return None

            return _PubSub()

    store = RedisActiveStore(url, deployment)
    assert store._credential is expected
    bus = RedisAwarenessBus(url, deployment)
    assert bus._credential is expected
    bus._r = _Client()
    health = await bus.health()
    assert health.credential_presented is expected
    assert health.authentication == "authenticated"  # unchanged by ADP-16


@pytest.mark.asyncio
async def test_live_no_auth_probe_reports_no_credential(deployment) -> None:
    from tests.conformance.active.conftest import redis_test_url

    store = RedisActiveStore(
        redis_test_url(), deployment, key_prefix=f"l9gm:conformance:{uuid.uuid4().hex}"
    )
    try:
        health = await store.health()
    finally:
        await store.close()
    assert health.connectivity == "healthy"
    from urllib.parse import urlsplit

    assert health.credential_presented is bool(urlsplit(redis_test_url()).password)
