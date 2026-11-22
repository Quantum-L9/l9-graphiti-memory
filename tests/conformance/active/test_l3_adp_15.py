# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_15.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-15: every active-memory failure is an ActiveMemoryError, old bases kept."""

from __future__ import annotations

import pytest

from l9_graphite_memory.active.credentials import (
    AmbiguousCredentialSourceError,
    CredentialResolutionError,
)
from l9_graphite_memory.active.deployment import DeploymentIdentityError
from l9_graphite_memory.active.errors import (
    ActiveMemoryError,
    InvalidCursorError,
    InvalidLimitError,
    LeaseExpiredError,
    LeaseMismatchError,
)
from l9_graphite_memory.active.lifecycle import LifecycleTransitionError
from l9_graphite_memory.active.models import AgentScope


@pytest.mark.parametrize(
    "error",
    [
        DeploymentIdentityError,
        LifecycleTransitionError,
        CredentialResolutionError,
        AmbiguousCredentialSourceError,
        InvalidCursorError,
        InvalidLimitError,
    ],
)
def test_value_errors_are_active_memory_errors(error: type[Exception]) -> None:
    assert issubclass(error, ActiveMemoryError)
    assert issubclass(error, ValueError)


def test_lease_mismatch_is_a_lease_expired_error() -> None:
    assert issubclass(LeaseMismatchError, LeaseExpiredError)


@pytest.mark.asyncio
async def test_store_raises_the_typed_errors(store, clock) -> None:
    from datetime import timedelta

    from l9_graphite_memory.active.models import AgentIdentity, AgentLease

    scope = AgentScope("conformance-test")
    with pytest.raises(InvalidLimitError):
        await store.list_active(scope, None, 0)
    with pytest.raises(InvalidCursorError):
        await store.list_active(scope, "not-a-cursor", 1)
    identity = AgentIdentity("agent-a", "instance-1", "researcher", "principal-a")
    now = clock()
    held = AgentLease("lease-1", "agent-a", "instance-1", now, now + timedelta(seconds=30), 10)
    await store.register(identity, held)
    other = AgentLease("lease-2", "agent-a", "instance-1", now, now + timedelta(seconds=30), 10)
    with pytest.raises(LeaseMismatchError):
        await store.renew(other)
