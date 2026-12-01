# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_generated_data_class_mapping.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-01

"""M-H1: a governed candidate is stored as the MemoryClass its type maps to.

``primary_class`` names a governed-candidate type. Ingest maps it through
``CANDIDATE_CLASS_MAP`` instead of forcing ``semantic``; an unknown or invalid
type is refused with a typed error and never defaulted (MEM-STATE-01 X11, X15).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from l9_graphite_memory.adapters.null_projection import NullProjection
from l9_graphite_memory.contracts import MemoryClass, MemoryPrincipal
from l9_graphite_memory.contracts.generated_data import (
    CANDIDATE_CLASS_MAP,
    SUPPORTED_CLASSES,
    UNSUPPORTED_CLASS_ERROR_TYPE,
    GovernedMemoryCandidate,
    MemoryCandidateIngestionStatus,
    UnsupportedGeneratedDataClass,
    memory_class_for,
)
from l9_graphite_memory.services.generated_data import GeneratedDataService
from l9_graphite_memory.services.memory_service import MemoryService
from tests.conftest import STORE_BACKENDS, make_store

SHA = "0123456789abcdef0123456789abcdef01234567"

EXPECTED = {
    "repository_fact": MemoryClass.SEMANTIC,
    "dependency_finding": MemoryClass.OBSERVATION,
    "implementation_surface": MemoryClass.SEMANTIC,
    "rejected_approach": MemoryClass.DECISION,
    "context_requirement": MemoryClass.CONSTRAINT,
    "artifact_lineage": MemoryClass.META,
    "session_continuation": MemoryClass.SEMANTIC,
}


def candidate(primary_class: Any, *, suffix: str = "") -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "kind": "MemoryCandidate",
        "candidate_id": f"mh1:{primary_class}{suffix}",
        "source": {
            "repository": "Quantum-L9/l9-graphiti-memory",
            "sha": SHA,
            "visibility": "namespace_local",
            "namespace": "repo-a",
        },
        "knowledge": {
            "primary_class": primary_class,
            "statement": f"governed candidate of type {primary_class}",
            "confidence": 0.9,
            "invalidation_conditions": [
                {"condition_type": "repository_state_changed", "selector": SHA}
            ],
        },
        "governance": {
            "authority_class": "advisory",
            "route": "memory",
            "promotion_decision": "promote",
            "may_override_repository_state": False,
            "may_override_canonical_authority": False,
        },
        "provenance": {"producer": "test", "source_agent_id": "tester"},
    }


def test_map_is_exact_and_total_over_supported_types() -> None:
    assert dict(CANDIDATE_CLASS_MAP) == EXPECTED
    assert set(CANDIDATE_CLASS_MAP) == SUPPORTED_CLASSES


def test_no_type_maps_to_a_consent_bound_class() -> None:
    assert not set(CANDIDATE_CLASS_MAP.values()) & {MemoryClass.IDENTITY, MemoryClass.PREFERENCE}


def test_map_is_read_only() -> None:
    with pytest.raises(TypeError):
        CANDIDATE_CLASS_MAP["repository_fact"] = MemoryClass.DECISION  # type: ignore[index]


@pytest.mark.parametrize(
    "value", ["session_daydream", "", "SEMANTIC", "semantic", "decision", None, 7]
)
def test_memory_class_for_refuses_and_never_defaults(value: Any) -> None:
    with pytest.raises(UnsupportedGeneratedDataClass) as excinfo:
        memory_class_for(value)
    assert excinfo.value.error_type == UNSUPPORTED_CLASS_ERROR_TYPE
    assert excinfo.value.primary_class == value
    assert isinstance(excinfo.value, ValueError)


@pytest.mark.parametrize("value", ["session_daydream", "decision", "Repository_Fact"])
def test_contract_refuses_unknown_type_with_typed_error(value: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        GovernedMemoryCandidate.model_validate(candidate(value))
    types = [error["type"] for error in excinfo.value.errors()]
    assert types == [UNSUPPORTED_CLASS_ERROR_TYPE]


def test_service_refuses_unknown_type_without_writing(
    memory_service: MemoryService, principal
) -> None:
    with pytest.raises(ValueError, match="session_daydream"):
        GeneratedDataService(memory_service).ingest_governed_candidate(
            principal, candidate("session_daydream")
        )
    assert memory_service.store.list_records(principal.tenant_id, "repo-a") == []


@pytest.mark.parametrize("backend", STORE_BACKENDS)
@pytest.mark.parametrize("primary_class", sorted(EXPECTED))
def test_round_trip_stores_the_mapped_class(
    backend: str, primary_class: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = MemoryService(make_store(backend, tmp_path), NullProjection())
    service.initialize()
    result = GeneratedDataService(service).ingest_governed_candidate(
        principal, candidate(primary_class)
    )
    assert result.status is MemoryCandidateIngestionStatus.ADMITTED, result.reason
    assert result.record_id is not None
    record = service.store.get_record_for_tenant(principal.tenant_id, result.record_id)
    assert record is not None
    assert record.memory_class is EXPECTED[primary_class]
    # The type stays visible beside the class: as metadata and as a tag.
    assert record.metadata["primary_class"] == primary_class
    assert primary_class in record.tags
