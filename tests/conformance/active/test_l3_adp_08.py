# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_08.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-08: renewal keeps the context alive; a context outlives no presence."""

from __future__ import annotations

from datetime import timedelta

import pytest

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
async def test_renew_extends_the_context(store, clock) -> None:
    identity = _identity()
    lease = _lease(clock, identity)
    await store.register(identity, lease)
    await store.put_context(lease, None, _draft())
    for _ in range(4):  # 80 s in total, past the 60 s context TTL
        clock.advance(20)
        await store.renew(lease)
    context = await store.get_context("agent-a", "instance-1")
    assert context is not None and context.draft.objective == "x"


@pytest.mark.asyncio
async def test_context_is_not_read_once_presence_is_gone(store, clock) -> None:
    identity = _identity()
    lease = _lease(clock, identity)
    await store.register(identity, lease)
    await store.put_context(lease, None, _draft())
    clock.advance(31)  # presence lapsed, context (60 s) not yet
    assert await store.get_presence("agent-a", "instance-1") is None
    assert await store.get_context("agent-a", "instance-1") is None
