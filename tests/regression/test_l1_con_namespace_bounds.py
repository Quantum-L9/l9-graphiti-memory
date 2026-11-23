"""CTO-A1-01: one namespace bound across requests, records, links and receipts."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

from l9_graphite_memory.contracts import (
    GraphCutoverReceipt,
    LegacyProjectionReleaseReceipt,
    MemoryRecord,
    MemoryWriteRequest,
    ProjectionLink,
    ProjectionRebuildReceipt,
    ProjectionRetirementReceipt,
    Provenance,
)
from l9_graphite_memory.contracts.enums import MemoryClass

#: The one namespace bound (``contracts.identity.NAMESPACE_MAX_LENGTH``).
NAMESPACE_MAX_LENGTH = 300

NAMESPACED_MODELS: tuple[type[BaseModel], ...] = (
    MemoryWriteRequest,
    MemoryRecord,
    ProjectionLink,
    ProjectionRetirementReceipt,
    ProjectionRebuildReceipt,
    GraphCutoverReceipt,
    LegacyProjectionReleaseReceipt,
)


def _bound(model: type[BaseModel]) -> int:
    for item in model.model_fields["namespace"].metadata:
        value = getattr(item, "max_length", None)
        if value is not None:
            return int(value)
    raise AssertionError(f"{model.__name__}.namespace has no max_length")


def test_every_namespaced_contract_shares_one_bound() -> None:
    from l9_graphite_memory.contracts import identity as limits

    assert limits.NAMESPACE_MAX_LENGTH == NAMESPACE_MAX_LENGTH
    assert {model.__name__: _bound(model) for model in NAMESPACED_MODELS} == {
        model.__name__: NAMESPACE_MAX_LENGTH for model in NAMESPACED_MODELS
    }


def _request(namespace: str) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=namespace, content="bounded", provenance=Provenance(source="test")
    )


def _record(namespace: str) -> MemoryRecord:
    return MemoryRecord(
        tenant_id="tenant-a",
        namespace=namespace,
        memory_class=MemoryClass.OBSERVATION,
        content="bounded",
        provenance=Provenance(source="test"),
        normalized_digest="a" * 64,
        original_digest="a" * 64,
        idempotency_key="k",
        created_by="tenant-a:tester",
    )


def _link(namespace: str) -> ProjectionLink:
    return ProjectionLink(
        record_id=uuid4(), namespace=namespace, projection_name="graphiti", locator="loc"
    )


BUILDERS: dict[str, Any] = {
    "request": _request,
    "record": _record,
    "projection_link": _link,
}


@pytest.mark.parametrize("builder", sorted(BUILDERS))
@pytest.mark.parametrize("length", [253, 254, 255, 256, 300])
def test_namespace_within_bound_is_accepted(builder: str, length: int) -> None:
    namespace = "n" * length
    assert BUILDERS[builder](namespace).namespace == namespace


@pytest.mark.parametrize("builder", sorted(BUILDERS))
def test_namespace_over_bound_is_rejected(builder: str) -> None:
    with pytest.raises(ValidationError):
        BUILDERS[builder]("n" * (NAMESPACE_MAX_LENGTH + 1))


def test_a_record_namespace_always_fits_its_projection_link() -> None:
    namespace = "n" * NAMESPACE_MAX_LENGTH
    record = _record(namespace)
    link = ProjectionLink(
        record_id=record.record_id,
        namespace=record.namespace,
        projection_name="graphiti",
        locator="loc",
    )
    assert ProjectionLink.model_validate_json(link.model_dump_json()) == link
