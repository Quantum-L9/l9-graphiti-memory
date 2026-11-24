# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_02.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-02 (P1): lease authorization happens inside the atomic write.

The Redis adapter used to check the lease with one round trip and write with
others, so a concurrent unregister or re-registration landing in between was
overwritten: renew resurrected an unregistered agent, and put_context wrote
under a lease that no longer held the instance. Each lifecycle operation is now
one Lua script. These cases interleave a competing operation between the
adapter's read of the presence record and its write; the in-memory reference
adapter serializes the same operations under its lock.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import timedelta
from typing import Any

import pytest

from l9_graphite_memory.active.deployment import ActiveDeployment
from l9_graphite_memory.active.errors import LeaseExpiredError
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentStatus,
)
from tests.conformance.active.conftest import (
    ConformanceRedisActiveStore,
    FakeClock,
    redis_test_url,
)


class _InterleavingClient:
    """Forwards to the real client; runs `action` once, right after a presence read."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.action: Callable[[], Awaitable[None]] | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def get(self, key: str) -> Any:
        value = await self._inner.get(key)
        if key.endswith(":presence") and self.action is not None:
            action, self.action = self.action, None
            await action()
        return value


@pytest.fixture
async def redis_store(
    deployment: ActiveDeployment, clock: FakeClock
) -> AsyncIterator[ConformanceRedisActiveStore]:
    store = ConformanceRedisActiveStore(
        redis_test_url(),
        deployment,
        clock=clock,
        key_prefix=f"l9gm:conformance:{uuid.uuid4().hex}",
        context_ttl_seconds=60,
        presence_ttl_seconds=30,
    )
    try:
        yield store
    finally:
        await store.purge()
        await store.close()


def _identity() -> AgentIdentity:
    return AgentIdentity(
        agent_id="agent-a",
        instance_id="instance-1",
        role="researcher",
        principal_id="principal-a",
        memory_group_ids=("project:conformance",),
    )


def _lease(clock: FakeClock, lease_id: str) -> AgentLease:
    now = clock()
    return AgentLease(
        lease_id=lease_id,
        agent_id="agent-a",
        instance_id="instance-1",
        issued_at=now,
        expires_at=now + timedelta(seconds=30),
        heartbeat_interval_seconds=10,
    )


def _draft() -> ActiveContextDraft:
    return ActiveContextDraft(objective="race", status=AgentStatus.ACTIVE)


@pytest.mark.asyncio
async def test_renew_does_not_resurrect_a_concurrently_unregistered_agent(
    redis_store: ConformanceRedisActiveStore, clock: FakeClock
) -> None:
    lease = _lease(clock, "lease-1")
    await redis_store.register(_identity(), lease)
    live = redis_store._live_client
    racer = _InterleavingClient(live)
    redis_store._r = racer

    async def unregister() -> None:
        redis_store._r = live
        await redis_store.unregister(lease)
        redis_store._r = racer

    racer.action = unregister
    with pytest.raises(LeaseExpiredError):
        await redis_store.renew(lease)
    redis_store._r = live
    assert await redis_store.get_presence("agent-a", "instance-1") is None
    assert await live.get(redis_store._lease_key("agent-a", "instance-1")) is None


@pytest.mark.asyncio
async def test_put_context_refuses_a_lease_replaced_mid_operation(
    redis_store: ConformanceRedisActiveStore, clock: FakeClock
) -> None:
    old = _lease(clock, "lease-old")
    await redis_store.register(_identity(), old)
    live = redis_store._live_client
    racer = _InterleavingClient(live)
    redis_store._r = racer

    async def replace_registration() -> None:
        redis_store._r = live
        await redis_store.unregister(old)
        await redis_store.register(_identity(), _lease(clock, "lease-new"))
        redis_store._r = racer

    racer.action = replace_registration
    with pytest.raises(LeaseExpiredError):
        await redis_store.put_context(old, None, _draft())
    redis_store._r = live
    assert await redis_store.get_context("agent-a", "instance-1") is None


@pytest.mark.asyncio
async def test_put_context_refuses_a_foreign_lease_on_every_adapter(store, clock) -> None:
    await store.register(_identity(), _lease(clock, "lease-holder"))
    with pytest.raises(LeaseExpiredError):
        await store.put_context(_lease(clock, "lease-other"), None, _draft())
    assert await store.get_context("agent-a", "instance-1") is None


@pytest.mark.asyncio
async def test_put_context_refuses_a_lapsed_lease_on_every_adapter(store, clock) -> None:
    lease = AgentLease(
        lease_id="lease-short",
        agent_id="agent-a",
        instance_id="instance-1",
        issued_at=clock(),
        expires_at=clock() + timedelta(seconds=5),
        heartbeat_interval_seconds=1,
    )
    await store.register(_identity(), lease)
    clock.advance(6)
    with pytest.raises(LeaseExpiredError):
        await store.put_context(lease, None, _draft())


@pytest.mark.asyncio
async def test_unregister_after_unregister_is_idempotent(store, clock) -> None:
    lease = _lease(clock, "lease-1")
    await store.register(_identity(), lease)
    await store.unregister(lease)
    await store.unregister(lease)
    assert await store.get_presence("agent-a", "instance-1") is None
