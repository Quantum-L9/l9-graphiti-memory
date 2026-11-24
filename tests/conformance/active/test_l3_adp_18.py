# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_18.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-18: a context re-encoded by Lua cjson still reads back as tuples.

cjson encodes an empty Lua table as ``{}`` and rounds floats to 14 significant
digits. The CAS script and the renew script both decode and re-encode the
stored context; the reader must keep returning ``()`` for empty sequences.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from l9_graphite_memory.active.models import (
    ActiveContextDraft,
    ActiveObservation,
    AgentIdentity,
    AgentLease,
    AgentStatus,
)


@pytest.mark.asyncio
async def test_empty_sequences_survive_a_round_trip_and_a_renewal(store, clock) -> None:
    identity = AgentIdentity("agent-a", "instance-1", "researcher", "principal-a")
    now = clock()
    lease = AgentLease("lease-1", "agent-a", "instance-1", now, now + timedelta(seconds=300), 10)
    await store.register(identity, lease)
    observation = ActiveObservation(
        observation_id="obs-1",
        kind="finding",
        summary="s",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        confidence=0.123456789,
    )
    draft = ActiveContextDraft(
        objective=None, status=AgentStatus.ACTIVE, observations=(observation,)
    )
    await store.put_context(lease, None, draft)
    clock.advance(10)
    await store.renew(lease)  # the renew script re-encodes the stored context
    context = await store.get_context("agent-a", "instance-1")
    assert context is not None
    assert context.draft.working_on == ()
    assert context.draft.blockers == ()
    assert context.draft.graph_references == ()
    assert context.draft.observations[0].confidence == pytest.approx(0.123456789)
