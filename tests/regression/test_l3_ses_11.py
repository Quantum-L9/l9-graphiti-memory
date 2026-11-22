"""SES-11 regression: backoff is wired, closes are total, health never raises, no asserts.

Before the fix ``resync_backoff_seconds`` was accepted and ignored,
`ActiveAgentClient.close` skipped the bus when the store close raised,
`ActiveMemoryBinding.health` raised on any probe failure that was not the
typed unavailability, and two state guards were ``assert`` statements that
vanish under ``python -O``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

import l9_graphite_memory.active.client as client_module
from l9_graphite_memory.active.client import ActiveAgentClient, ActiveMemoryBinding
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState
from l9_graphite_memory.active.models import AgentLease, AgentPresence, AgentStatus

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-11",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


class _ExplodingStore(InMemoryActiveStore):
    def __init__(self) -> None:
        super().__init__(_DEPLOYMENT, clock=_clock)

    async def close(self) -> None:
        raise RuntimeError("store close failed")

    async def health(self):
        raise RuntimeError("store probe crashed")


class _RecordingBus(InMemoryAwarenessBus):
    def __init__(self) -> None:
        super().__init__(_DEPLOYMENT)
        self.closed = False

    async def close(self) -> None:
        self.closed = True


async def test_client_close_closes_the_bus_when_the_store_close_raises() -> None:
    bus = _RecordingBus()
    client = ActiveAgentClient(store=_ExplodingStore(), bus=bus, deployment_id="ses-11")
    with pytest.raises(RuntimeError, match="store close failed"):
        await client.close()
    assert bus.closed is True


async def test_binding_health_reports_an_untyped_probe_failure_instead_of_raising() -> None:
    binding = ActiveMemoryBinding(
        backend="memory",
        enabled=True,
        required=False,
        deployment_id="ses-11",
        trust_domain="regression",
        environment="test",
        store=_ExplodingStore(),
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
    )
    health = await binding.health()
    assert health.healthy is False
    assert "store probe crashed" in str(health.store["error"])
    assert health.error is not None


class _OnceBrokenRenewStore(InMemoryActiveStore):
    def __init__(self) -> None:
        super().__init__(_DEPLOYMENT, clock=_clock)
        self.renews = 0

    async def renew(self, lease: AgentLease) -> AgentPresence:
        self.renews += 1
        if self.renews == 1:
            raise RuntimeError("unexpected")
        return await super().renew(lease)


async def test_resync_backoff_seconds_paces_the_heartbeat_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []
    real_sleep = asyncio.sleep

    async def recording_sleep(delay: float, *args: object, **kwargs: object) -> None:
        delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(client_module.asyncio, "sleep", recording_sleep)
    store = _OnceBrokenRenewStore()
    client = ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id="ses-11",
        clock=_clock,
        heartbeat_interval_seconds=7,
        resync_backoff_seconds=2.5,
    )
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        for _ in range(200):
            if store.renews >= 2 and session.state is ActiveAgentSessionState.ACTIVE:
                break
            await real_sleep(0)
        assert 2.5 in delays
        assert session.state is ActiveAgentSessionState.ACTIVE


async def test_state_guards_are_explicit_checks_not_asserts() -> None:
    client = ActiveAgentClient(
        store=InMemoryActiveStore(_DEPLOYMENT, clock=_clock),
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id="ses-11",
        clock=_clock,
        heartbeat_interval_seconds=3600,
    )
    async with client.open_session(agent_id="a", role="r", principal_id="p") as session:
        lease = session._lease
        session._lease = None
        try:
            with pytest.raises(ActiveMemoryUnavailableError):
                await session.replace_context(objective="o", status=AgentStatus.ACTIVE)
            with pytest.raises(ActiveMemoryUnavailableError):
                await session._heartbeat_once()
        finally:
            session._lease = lease
