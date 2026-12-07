# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_learning_loop_capture.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-06

"""M1 learning-loop capture maps every lifecycle boundary onto an existing type.

Each boundary (verified discovery, rejected approach, reusable audit finding,
successful intervention with applicability, outcome evidence refs, handoff
discovery, reuse observation) is captured as a governed generated-data
candidate whose ``primary_class`` is a key of ``CANDIDATE_CLASS_MAP``. No new
type or class is introduced, no transcript is captured, and ``record_reuse``
remains refused for a hook principal (ADR-108).
"""

from __future__ import annotations

from typing import Any

import pytest

from l9_graphite_memory.authz.hook_principal import (
    HOOK_FORBIDDEN_OPERATIONS,
    HOOK_OPERATION_TOOLS,
    HookPrincipalRegistry,
    enforce_hook_envelope,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.contracts.generated_data import (
    CANDIDATE_CLASS_MAP,
    GovernedMemoryCandidate,
    MemoryCandidateIngestionStatus,
    memory_class_for,
)
from l9_graphite_memory.errors import AuthorizationError, ConfigurationError
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.generated_data import GeneratedDataService

SHA = "0123456789abcdef0123456789abcdef01234567"

#: One example capture per M1 lifecycle boundary: boundary -> (slug, type, statement).
#: Every type is an existing ``CANDIDATE_CLASS_MAP`` key; the stored class is the
#: class the contract maps that type to.
LIFECYCLE_CAPTURES: dict[str, tuple[str, str, str]] = {
    "verified discovery": (
        "verified-discovery",
        "repository_fact",
        (
            "The canonical durable write boundary of l9-graphiti-memory is "
            "MemoryService.write; no adapter writes the record store directly."
        ),
    ),
    "rejected approach": (
        "rejected-approach",
        "rejected_approach",
        (
            "A parallel generated-data store for learning-loop capture was rejected; "
            "capture goes through MemoryService.write only."
        ),
    ),
    "reusable audit finding": (
        "reusable-audit-finding",
        "dependency_finding",
        (
            "Audit finding: generated-data verifier scripts may import PyYAML only as a "
            "development dependency, never as a runtime dependency of the memory service."
        ),
    ),
    "successful intervention with applicability": (
        "successful-intervention",
        "context_requirement",
        (
            "Apply the rollback-first recovery procedure only when a generated-data "
            "admission wrote to the canonical store; do not apply it to projection-only failures."
        ),
    ),
    "outcome evidence refs": (
        "outcome-evidence-refs",
        "artifact_lineage",
        (
            "The 3.4.5 admission receipt is the outcome evidence for source revision "
            "e278403 and the G34-D live suite result."
        ),
    ),
    "handoff discovery": (
        "handoff-discovery",
        "session_continuation",
        (
            "Handoff discovery: continue the M1 learning-loop capture from the "
            "CANDIDATE_CLASS_MAP lifecycle-boundary mapping in this campaign."
        ),
    ),
    "reuse observation": (
        "reuse-observation",
        "dependency_finding",
        (
            "Reusing the M-H1 candidate-class mapping across tasks prevented a "
            "re-derivation error and reduced discovery time."
        ),
    ),
}


def _candidate(primary_class: str, statement: str, *, slug: str) -> dict[str, Any]:
    """A governed candidate admitted by the existing generated-data contract."""
    knowledge: dict[str, Any] = {
        "primary_class": primary_class,
        "statement": statement,
        "confidence": 0.9,
        "invalidation_conditions": [
            {"condition_type": "repository_state_changed", "selector": SHA}
        ],
    }
    if primary_class == "session_continuation":
        # The handoff is a structured producer-owned capsule, never a transcript
        # (ADR-082): payload_schema and structured_payload travel together.
        knowledge["payload_schema"] = "cursor.continuation/v2"
        knowledge["structured_payload"] = {
            "next_step": "continue from the M1 lifecycle-boundary mapping",
            "carry": {"boundaries": sorted(LIFECYCLE_CAPTURES)},
        }
    return {
        "schema_version": "1.0.0",
        "kind": "MemoryCandidate",
        "candidate_id": f"m1:{slug}",
        "source": {
            "repository": "Quantum-L9/l9-graphiti-memory",
            "sha": SHA,
            "visibility": "namespace_local",
            "namespace": "repo-a",
        },
        "knowledge": knowledge,
        "governance": {
            "authority_class": "advisory",
            "route": "memory",
            "promotion_decision": "promote",
            "may_override_repository_state": False,
            "may_override_canonical_authority": False,
        },
        "provenance": {"producer": "m1-learning-loop", "source_agent_id": "tester"},
    }


def test_every_lifecycle_boundary_uses_only_supported_candidate_types() -> None:
    for boundary, (_slug, primary_class, _statement) in LIFECYCLE_CAPTURES.items():
        assert primary_class in CANDIDATE_CLASS_MAP, boundary


@pytest.mark.parametrize("boundary", sorted(LIFECYCLE_CAPTURES))
def test_each_lifecycle_candidate_satisfies_the_generated_data_contract(
    boundary: str,
) -> None:
    _slug, primary_class, statement = LIFECYCLE_CAPTURES[boundary]
    model = GovernedMemoryCandidate.model_validate(_candidate(primary_class, statement, slug=_slug))
    assert memory_class_for(model.knowledge.primary_class) is CANDIDATE_CLASS_MAP[primary_class]


@pytest.mark.parametrize("boundary", sorted(LIFECYCLE_CAPTURES))
def test_each_lifecycle_candidate_is_admitted(
    memory_service: MemoryService, principal: MemoryPrincipal, boundary: str
) -> None:
    _slug, primary_class, statement = LIFECYCLE_CAPTURES[boundary]
    result = GeneratedDataService(memory_service).ingest_governed_candidate(
        principal, _candidate(primary_class, statement, slug=_slug)
    )
    assert result.status is MemoryCandidateIngestionStatus.ADMITTED, result.reason
    record = memory_service.store.get_record_for_tenant(principal.tenant_id, result.record_id)
    assert record is not None
    assert record.memory_class is CANDIDATE_CLASS_MAP[primary_class]


# --- record_reuse stays refused for a hook principal (no privilege change) -------

HOOK_CLIENT_ID = "m1-learning-hook"


def _hook_binding(**overrides: Any) -> dict[str, Any]:
    binding: dict[str, Any] = {
        "surface": "claude-code",
        "operations": ["write", "ingest_candidate", "close", "search"],
        "record_classes": ["observation", "decision", "meta", "semantic"],
        "max_records": 1,
        "max_bytes": 4096,
        "provenance_required": True,
        "read_namespaces": ["repo-a"],
        "write_namespaces": ["repo-a"],
    }
    binding.update(overrides)
    return binding


def _hook_settings() -> MemorySettings:
    return MemorySettings(
        local_tenant_id="l9",
        local_organization_id="quantum-l9",
        local_workspace_id="l9-workspace",
    )


def _hook_registry(binding: dict[str, Any] | None = None) -> HookPrincipalRegistry:
    return HookPrincipalRegistry(_hook_settings(), {HOOK_CLIENT_ID: binding or _hook_binding()})


def test_record_reuse_is_forbidden_for_a_hook_principal_binding() -> None:
    with pytest.raises(ConfigurationError, match="may never perform") as caught:
        _hook_registry(_hook_binding(operations=["write", "record_reuse"]))
    assert HOOK_CLIENT_ID not in str(caught.value)


def test_record_reuse_is_forbidden_and_not_a_hook_tool() -> None:
    assert "record_reuse" in HOOK_FORBIDDEN_OPERATIONS
    assert "record_reuse" not in HOOK_OPERATION_TOOLS


def test_a_hook_principal_cannot_call_the_record_reuse_tool() -> None:
    principal = _hook_registry().principal_for(HOOK_CLIENT_ID)
    with pytest.raises(AuthorizationError, match="not bound to call"):
        enforce_hook_envelope(principal, "memory.record_reuse", {"event": {}})
