# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_reuse_attribution.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""Reuse attribution dimensions (ADR-110, MEM-I5).

A reuse event may carry five optional evidence references: retrieval, delivery,
influence, action and benefit. Each is kept verbatim under one ``attribution``
metadata key; an absent one stays absent. Benefit cannot be established by the
reusing principal: the service cannot verify that a ``benefit_ref`` names
another actor, so it is kept as ``benefit_ref_unverified`` and never as an
established ``benefit_ref``. Driven through ``GeneratedDataService.record_reuse``
over a real ``MemoryService`` and in-process store.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemoryRecord,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.contracts.generated_data import (
    REUSE_ATTRIBUTION_FIELDS,
    MemoryReuseEvent,
    MemoryReuseStatus,
)
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.generated_data import (
    UNVERIFIED_BENEFIT_KEY,
    GeneratedDataService,
)

NAMESPACE = "repo-a"
TENANT = "tenant-a"
PRINCIPAL = MemoryPrincipal(
    principal_id="reusing-agent",
    tenant_id=TENANT,
    agent_id="claude-code",
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)
REFS = {
    "retrieval_ref": "memory-search-receipt:3f1c",
    "delivery_ref": "context-pack:cp-77",
    "influence_ref": "agent-note:used-the-rollback-runbook",
    "action_ref": "https://github.com/Quantum-L9/example/pull/12",
    "benefit_ref": "audit-verdict:independent-auditor-001",
}


@pytest.fixture
def service() -> MemoryService:
    memory = MemoryService(InMemoryRecordStore(), NullProjection())
    memory.initialize()
    return memory


def _source_record(service: MemoryService) -> UUID:
    receipt = service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            content="the rollback runbook restores the previous release",
            provenance=Provenance(source="attribution-test"),
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED and receipt.record_id is not None
    return receipt.record_id


def _record_reuse(
    service: MemoryService, event_id: str, **attribution: str
) -> tuple[Any, MemoryRecord]:
    record_id = _source_record(service)
    payload: dict[str, Any] = {
        "event_id": event_id,
        "record_id": str(record_id),
        "outcome": "accelerated_execution",
        "body": {"note": "kept as before"},
        **attribution,
    }
    receipt = GeneratedDataService(service).record_reuse(PRINCIPAL, payload)
    assert receipt.status is MemoryReuseStatus.RECORDED
    stored = [
        record
        for record in service.store.list_records(TENANT, NAMESPACE)
        if record.metadata.get("reuse_event_id") == event_id
    ]
    assert len(stored) == 1
    return receipt, stored[0]


def test_the_five_dimensions_are_the_adr_110_fields() -> None:
    assert REUSE_ATTRIBUTION_FIELDS == (
        "retrieval_ref",
        "delivery_ref",
        "influence_ref",
        "action_ref",
        "benefit_ref",
    )


@pytest.mark.parametrize("field", ["retrieval_ref", "delivery_ref", "influence_ref", "action_ref"])
def test_each_field_round_trips_into_stored_metadata(service: MemoryService, field: str) -> None:
    _, record = _record_reuse(service, f"rt-{field}", **{field: REFS[field]})
    assert record.metadata["attribution"] == {field: REFS[field]}


def test_all_fields_round_trip_together_with_benefit_unverified(service: MemoryService) -> None:
    _, record = _record_reuse(service, "rt-all", **REFS)
    attribution = record.metadata["attribution"]
    for field in ("retrieval_ref", "delivery_ref", "influence_ref", "action_ref"):
        assert attribution[field] == REFS[field]
    assert attribution[UNVERIFIED_BENEFIT_KEY] == REFS["benefit_ref"]
    assert "benefit_ref" not in attribution


def test_absent_fields_stay_absent_and_are_not_defaulted(service: MemoryService) -> None:
    _, record = _record_reuse(service, "rt-none")
    assert "attribution" not in record.metadata
    # The pre-ADR-110 metadata is unchanged.
    assert record.metadata["outcome"] == "accelerated_execution"
    assert record.metadata["body"] == {"note": "kept as before"}


def test_a_reuse_with_only_retrieval_ref_is_accepted(service: MemoryService) -> None:
    receipt, record = _record_reuse(service, "rt-retrieval", retrieval_ref=REFS["retrieval_ref"])
    assert receipt.status is MemoryReuseStatus.RECORDED
    assert record.metadata["attribution"] == {"retrieval_ref": REFS["retrieval_ref"]}
    for field in ("delivery_ref", "influence_ref", "action_ref", "benefit_ref"):
        assert field not in record.metadata["attribution"]


def test_a_self_asserted_benefit_is_never_recorded_as_established(service: MemoryService) -> None:
    _, record = _record_reuse(
        service, "rt-self-benefit", benefit_ref=f"self-assessment:{PRINCIPAL.principal_id}"
    )
    attribution = record.metadata["attribution"]
    assert "benefit_ref" not in attribution
    assert attribution == {UNVERIFIED_BENEFIT_KEY: f"self-assessment:{PRINCIPAL.principal_id}"}


def test_existing_callers_without_attribution_still_validate() -> None:
    event = MemoryReuseEvent.model_validate(
        {
            "event_id": "legacy-1",
            "record_id": "00000000-0000-0000-0000-000000000001",
            "outcome": "accelerated_execution",
            "body": {},
            # Cursor-Governance's finalize_outcome extras still pass (extra="allow").
            "consumer": {"repository": "Quantum-L9/Cursor-Governance"},
            "evidence": {"verifier": "ci"},
        }
    )
    assert event.attribution() == {}


@pytest.mark.parametrize("field", REUSE_ATTRIBUTION_FIELDS)
def test_an_empty_reference_is_refused_not_stored_as_established(field: str) -> None:
    with pytest.raises(ValidationError):
        MemoryReuseEvent.model_validate(
            {
                "event_id": "e",
                "record_id": "00000000-0000-0000-0000-000000000001",
                "outcome": "accelerated_execution",
                field: "",
            }
        )
