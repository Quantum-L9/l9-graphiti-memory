# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_03.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-03 (P1): instance keys must be injective in (agent_id, instance_id).

Identifiers may contain ':', and the Redis keys used to be the two ids joined
with ':', so ("a:b", "c") and ("a", "b:c") addressed the same presence, lease
and context. Runs on every ActiveStore adapter.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.errors import LeaseExpiredError
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentStatus,
)
from tests.conformance.active.conftest import FakeClock


def _pair(clock: FakeClock, agent_id: str, instance_id: str, lease_id: str):
    identity = AgentIdentity(
        agent_id=agent_id,
        instance_id=instance_id,
        role="researcher",
        principal_id="principal-a",
    )
    now = clock()
    lease = AgentLease(
        lease_id=lease_id,
        agent_id=agent_id,
        instance_id=instance_id,
        issued_at=now,
        expires_at=now + timedelta(seconds=30),
        heartbeat_interval_seconds=10,
    )
    return identity, lease


@pytest.mark.asyncio
async def test_colon_bearing_ids_do_not_share_state(store, clock) -> None:
    first_id, first = _pair(clock, "a:b", "c", "lease-first")
    second_id, second = _pair(clock, "a", "b:c", "lease-second")
    await store.register(first_id, first)
    # Under the ':'-joined key this was a takeover of the first registration.
    await store.register(second_id, second)

    await store.put_context(first, None, ActiveContextDraft("one", AgentStatus.ACTIVE))
    await store.put_context(second, None, ActiveContextDraft("two", AgentStatus.ACTIVE))

    first_ctx = await store.get_context("a:b", "c")
    second_ctx = await store.get_context("a", "b:c")
    assert first_ctx is not None and first_ctx.draft.objective == "one"
    assert second_ctx is not None and second_ctx.draft.objective == "two"

    await store.unregister(second)
    assert await store.get_presence("a:b", "c") is not None
    assert await store.get_presence("a", "b:c") is None
    await store.renew(first)
    with pytest.raises(LeaseExpiredError):
        await store.renew(second)
