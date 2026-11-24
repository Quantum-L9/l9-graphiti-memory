# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/external_runtime/test_concurrent_heartbeat.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-11-17

"""External-runtime regression: concurrent heartbeats must not race re-registration.

The supervised heartbeat loop and any other caller of `_heartbeat_once()`
(the live outage suites drive it directly while the loop runs at a one
second interval) can both observe the same expired lease. Without
serialization both entered `_reregister()`: the first moved the session to
RE_REGISTERING and suspended on the store, and the second then attempted
the illegal RE_REGISTERING -> RE_REGISTERING transition. That is the
intermittent `full-capability-live` failure.

The store is gated so the first heartbeat is provably suspended inside
re-registration before the second one starts; no sleeps or timing.
"""

from __future__ import annotations

import asyncio

import pytest

from l9_graphite_memory.active.lifecycle import ActiveAgentSessionState


@pytest.mark.asyncio
async def test_two_concurrent_heartbeats_on_an_expired_lease_re_register_once(
    client, active_store, clock, monkeypatch
) -> None:
    async with client.open_session(agent_id="worker", role="r", principal_id="p") as session:
        # Stop the supervised loop from adding a third, unscheduled caller.
        await session._cancel_heartbeat_task()
        first_instance = session.instance_id

        entered = asyncio.Event()
        release = asyncio.Event()
        unregister = active_store.unregister
        register_calls = 0
        # The session registers under a store-minted lease (operator decision
        # D2, ADR-067 amendment), so re-registration is counted on
        # `register_lease`; the caller-lease `register` is no longer called.
        register_lease = active_store.register_lease

        async def gated_unregister(lease):
            entered.set()
            await release.wait()
            return await unregister(lease)

        async def counting_register_lease(identity, **kwargs):
            nonlocal register_calls
            register_calls += 1
            return await register_lease(identity, **kwargs)

        monkeypatch.setattr(active_store, "unregister", gated_unregister)
        monkeypatch.setattr(active_store, "register_lease", counting_register_lease)

        clock.advance(4)  # exceeds lease_ttl_seconds=3: renew raises LeaseExpiredError
        first = asyncio.ensure_future(session._heartbeat_once())
        await entered.wait()
        assert session.state is ActiveAgentSessionState.RE_REGISTERING

        second = asyncio.ensure_future(session._heartbeat_once())
        # Let the second heartbeat run as far as it can while the first is
        # suspended inside re-registration.
        for _ in range(10):
            await asyncio.sleep(0)
        release.set()
        results = await asyncio.gather(first, second, return_exceptions=True)

        assert results == [None, None]
        assert register_calls == 1
        assert session.state is ActiveAgentSessionState.ACTIVE
        assert session.instance_id != first_instance
        assert session.background_exception() is None
        assert await active_store.get_presence("worker", first_instance) is None
        assert await active_store.get_presence("worker", session.instance_id) is not None
