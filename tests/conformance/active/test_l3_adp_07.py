# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_07.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-07: the in-memory and Redis adapters answer identically.

Covers reads without an instance id, the cursor format, page ordering, the
per-instance presence version and writes against an expired presence.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from l9_graphite_memory.active.errors import InvalidCursorError, LeaseExpiredError
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentIdentity,
    AgentLease,
    AgentScope,
    AgentStatus,
    decode_cursor,
    encode_cursor,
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
async def test_reads_without_instance_return_the_latest_live_instance(store, clock) -> None:
    a = _identity(instance_id="i-1")
    b = _identity(instance_id="i-2")
    la, lb = _lease(clock, a, lease_id="l-a"), _lease(clock, b, lease_id="l-b")
    await store.register(a, la)
    await store.put_context(la, None, _draft("first"))
    clock.advance(1)
    await store.register(b, lb)
    await store.put_context(lb, None, _draft("second"))
    presence = await store.get_presence("agent-a")
    context = await store.get_context("agent-a")
    assert presence is not None and presence.identity.instance_id == "i-2"
    assert context is not None and context.draft.objective == "second"
    assert await store.get_presence("agent-unknown") is None
    assert await store.get_context("agent-unknown") is None


@pytest.mark.asyncio
async def test_pages_are_ordered_and_cursors_are_shared(store, clock) -> None:
    names = [("b", "1"), ("a:b", "c"), ("a", "b:c"), ("a", "2")]
    for idx, (agent_id, instance_id) in enumerate(names):
        identity = _identity(agent_id=agent_id, instance_id=instance_id)
        await store.register(identity, _lease(clock, identity, lease_id=f"l-{idx}"))
    scope = AgentScope(deployment_id="conformance-test")
    seen = []
    cursor = None
    while True:
        page = await store.list_active(scope, cursor, 1)
        seen.extend((p.identity.agent_id, p.identity.instance_id) for p in page.items)
        if page.next_cursor is None:
            break
        assert decode_cursor(page.next_cursor) == seen[-1]
        cursor = page.next_cursor
    assert seen == sorted(names)
    assert page.next_cursor is None
    first = await store.list_active(scope, None, 2)
    assert first.next_cursor == encode_cursor(*sorted(names)[1])
    with pytest.raises(InvalidCursorError):
        await store.list_active(scope, "2", 2)


@pytest.mark.asyncio
async def test_presence_version_is_per_instance(store, clock) -> None:
    a = _identity(instance_id="i-1")
    b = _identity(instance_id="i-2")
    pa = await store.register(a, _lease(clock, a, lease_id="l-a"))
    pb = await store.register(b, _lease(clock, b, lease_id="l-b"))
    assert (pa.presence_version, pb.presence_version) == (1, 1)
    renewed = await store.renew(_lease(clock, a, lease_id="l-a"))
    assert renewed.presence_version == 2


@pytest.mark.asyncio
async def test_put_context_on_expired_presence_is_refused(store, clock) -> None:
    identity = _identity()
    lease = _lease(clock, identity, ttl=300)
    await store.register(identity, lease)
    clock.advance(31)  # presence TTL 30 s, lease still live
    with pytest.raises(LeaseExpiredError):
        await store.put_context(lease, None, _draft())
