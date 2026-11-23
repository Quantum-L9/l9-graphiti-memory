# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sec_procedural_synthesis_scope.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""Procedural synthesis reads only source records in the caller's own scope.

Regression for CTO-A3-01: synthesis used to read every caller-supplied source
record id with an unscoped store lookup, so records of another tenant, or of a
namespace the caller had not named, could be copied into a candidate written
to the caller's namespace. Each out-of-scope id must be refused before its
content is read, named in the report, and never counted toward support.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.curation.procedural import (
    PatternProceduralSynthesizer,
    ProceduralSynthesisReport,
    ProceduralSynthesisWorker,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.services import MemoryService

FOREIGN_MARKER = "foreignmarker"
CALLER_NAMESPACE = "repo-a"


@pytest.fixture(params=["memory_service", "sqlite_service"])
def service(request: pytest.FixtureRequest) -> MemoryService:
    return request.getfixturevalue(request.param)


@pytest.fixture
def tenant_b() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="other-tenant-writer",
        tenant_id="tenant-b",
        read_namespaces=("other-b",),
        write_namespaces=("other-b",),
        promote_namespaces=("other-b",),
    )


def _write_sources(
    service: MemoryService,
    principal: MemoryPrincipal,
    namespace: str,
    *,
    condition: str,
    action: str,
    count: int,
    key: str,
) -> tuple[UUID, ...]:
    ids: list[UUID] = []
    for index in range(count):
        receipt = service.write(
            principal,
            MemoryWriteRequest(
                namespace=namespace,
                content=f"When {condition}, {action}",
                provenance=Provenance(source="test", source_id=f"{key}-{index}"),
                tags=("success",),
                metadata={
                    "outcome": "success",
                    "procedure_condition": condition,
                    "procedure_action": action,
                },
                idempotency_key=f"{key}-{index}",
            ),
        )
        assert receipt.record_id is not None
        ids.append(receipt.record_id)
    return tuple(ids)


def _foreign_sources(service: MemoryService, tenant_b: MemoryPrincipal) -> tuple[UUID, ...]:
    return _write_sources(
        service,
        tenant_b,
        "other-b",
        condition=f"the {FOREIGN_MARKER} job runs",
        action=f"apply the {FOREIGN_MARKER} procedure",
        count=3,
        key="foreign",
    )


def _run(
    service: MemoryService,
    principal: MemoryPrincipal,
    source_ids: tuple[UUID, ...],
) -> ProceduralSynthesisReport:
    return ProceduralSynthesisWorker(service, PatternProceduralSynthesizer(service.store)).run(
        principal, namespace=CALLER_NAMESPACE, source_record_ids=source_ids
    )


def _foreign_content_visible(service: MemoryService, principal: MemoryPrincipal) -> bool:
    receipt = service.search(
        principal,
        MemorySearchRequest(namespaces=(CALLER_NAMESPACE,), query=FOREIGN_MARKER),
    )
    return any(FOREIGN_MARKER in hit.record.content for hit in receipt.hits)


def test_cross_tenant_sources_are_refused(
    service: MemoryService, principal: MemoryPrincipal, tenant_b: MemoryPrincipal
) -> None:
    foreign = _foreign_sources(service, tenant_b)

    report = _run(service, principal, foreign)

    assert report.candidate_count == 0
    assert report.write_receipts == ()
    assert report.refused_source_record_ids == foreign
    assert report.in_scope_source_record_count == 0
    assert not _foreign_content_visible(service, principal)


def test_same_tenant_other_namespace_sources_are_refused(
    service: MemoryService,
    principal: MemoryPrincipal,
    admin_principal: MemoryPrincipal,
) -> None:
    # Same tenant, a namespace the caller did not name: still out of scope.
    other_namespace = _write_sources(
        service,
        admin_principal,
        "repo-other",
        condition=f"the {FOREIGN_MARKER} job runs",
        action=f"apply the {FOREIGN_MARKER} procedure",
        count=3,
        key="other-namespace",
    )

    report = _run(service, principal, other_namespace)

    assert report.candidate_count == 0
    assert report.refused_source_record_ids == other_namespace
    assert not _foreign_content_visible(service, principal)


def test_unknown_source_ids_are_refused_like_out_of_scope_ids(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    unknown = (uuid4(),)

    report = _run(service, principal, unknown)

    assert report.refused_source_record_ids == unknown
    assert report.candidate_count == 0


def test_mixed_list_counts_only_in_scope_sources_toward_support(
    service: MemoryService, principal: MemoryPrincipal, tenant_b: MemoryPrincipal
) -> None:
    foreign = _foreign_sources(service, tenant_b)
    # Two in-scope sources plus foreign ones carrying the same pattern: the
    # foreign ids must not lift support to the minimum of three.
    own_two = _write_sources(
        service,
        principal,
        CALLER_NAMESPACE,
        condition=f"the {FOREIGN_MARKER} job runs",
        action=f"apply the {FOREIGN_MARKER} procedure",
        count=2,
        key="own-two",
    )

    below = _run(service, principal, own_two + foreign)

    assert below.candidate_count == 0
    assert below.refused_source_record_ids == foreign
    assert below.in_scope_source_record_count == 2

    own_three = _write_sources(
        service,
        principal,
        CALLER_NAMESPACE,
        condition="validation fails",
        action="stop the release",
        count=3,
        key="own-three",
    )

    report = _run(service, principal, foreign + own_three)

    assert report.candidate_count == 1
    assert report.refused_source_record_ids == foreign
    assert report.candidates[0].source_record_ids == own_three
    candidate = service.get(principal, report.write_receipts[0].record_id)
    assert candidate is not None
    assert candidate.references == own_three
    assert FOREIGN_MARKER not in candidate.content


def test_mcp_synthesize_procedures_refuses_out_of_scope_sources(
    service: MemoryService, principal: MemoryPrincipal, tenant_b: MemoryPrincipal
) -> None:
    foreign = _foreign_sources(service, tenant_b)
    app = MCPToolApplication(service)

    report = app.call(
        principal,
        "memory.synthesize_procedures",
        {
            "namespace": CALLER_NAMESPACE,
            "source_record_ids": [str(item) for item in foreign],
        },
    )

    assert isinstance(report, ProceduralSynthesisReport)
    assert report.candidate_count == 0
    assert report.refused_source_record_ids == foreign
    assert not _foreign_content_visible(service, principal)


def test_worker_requires_read_on_the_target_namespace(service: MemoryService) -> None:
    write_only = MemoryPrincipal(
        principal_id="write-only",
        tenant_id="tenant-a",
        write_namespaces=(CALLER_NAMESPACE,),
    )
    with pytest.raises(AuthorizationError):
        _run(service, write_only, (uuid4(),))
