# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_10.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-10: paging is stable while heartbeats re-score the index.

Redis used to page by offset over a sorted set scored by expiry, so a renewal
between two page reads moved members across the page boundary and an agent was
listed twice or never. Pages now resume strictly after the cursor's instance.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentScope,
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
async def test_renewals_between_pages_neither_skip_nor_repeat(store, clock) -> None:
    leases = {}
    for n in range(6):
        identity = _identity(agent_id=f"agent-{n}")
        leases[n] = _lease(clock, identity, lease_id=f"l-{n}")
        await store.register(identity, leases[n])
    scope = AgentScope(deployment_id="conformance-test")
    seen = []
    cursor = None
    while True:
        page = await store.list_active(scope, cursor, 2)
        seen.extend(p.identity.agent_id for p in page.items)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
        clock.advance(1)
        for n in (0, 1, 2):  # the early members now expire last
            await store.renew(leases[n])
    assert seen == [f"agent-{n}" for n in range(6)]


@pytest.mark.asyncio
async def test_a_filtered_page_is_full(store, clock) -> None:
    for n in range(6):
        identity = _identity(agent_id=f"agent-{n}", role="writer" if n % 2 else "reader")
        await store.register(identity, _lease(clock, identity, lease_id=f"l-{n}"))
    page = await store.list_active(
        AgentScope(deployment_id="conformance-test", role="writer"), None, 2
    )
    assert [p.identity.agent_id for p in page.items] == ["agent-1", "agent-3"]
    assert page.next_cursor is not None
