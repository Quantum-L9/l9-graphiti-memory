# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_11.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-11: MemorySDK binds its principal once.

Red on 16491ab: ``MemorySDK.principal`` was a plain attribute, so any caller
could rebind the SDK to another principal after construction.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.sdk import MemorySDK


def test_principal_is_read_only() -> None:
    bound = MemoryPrincipal(principal_id="p-1", tenant_id="t-1", agent_id="cursor")
    sdk = MemorySDK(service=object(), principal=bound)  # type: ignore[arg-type]
    assert sdk.principal is bound
    with pytest.raises(AttributeError):
        sdk.principal = MemoryPrincipal(principal_id="p-2", tenant_id="t-1")  # type: ignore[misc]
    assert sdk.principal is bound
