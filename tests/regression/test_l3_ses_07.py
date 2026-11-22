"""SES-07 regression: an unexpected heartbeat failure never kills supervision silently.

Before the fix any failure other than `ActiveMemoryUnavailableError` ended
the heartbeat loop for good: the session sat in DEGRADED rejecting writes,
renewed nothing, and told the consumer nothing beyond a polled exception.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

import l9_graphite_memory.active.client as client_module
from l9_graphite_memory.active import (
    ActiveSessionFailedError,
    ActiveSessionSignal,
    ActiveSessionSignalKind,
)
from l9_graphite_memory.active.client import ActiveAgentClient
from l9_graphite_memory.active.deployment import ActiveDeployment, DeploymentEnvironment
from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.inmemory import InMemoryActiveStore, InMemoryAwarenessBus
from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState
from l9_graphite_memory.active.models import AgentLease, AgentPresence, AgentStatus

_DEPLOYMENT = ActiveDeployment(
    deployment_id="ses-07",
    trust_domain="regression",
    environment=DeploymentEnvironment.TEST,
)


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


class _FlakyRenewStore(InMemoryActiveStore):
    """Raises an untyped error from `renew` the first ``failures`` times."""

    def __init__(self, failures: int) -> None:
        super().__init__(_DEPLOYMENT, clock=_clock)
        self.failures = failures
        self.renews = 0

    async def renew(self, lease: AgentLease) -> AgentPresence:
        self.renews += 1
        if self.renews <= self.failures:
            raise RuntimeError(f"unexpected renew failure #{self.renews}")
        return await super().renew(lease)


def _client(store: InMemoryActiveStore) -> ActiveAgentClient:
    return ActiveAgentClient(
        store=store,
        bus=InMemoryAwarenessBus(_DEPLOYMENT),
        deployment_id=_DEPLOYMENT.deployment_id,
        clock=_clock,
        heartbeat_interval_seconds=1,
        heartbeat_failure_threshold=3,
        resync_backoff_seconds=0,
    )


_REAL_SLEEP = asyncio.sleep


@pytest.fixture(autouse=True)
def _instant_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the 1 s heartbeat interval as a bare event-loop turn."""

    async def instant(delay: float, *args: object, **kwargs: object) -> None:
        await _REAL_SLEEP(0)

    monkeypatch.setattr(client_module.asyncio, "sleep", instant)


async def _until(predicate, *, turns: int = 500) -> None:
    for _ in range(turns):
        if predicate():
            return
        await _REAL_SLEEP(0)
    raise AssertionError("condition not reached")


async def test_a_transient_unexpected_failure_restarts_the_heartbeat() -> None:
    store = _FlakyRenewStore(failures=1)
    async with _client(store).open_session(
        agent_id="agent-ses-07", role="worker", principal_id="p"
    ) as session:
        await _until(lambda: store.renews >= 3)
        await _until(lambda: session.state is ActiveAgentSessionState.ACTIVE)
        kinds = [s.kind for s in session.signals()]
        assert kinds == [ActiveSessionSignalKind.HEARTBEAT_RESTARTED]
        assert isinstance(session.background_exception(), RuntimeError)
        context = await session.replace_context(objective="o", status=AgentStatus.ACTIVE)
        assert context.version == 1


async def test_failures_past_the_bound_move_the_session_to_failed_with_a_typed_signal() -> None:
    store = _FlakyRenewStore(failures=10_000)
    observed: list[ActiveSessionSignal] = []
    async with _client(store).open_session(
        agent_id="agent-ses-07", role="worker", principal_id="p"
    ) as session:
        session.add_signal_listener(observed.append)
        await _until(lambda: session.state is ActiveAgentSessionState.FAILED)
        failure = session.background_exception()
        assert isinstance(failure, ActiveSessionFailedError)
        assert isinstance(failure, ActiveMemoryUnavailableError)
        assert isinstance(failure.__cause__, RuntimeError)
        assert [s.kind for s in observed][-1] is ActiveSessionSignalKind.FAILED
        assert observed[-1].error is failure
        with pytest.raises(ActiveMemoryUnavailableError):
            await session.replace_context(objective="o", status=AgentStatus.ACTIVE)
        renews_at_failure = store.renews
        for _ in range(50):
            await _REAL_SLEEP(0)
        assert store.renews == renews_at_failure
    assert session.state is ActiveAgentSessionState.CLOSED
