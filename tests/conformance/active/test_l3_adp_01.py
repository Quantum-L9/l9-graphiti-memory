# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_01.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-01 (P0): registration must not take over a live foreign lease.

D2: the store mints and verifies leases. ``register_lease`` mints the lease;
the compatibility ``register`` accepts a caller-proposed lease id only while no
different live lease holds the instance. Runs on every ActiveStore adapter.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.errors import LeaseExpiredError, LeaseHeldError
from l9_graphite_memory.active.models import AgentIdentity, AgentLease, LeaseGrant
from tests.conformance.active.conftest import FakeClock


def _identity() -> AgentIdentity:
    return AgentIdentity(
        agent_id="agent-a",
        instance_id="instance-1",
        role="researcher",
        principal_id="principal-a",
        memory_group_ids=("project:conformance",),
    )


def _lease(clock: FakeClock, lease_id: str, ttl: int = 30) -> AgentLease:
    now = clock()
    return AgentLease(
        lease_id=lease_id,
        agent_id="agent-a",
        instance_id="instance-1",
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
        heartbeat_interval_seconds=10,
    )


@pytest.mark.asyncio
async def test_register_refuses_a_live_foreign_lease(store, clock) -> None:
    holder = _lease(clock, "lease-holder")
    await store.register(_identity(), holder)

    with pytest.raises(LeaseHeldError):
        await store.register(_identity(), _lease(clock, "lease-intruder"))

    # The holder keeps its registration: its lease still renews, and the
    # intruder's does not.
    clock.advance(5)
    renewed = await store.renew(holder)
    assert renewed.heartbeat_at == clock()
    with pytest.raises(LeaseExpiredError):
        await store.renew(_lease(clock, "lease-intruder"))


@pytest.mark.asyncio
async def test_register_under_the_held_lease_id_is_allowed(store, clock) -> None:
    lease = _lease(clock, "lease-holder")
    await store.register(_identity(), lease)
    again = await store.register(_identity(), lease)
    assert again.identity.instance_id == "instance-1"
    await store.renew(lease)


@pytest.mark.asyncio
async def test_register_succeeds_once_the_foreign_lease_has_lapsed(store, clock) -> None:
    await store.register(_identity(), _lease(clock, "lease-old", ttl=10))
    clock.advance(11)
    fresh = _lease(clock, "lease-new")
    await store.register(_identity(), fresh)
    await store.renew(fresh)


@pytest.mark.asyncio
async def test_register_lease_mints_the_lease(store, clock) -> None:
    grant = await store.register_lease(
        _identity(), lease_ttl_seconds=30, heartbeat_interval_seconds=10
    )
    assert isinstance(grant, LeaseGrant)
    assert grant.lease.agent_id == "agent-a"
    assert grant.lease.instance_id == "instance-1"
    assert grant.lease.issued_at == clock()
    assert grant.lease.expires_at == clock() + timedelta(seconds=30)
    assert grant.lease.heartbeat_interval_seconds == 10
    assert grant.presence.identity == _identity()
    clock.advance(5)
    await store.renew(grant.lease)

    with pytest.raises(LeaseHeldError):
        await store.register_lease(_identity(), lease_ttl_seconds=30, heartbeat_interval_seconds=10)


@pytest.mark.asyncio
async def test_minted_lease_ids_are_unique(store, clock) -> None:
    first = await store.register_lease(
        _identity(), lease_ttl_seconds=10, heartbeat_interval_seconds=5
    )
    clock.advance(11)
    second = await store.register_lease(
        _identity(), lease_ttl_seconds=10, heartbeat_interval_seconds=5
    )
    assert first.lease.lease_id != second.lease.lease_id
    with pytest.raises(LeaseExpiredError):
        await store.renew(first.lease)
