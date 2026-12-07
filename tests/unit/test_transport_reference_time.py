# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_transport_reference_time.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-06

"""``add_memory`` forwards ``reference_time`` from canonical valid time.

The pinned MCP server's ``add_memory`` (v0.30.2) declares an optional
``reference_time`` (the ISO-8601 time when the described events occurred).
``HttpMcpTransport.write()`` forwards a timezone-aware ``datetime`` as its
isoformat string, refuses a naive datetime or any other type before any tool
call, and never synthesizes a write-time default: a write with no event time
sends exactly the five required arguments. The canonical bi-temporal
``valid_from`` reaches the wire through the projection adapter as
``reference_time``, not as a raw ``valid_from`` keyword, which stays refused.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from l9_graphite_memory.adapters.graphiti_projection import GraphitiProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryRecord,
    Provenance,
    TemporalCoordinates,
)
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.projections.render import RenderedProjection
from l9_graphite_memory.transport import HttpMcpTransport

# The pinned add_memory declares these five required arguments plus the optional
# reference_time.
ADD_MEMORY_ARGUMENTS = {"name", "episode_body", "source", "source_description", "group_id"}


class FakeHttpTransport(HttpMcpTransport):
    def __init__(self) -> None:
        super().__init__(url="https://graphiti.example")
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self) -> list[str]:
        return ["add_memory", "search_memory_facts", "search_nodes", "delete_episode"]

    def call_tool(self, name: str, arguments: dict | None = None):
        self.calls.append((name, arguments or {}))
        return {"episode_uuid": f"episode-{len(self.calls)}"}


def _record(valid_from: datetime) -> MemoryRecord:
    return MemoryRecord(
        tenant_id="tenant-a",
        namespace="repo-a",
        memory_class=MemoryClass.DECISION,
        content="reference time must ride the wire.",
        provenance=Provenance(source="unit-test"),
        evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),),
        normalized_digest="a" * 64,
        original_digest="b" * 64,
        idempotency_key="k",
        created_by="test",
        tags=("reference-time",),
        temporal=TemporalCoordinates(valid_from=valid_from),
    )


def test_write_without_reference_time_sends_the_five_required_arguments() -> None:
    """No asserted event time means no reference_time at all on the wire.

    The transport must not substitute the wall clock: a write-time default
    smuggled in as ``reference_time`` would corrupt the provider's temporal
    model, so a write without one sends exactly the five required arguments.
    """
    transport = FakeHttpTransport()
    transport.write("{}", "repo-a")
    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert set(arguments) == ADD_MEMORY_ARGUMENTS


def test_write_never_maps_valid_from_to_reference_time() -> None:
    """``valid_from`` is a canonical bi-temporal coordinate, never a wire argument.

    It stays inside the episode body (``graphiti_projection._projection_payload``)
    and reaches the wire as ``reference_time`` only through the projection
    adapter. A caller passing it directly is refused before any tool call.
    """
    transport = FakeHttpTransport()
    with pytest.raises(ProjectionError, match="valid_from"):
        transport.write("{}", "repo-a", valid_from="2026-12-06T00:00:00Z")
    assert transport.calls == []


def test_write_forwards_tz_aware_reference_time_as_isoformat() -> None:
    """A timezone-aware reference_time is forwarded as its isoformat string."""
    transport = FakeHttpTransport()
    reference_time = datetime(2026, 12, 6, 0, 0, 0, tzinfo=timezone.utc)
    transport.write("{}", "repo-a", reference_time=reference_time)
    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert arguments["reference_time"] == reference_time.isoformat()
    assert set(arguments) == ADD_MEMORY_ARGUMENTS | {"reference_time"}


def test_write_refuses_naive_reference_time_before_any_tool_call() -> None:
    """A naive datetime has no offset to assert, so it is refused."""
    transport = FakeHttpTransport()
    reference_time = datetime(2026, 12, 6, 0, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)
    with pytest.raises(ProjectionError, match="reference_time"):
        transport.write("{}", "repo-a", reference_time=reference_time)
    assert transport.calls == []


def test_write_refuses_string_reference_time_before_any_tool_call() -> None:
    """A string is not a coordinate the transport may guess at."""
    transport = FakeHttpTransport()
    with pytest.raises(ProjectionError, match="reference_time"):
        transport.write("{}", "repo-a", reference_time="2026-12-06T00:00:00Z")
    assert transport.calls == []


def test_project_sends_reference_time_from_valid_from() -> None:
    """Legacy scalar delivery forwards temporal.valid_from as reference_time."""
    valid_from = datetime(2026, 12, 6, 0, 0, 0, tzinfo=timezone.utc)
    record = _record(valid_from)
    transport = FakeHttpTransport()
    adapter = GraphitiProjection(transport)

    adapter.project(record)

    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert arguments["reference_time"] == record.temporal.valid_from.isoformat()


def test_project_rendered_sends_reference_time_from_valid_from() -> None:
    """Manifest delivery forwards temporal.valid_from as reference_time."""
    valid_from = datetime(2026, 12, 6, 0, 0, 0, tzinfo=timezone.utc)
    record = _record(valid_from)
    rendered = RenderedProjection(
        template="facts-v8",
        template_digest="a" * 64,
        normalized_text="rendered text",
        metadata={},
        content_digest="b" * 64,
        embedding_cache_key=None,
    )
    transport = FakeHttpTransport()
    adapter = GraphitiProjection(transport)

    adapter.project_rendered(record, rendered)

    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert arguments["reference_time"] == record.temporal.valid_from.isoformat()
