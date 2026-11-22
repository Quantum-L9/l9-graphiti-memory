"""SES-01 regression: the session registers under the lease the store mints.

Before the fix the client built its own `AgentLease` (lease id, issue time
and expiry from its own clock) and handed it to `ActiveStore.register`. The
store is the lease authority (ADR-067 amendment, ADP-01, operator decision
D2), so the session must call `register_lease` and hold exactly the lease
the store returned.
"""

from __future__ import annotations

from datetime import datetime, timezone

from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.models import AgentIdentity, AgentLease, AgentPresence

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-01",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


class _RecordingStore(InMemoryActiveStore):
    def __init__(self) -> None:
        super().__init__(_DEPLOYMENT, clock=_clock)
        self.minted: list[AgentLease] = []
        self.caller_leases: list[AgentLease] = []

    async def register(self, identity: AgentIdentity, lease: AgentLease) -> AgentPresence:
        self.caller_leases.append(lease)
        return await super().register(identity, lease)

    async def register_lease(self, identity: AgentIdentity, **kwargs: int):  # type: ignore[no-untyped-def]
        grant = await super().register_lease(identity, **kwargs)  # type: ignore[misc]
        self.minted.append(grant.lease)
        return grant


async def test_the_session_holds_the_lease_the_store_minted() -> None:
    store = _RecordingStore()
    client = ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=3600,
        lease_ttl_seconds=45,
    )
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        assert store.caller_leases == [], "the client minted its own lease"
        assert len(store.minted) == 1
        minted = store.minted[0]
        assert session._lease == minted
        assert minted.instance_id == session.instance_id
        assert (minted.expires_at - minted.issued_at).total_seconds() == 45
        assert minted.heartbeat_interval_seconds == 3600
