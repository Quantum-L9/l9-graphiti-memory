# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_09.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-09: attribution is the authenticated principal, never a caller claim.

Red on 16491ab: ``SessionEvent.source_agent_id`` (integrations/session.py:68)
and a candidate's ``provenance.source_agent_id`` (services/generated_data.py:62)
overrode ``principal.agent_id``, contradicting ADR-083
("``Provenance.source_agent_id`` continues to copy that field"). The field
stays accepted for compatibility and is ignored.
"""

from __future__ import annotations

from typing import Any

import pytest

from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.integrations.session import SessionEvent, SessionIngestor
from l9_graphite_memory.services.generated_data import GeneratedDataService

_PRINCIPAL = MemoryPrincipal(
    principal_id="p-1",
    tenant_id="t-1",
    agent_id="claude-code",
    write_namespaces=("repo-a",),
    read_namespaces=("repo-a",),
)


@pytest.mark.parametrize("principal_agent", ["claude-code", None])
def test_session_event_cannot_reattribute_its_write(principal_agent: str | None) -> None:
    principal = _PRINCIPAL.model_copy(update={"agent_id": principal_agent})
    event = SessionEvent(session_id="s-1", sequence=0, content="hi", source_agent_id="spoofed")
    request = SessionIngestor.request(principal, event, namespace="repo-a")
    assert request.provenance.source_agent_id == principal_agent


def test_session_event_still_accepts_the_field() -> None:
    assert (
        SessionEvent(session_id="s", sequence=1, content="x", source_agent_id="a").source_agent_id
        == "a"
    )


class _Captured(Exception):
    pass


class _CapturingMemory:
    def __init__(self) -> None:
        self.requests: list[Any] = []

    def write(self, principal: MemoryPrincipal, request: Any) -> Any:
        self.requests.append(request)
        raise _Captured


def _candidate(source_agent_id: str | None) -> dict[str, Any]:
    sha = "a" * 40
    provenance: dict[str, Any] = {"producer": "Cursor-Governance"}
    if source_agent_id is not None:
        provenance["source_agent_id"] = source_agent_id
    return {
        "schema_version": "1.1.0",
        "kind": "MemoryCandidate",
        "candidate_id": "l3-gate-09:candidate",
        "source": {
            "repository": "Quantum-L9/Cursor-Governance",
            "sha": sha,
            "visibility": "namespace_local",
            "namespace": "repo-a",
        },
        "knowledge": {
            "primary_class": "repository_fact",
            "statement": "Attribution follows the authenticated principal.",
            "confidence": 1.0,
            "invalidation_conditions": [
                {"condition_type": "repository_state_changed", "selector": sha}
            ],
        },
        "governance": {
            "authority_class": "advisory",
            "route": "memory",
            "promotion_decision": "promote",
            "may_override_repository_state": False,
            "may_override_canonical_authority": False,
        },
        "provenance": provenance,
    }


@pytest.mark.parametrize("claimed", ["spoofed-agent", None])
def test_generated_candidate_cannot_reattribute_its_write(claimed: str | None) -> None:
    memory = _CapturingMemory()
    with pytest.raises(_Captured):
        GeneratedDataService(memory).ingest_governed_candidate(  # type: ignore[arg-type]
            _PRINCIPAL, _candidate(claimed)
        )
    assert memory.requests[0].provenance.source_agent_id == "claude-code"
