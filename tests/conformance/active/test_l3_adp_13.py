# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_13.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-13: MAX_CONTEXT_BYTES bounds the whole serialized context."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from l9_graphite_memory.active.deployment import DeploymentIdentityError
from l9_graphite_memory.active.models import (
    MAX_CONTEXT_BYTES,
    MAX_OBSERVATION_BYTES,
    ActiveContextDraft,
    ActiveObservation,
    AgentStatus,
    serialized_context_bytes,
)


def _observation(n: int) -> ActiveObservation:
    return ActiveObservation(
        observation_id=f"obs-{n}",
        kind="finding",
        summary="é" * (MAX_OBSERVATION_BYTES // 2),  # 2 bytes each in UTF-8
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_an_oversized_aggregate_draft_is_refused() -> None:
    observations = tuple(
        _observation(n) for n in range(MAX_CONTEXT_BYTES // MAX_OBSERVATION_BYTES + 1)
    )
    with pytest.raises(DeploymentIdentityError):
        ActiveContextDraft(objective="big", status=AgentStatus.ACTIVE, observations=observations)


def test_working_on_counts_toward_the_bound() -> None:
    with pytest.raises(DeploymentIdentityError):
        ActiveContextDraft(
            objective=None, status=AgentStatus.ACTIVE, working_on=("x" * MAX_CONTEXT_BYTES,)
        )


def test_a_draft_within_the_bound_is_accepted() -> None:
    draft = ActiveContextDraft(objective="ok", status=AgentStatus.ACTIVE, working_on=("a",))
    assert serialized_context_bytes(draft) < MAX_CONTEXT_BYTES


@pytest.mark.asyncio
async def test_adapters_refuse_an_oversized_draft_built_around_validation(store, clock) -> None:
    from datetime import timedelta

    from l9_graphite_memory.active.models import AgentIdentity, AgentLease

    identity = AgentIdentity("agent-a", "instance-1", "researcher", "principal-a")
    now = clock()
    lease = AgentLease("lease-1", "agent-a", "instance-1", now, now + timedelta(seconds=30), 10)
    await store.register(identity, lease)
    small = ActiveContextDraft(objective="ok", status=AgentStatus.ACTIVE)
    oversized = replace(small, objective=None)
    object.__setattr__(oversized, "working_on", ("x" * MAX_CONTEXT_BYTES,))
    with pytest.raises(DeploymentIdentityError):
        await store.put_context(lease, None, oversized)
    assert await store.get_context("agent-a", "instance-1") is None
