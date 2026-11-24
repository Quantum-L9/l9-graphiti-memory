# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_11.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-11 (P1, D1′): groups are an authorization boundary at the ports.

With the caller's authorized group set on the scope, list_active and
get_context return only agents in an authorized group or in no group, a
group filter outside the set is refused, and subscriptions drop group events
outside it. The deployment-wide listing exposes no group-private agent.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from l9_graphite_memory.active.errors import ScopeAuthorizationError
from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    AgentEvent,
    AgentEventType,
    AgentIdentity,
    AgentLease,
    AgentScope,
    AgentStatus,
    AgentSubscription,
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


async def _seed(store, clock):
    for agent_id, groups in (("pub", ()), ("mine", ("team",)), ("theirs", ("secret",))):
        identity = _identity(agent_id=agent_id, groups=groups)
        lease = _lease(clock, identity, lease_id=f"l-{agent_id}")
        await store.register(identity, lease)
        await store.put_context(lease, None, _draft(agent_id))


@pytest.mark.asyncio
async def test_listing_hides_unauthorized_groups(store, clock) -> None:
    await _seed(store, clock)
    scope = AgentScope(deployment_id="conformance-test", authorized_group_ids=frozenset({"team"}))
    page = await store.list_active(scope, None, 10)
    assert {p.identity.agent_id for p in page.items} == {"pub", "mine"}
    with pytest.raises(ScopeAuthorizationError):
        await store.list_active(
            AgentScope(
                deployment_id="conformance-test",
                group_id="secret",
                authorized_group_ids=frozenset({"team"}),
            ),
            None,
            10,
        )
    # No authorized set supplied: the pre-amendment behaviour.
    legacy = await store.list_active(AgentScope(deployment_id="conformance-test"), None, 10)
    assert {p.identity.agent_id for p in legacy.items} == {"pub", "mine", "theirs"}


@pytest.mark.asyncio
async def test_context_reads_respect_the_authorized_set(store, clock) -> None:
    await _seed(store, clock)
    allowed = frozenset({"team"})
    assert await store.get_context("theirs", "instance-1", authorized_group_ids=allowed) is None
    assert await store.get_context("theirs", authorized_group_ids=allowed) is None
    mine = await store.get_context("mine", "instance-1", authorized_group_ids=allowed)
    assert mine is not None
    assert await store.get_context("pub", "instance-1", authorized_group_ids=allowed) is not None


def _event(group_id):
    return AgentEvent(
        event_id=uuid.uuid4().hex,
        event_type=AgentEventType.AGENT_HEARTBEAT,
        agent_id="agent-x",
        instance_id="instance-1",
        role="researcher",
        deployment_id="conformance-test",
        occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        group_id=group_id,
    )


@pytest.mark.asyncio
async def test_subscription_refuses_an_unauthorized_group(bus) -> None:
    scope = AgentScope(
        deployment_id="conformance-test",
        group_id="secret",
        authorized_group_ids=frozenset({"team"}),
    )
    with pytest.raises(ScopeAuthorizationError):
        async for _ in bus.subscribe(AgentSubscription(scope=scope)):
            break


@pytest.mark.asyncio
async def test_deployment_wide_subscription_drops_unauthorized_group_events(bus) -> None:
    scope = AgentScope(deployment_id="conformance-test", authorized_group_ids=frozenset({"team"}))
    received = []

    async def consume():
        async for event in bus.subscribe(AgentSubscription(scope=scope)):
            received.append(event)
            return

    task = asyncio.ensure_future(consume())
    await asyncio.sleep(0.05)
    await bus.publish(_event("secret"))
    await bus.publish(_event(None))
    await asyncio.wait_for(task, timeout=5.0)
    assert [e.group_id for e in received] == [None]
