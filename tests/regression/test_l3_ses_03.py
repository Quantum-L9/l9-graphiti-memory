"""SES-03 regression: list_active drains every page up to a stated bound.

Before the fix `list_active` read one page of 100 and silently dropped
every further peer.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

import l9_graphite_memory.active.client as client_module
from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import AgentIdentity

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-03",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


async def _populate(store: InMemoryActiveStore, count: int) -> None:
    for index in range(count):
        await store.register_lease(
            AgentIdentity(
                agent_id=f"peer-{index:04d}",
                instance_id=f"i{index:04d}",
                role="r",
                principal_id="p",
            ),
            lease_ttl_seconds=60,
            heartbeat_interval_seconds=10,
        )


def _client(store: InMemoryActiveStore) -> ActiveAgentClient:
    return ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )


async def test_more_than_one_page_of_peers_is_returned_in_full() -> None:
    store = InMemoryActiveStore(_DEPLOYMENT, clock=_clock)
    await _populate(store, 250)
    async with _client(store).open_session(agent_id="me", role="r", principal_id="p") as me:
        peers = await me.list_active()
        assert len(peers) == 251
        assert len({p.identity.instance_id for p in peers}) == 251
        assert isinstance(peers, tuple)
        assert peers.truncated is False


async def test_the_bound_is_reported_as_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_module, "LIST_ACTIVE_MAX_PEERS", 120)
    store = InMemoryActiveStore(_DEPLOYMENT, clock=_clock)
    await _populate(store, 200)
    async with _client(store).open_session(agent_id="me", role="r", principal_id="p") as me:
        peers = await me.list_active()
        assert len(peers) == 120
        assert peers.truncated is True
