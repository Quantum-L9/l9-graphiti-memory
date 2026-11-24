# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_09.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-09: an instance can leave STARTING through a lease-verified status update."""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.errors import LeaseExpiredError, LeaseMismatchError
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentStatus,
)
from tests.conformance.active.conftest import FakeClock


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
async def test_set_status_updates_presence(store, clock) -> None:
    identity = _identity()
    lease = _lease(clock, identity)
    registered = await store.register(identity, lease)
    assert registered.status is AgentStatus.STARTING
    updated = await store.set_status(lease, AgentStatus.ACTIVE)
    assert updated.status is AgentStatus.ACTIVE
    assert updated.presence_version == registered.presence_version + 1
    stored = await store.get_presence("agent-a", "instance-1")
    assert stored is not None and stored.status is AgentStatus.ACTIVE
    renewed = await store.renew(lease)
    assert renewed.status is AgentStatus.ACTIVE


@pytest.mark.asyncio
async def test_set_status_requires_the_lease(store, clock) -> None:
    identity = _identity()
    await store.register(identity, _lease(clock, identity))
    with pytest.raises(LeaseMismatchError):
        await store.set_status(_lease(clock, identity, lease_id="other"), AgentStatus.ACTIVE)
    with pytest.raises(LeaseExpiredError):
        await store.set_status(_lease(clock, _identity(instance_id="nobody")), AgentStatus.ACTIVE)
