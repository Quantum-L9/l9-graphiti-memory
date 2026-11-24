# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_27.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-24

"""ADP-27: a presence record never outlives its lease.

When the presence TTL exceeded the lease TTL, a lapsed incarnation stayed in
``list_active`` until the presence TTL ran out, and nothing could clear it:
``unregister`` deletes only on a matching stored lease (ADP-05). Presence is
now bounded by its lease on register, ``register_lease`` and renew, on every
adapter. The store fixture uses presence_ttl 30 s; these leases are shorter.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.models import AgentIdentity, AgentLease, AgentScope
from tests.conformance.active.conftest import FakeClock


def _identity() -> AgentIdentity:
    return AgentIdentity(
        agent_id="agent-a",
        instance_id="instance-1",
        role="researcher",
        principal_id="principal-a",
    )


def _lease(clock: FakeClock, ttl: int) -> AgentLease:
    now = clock()
    return AgentLease(
        lease_id="lease-1",
        agent_id="agent-a",
        instance_id="instance-1",
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
        heartbeat_interval_seconds=1,
    )


async def _listed(store) -> list[str]:
    page = await store.list_active(AgentScope(deployment_id="conformance-test"), None, 10)
    return [p.identity.instance_id for p in page.items]


@pytest.mark.asyncio
async def test_register_bounds_presence_to_a_shorter_lease(store, clock) -> None:
    presence = await store.register(_identity(), _lease(clock, ttl=2))
    assert presence.expires_at == clock() + timedelta(seconds=2)
    clock.advance(3)  # lease lapsed, presence TTL (30 s) not yet
    assert await store.get_presence("agent-a", "instance-1") is None
    assert await _listed(store) == []


@pytest.mark.asyncio
async def test_register_lease_bounds_presence_to_the_minted_lease(store, clock) -> None:
    grant = await store.register_lease(
        _identity(), lease_ttl_seconds=2, heartbeat_interval_seconds=1
    )
    assert grant.presence.expires_at == grant.lease.expires_at
    clock.advance(3)
    assert await _listed(store) == []


@pytest.mark.asyncio
async def test_renew_bounds_presence_to_the_renewed_lease(store, clock) -> None:
    lease = _lease(clock, ttl=10)
    await store.register(_identity(), lease)
    clock.advance(5)
    renewed = await store.renew(lease)
    assert renewed.expires_at == clock() + timedelta(seconds=10)
    clock.advance(11)  # the renewed lease lapsed; presence TTL (30 s) would not have
    assert await _listed(store) == []


@pytest.mark.asyncio
async def test_a_longer_lease_keeps_the_presence_ttl(store, clock) -> None:
    lease = _lease(clock, ttl=300)
    presence = await store.register(_identity(), lease)
    assert presence.expires_at == clock() + timedelta(seconds=30)
    clock.advance(5)
    renewed = await store.renew(lease)
    assert renewed.expires_at == clock() + timedelta(seconds=30)
    assert await _listed(store) == ["instance-1"]
