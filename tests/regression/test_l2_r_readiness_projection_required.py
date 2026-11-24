"""R-01: /readyz honours each projection target's ``required`` flag (operator D3).

An active Graphiti target declared ``required: false`` that is down keeps the
process ready: the projection family reports ``healthy=false`` and the outbox
backlog, events queue, and search runs canonical-only and says so in its
receipt. A target declared ``required: true`` keeps the not-ready behaviour.
Legacy scalar mode follows ``settings.projection_required``.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullGraphIntelligence
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
)
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.projections.compiler import compile_projection
from l9_graphite_memory.projections.manifest import parse_projection_manifest_data
from l9_graphite_memory.projections.runtime import ProjectionRuntime
from l9_graphite_memory.runtime import MemoryRuntime, build_graph_service
from l9_graphite_memory.services import MemoryService
from tests.unit.test_projection_runtime import GRAPHITI, ZEP, StubAdapter, with_modes


class DownGraphiti(StubAdapter):
    """An active Graphiti target whose provider is unreachable."""

    def __init__(self) -> None:
        super().__init__("graphiti", healthy=False)

    def project_rendered(self, record: Any, rendered: Any) -> dict[str, Any]:
        raise ProjectionError("graphiti unreachable")

    def search_strategy(self, strategy, query, namespaces, *, limit, tenant_id):
        raise ProjectionError("graphiti unreachable")


def _manifest(*, graphiti_required: bool) -> ProjectionRuntime:
    data = deepcopy(with_modes("active", "shadow", status="active"))
    data["spec"]["providers"][0]["required"] = graphiti_required
    compiled = compile_projection(parse_projection_manifest_data(data))
    return ProjectionRuntime.from_compiled(
        compiled, {GRAPHITI: DownGraphiti(), ZEP: StubAdapter("zep", healthy=True)}
    )


def _runtime(projections: ProjectionRuntime) -> MemoryRuntime:
    from tests.unit.test_active_memory_runtime import _binding

    settings = MemorySettings()
    service = MemoryService(InMemoryRecordStore(), projections)
    service.initialize()
    graph = NullGraphIntelligence()
    return MemoryRuntime(
        settings=settings,
        service=service,
        graph_intelligence=graph,
        graph_service=build_graph_service(settings, service, graph),
        active_memory=_binding(),
    )


def _principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="agent",
        tenant_id="tenant-a",
        read_namespaces=("shared",),
        write_namespaces=("shared",),
        maintain_namespaces=("shared",),
    )


def test_l2_r_optional_active_target_outage_keeps_readyz_ready() -> None:
    runtime = _runtime(_manifest(graphiti_required=False))
    runtime.service.write(
        _principal(),
        MemoryWriteRequest(
            namespace="shared",
            content="falcon depends on osprey",
            provenance=Provenance(source="l2-r"),
        ),
    )

    report = asyncio.run(runtime.readiness())
    projection = report.family("projection")
    assert report.ready is True
    assert report.status is OperationStatus.PARTIAL
    assert projection.selected is True and projection.required is False
    assert projection.healthy is False and projection.ready is True
    assert "projection is unhealthy" in report.degraded_reasons
    assert projection.detail["outbox_backlog"] >= 1  # events queue for the target
    assert projection.detail["required_targets"] == []

    receipt = runtime.service.search(_principal(), MemorySearchRequest(query="falcon"))
    assert [hit.record.content for hit in receipt.hits] == ["falcon depends on osprey"]
    failed = [label for label in receipt.stores_failed if label.startswith(GRAPHITI)]
    assert failed, "the receipt must say the projection did not contribute"


def test_l2_r_required_active_target_outage_keeps_readyz_not_ready() -> None:
    report = asyncio.run(_runtime(_manifest(graphiti_required=True)).readiness())
    projection = report.family("projection")
    assert report.ready is False and report.status is OperationStatus.FAILED
    assert projection.required is True and projection.ready is False
    assert projection.detail["unproven_required_targets"] == [GRAPHITI]


@pytest.mark.parametrize("required", [False, True])
def test_l2_r_legacy_scalar_follows_projection_required(required: bool) -> None:
    runtime = _runtime(ProjectionRuntime.legacy(DownGraphiti(), required=required))
    report = asyncio.run(runtime.readiness())
    projection = report.family("projection")
    assert projection.selected is True and projection.healthy is False
    assert projection.required is required
    assert report.ready is (not required)


def test_l2_r_readyz_http_status_follows_the_required_flag() -> None:
    from fastapi.testclient import TestClient

    from l9_graphite_memory.server import create_http_app

    for required, code in ((False, 200), (True, 503)):
        runtime = _runtime(_manifest(graphiti_required=required))
        runtime.settings = MemorySettings(http_auth_required=False)
        response = TestClient(create_http_app(runtime)).get("/readyz")
        assert response.status_code == code
