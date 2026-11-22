# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_14.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-14: the disabled (null) store reports unavailability on reads too.

Its docstring promises that every operation raises
ActiveMemoryUnavailableError so callers degrade predictably rather than
silently succeeding with fabricated (empty) state.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.active.errors import ActiveMemoryUnavailableError
from l9_graphite_memory.active.models import AgentScope
from l9_graphite_memory.active.null_adapters import NullActiveStore


@pytest.mark.asyncio
async def test_null_reads_raise() -> None:
    store = NullActiveStore()
    with pytest.raises(ActiveMemoryUnavailableError):
        await store.get_context("agent-a", "instance-1")
    with pytest.raises(ActiveMemoryUnavailableError):
        await store.get_presence("agent-a", "instance-1")
    with pytest.raises(ActiveMemoryUnavailableError):
        await store.list_active(AgentScope("conformance-test"), None, 10)
