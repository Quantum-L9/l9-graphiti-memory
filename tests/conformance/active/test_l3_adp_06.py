# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_06.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-06: the context version keeps counting after the context record is evicted.

Redis used to restart at 1 once the context key was evicted (its TTL, or
maxmemory eviction) while the in-memory reference adapter kept counting. Both
now keep one counter for the life of the registration and restart it only with
a new registration. Eviction is simulated by dropping each adapter's record.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.inmemory import InMemoryActiveStore
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentStatus,
)
from tests.conformance.active.conftest import FakeClock


async def _evict_context(store, agent_id: str, instance_id: str) -> None:
    if isinstance(store, InMemoryActiveStore):
        store._contexts.pop((agent_id, instance_id))
        return
    await store._live_client.unlink(store._context_key(agent_id, instance_id))


def _identity(agent_id="agent-a", instance_id="instance-1", groups=("team",), role="researcher"):
    return AgentIdentity(
        agent_id=agent_id,
        instance_id=instance_id,
        role=role,
        principal_id="principal-a",
        memory_group_ids=tuple(groups),
    )


def _lease(clock: FakeClock, identity: AgentIdentity, ttl: int = 300, lease_id: str = "lease-1"):
    now = clock()
    return AgentLease(
        lease_id=lease_id,
        agent_id=identity.agent_id,
        instance_id=identity.instance_id,
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
        heartbeat_interval_seconds=10,
    )


def _draft(objective="x"):
    return ActiveContextDraft(objective=objective, status=AgentStatus.ACTIVE)


@pytest.mark.asyncio
async def test_version_survives_context_expiry(store, clock) -> None:
    identity = _identity()
    lease = _lease(clock, identity)
    await store.register(identity, lease)
    first = await store.put_context(lease, None, _draft())
    assert first.version == 1
    await _evict_context(store, "agent-a", "instance-1")
    assert await store.get_context("agent-a", "instance-1") is None
    second = await store.put_context(lease, 1, _draft("again"))
    assert second.version == 2


@pytest.mark.asyncio
async def test_version_restarts_with_a_new_registration(store, clock) -> None:
    identity = _identity()
    old = _lease(clock, identity, ttl=10, lease_id="lease-old")
    await store.register(identity, old)
    await store.put_context(old, None, _draft())
    clock.advance(11)
    new = _lease(clock, identity, lease_id="lease-new")
    await store.register(identity, new)
    assert (await store.put_context(new, 0, _draft())).version == 1
