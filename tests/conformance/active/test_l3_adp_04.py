# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_04.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-04 (P3): an identifier with a trailing newline is invalid.

``re.match`` with a ``$``-anchored pattern accepts one trailing newline.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.active.deployment import DeploymentIdentityError
from l9_graphite_memory.active.models import AgentIdentity

_VALID = {
    "agent_id": "agent-a",
    "instance_id": "instance-1",
    "role": "researcher",
    "principal_id": "principal-a",
}


@pytest.mark.parametrize("field", sorted(_VALID))
def test_trailing_newline_identifier_is_rejected(field: str) -> None:
    values = {**_VALID, field: _VALID[field] + "\n"}
    with pytest.raises(DeploymentIdentityError):
        AgentIdentity(**values)


def test_plain_identifier_is_still_accepted() -> None:
    AgentIdentity(**_VALID)
