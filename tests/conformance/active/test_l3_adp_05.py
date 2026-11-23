# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_05.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-05: a missing lease record does not keep the previous incarnation.

The lease key can lapse before presence and the index do. Unregister of that
instance still removes the presence, because a missing lease is not a different
holder. The call stays idempotent and never raises. Runs on every ActiveStore
adapter, using each adapter's own lease removal to reach the "presence alive,
no lease stored" state the Redis TTLs produce.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.inmemory import InMemoryActiveStore
from l9_graphite_memory.active.models import AgentIdentity, AgentLease


def _identity() -> AgentIdentity:
    return AgentIdentity(
        agent_id="agent-a",
        instance_id="instance-1",
        role="researcher",
        principal_id="principal-a",
    )


async def _drop_stored_lease(store) -> None:
    if isinstance(store, InMemoryActiveStore):
        store._leases.pop(("agent-a", "instance-1"))
        return
    await store._live_client.unlink(store._lease_key("agent-a", "instance-1"))


@pytest.mark.asyncio
async def test_unregister_with_no_stored_lease_removes_the_previous_presence(store, clock) -> None:
    now = clock()
    lease = AgentLease(
        lease_id="lease-1",
        agent_id="agent-a",
        instance_id="instance-1",
        issued_at=now,
        expires_at=now + timedelta(seconds=30),
        heartbeat_interval_seconds=10,
    )
    await store.register(_identity(), lease)
    await _drop_stored_lease(store)

    await store.unregister(lease)
    await store.unregister(lease)

    assert await store.get_presence("agent-a", "instance-1") is None
