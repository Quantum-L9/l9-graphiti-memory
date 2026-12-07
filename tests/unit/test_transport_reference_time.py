# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_transport_reference_time.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-06

"""Reference time stays off the ``add_memory`` wire (M3 native census).

``graphiti_core``'s ``add_episode`` accepts a ``reference_time``, but the
pinned MCP server's ``add_memory`` does not declare one
(``docs/campaigns/SCU_2026_12_MEMORY/M3_NATIVE_CENSUS.yaml``,
``reference_time_mapping``). ``HttpMcpTransport.write()`` therefore never
forwards ``reference_time``: the argument whitelist excludes it, a caller-
supplied ``reference_time`` or ``valid_from`` is refused before any tool call,
and the transport never synthesizes a write-time default to stand in for an
asserted event time.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.transport import HttpMcpTransport

# The pinned add_memory declares exactly these arguments and no reference_time.
ADD_MEMORY_ARGUMENTS = {"name", "episode_body", "source", "source_description", "group_id"}


class FakeHttpTransport(HttpMcpTransport):
    def __init__(self) -> None:
        super().__init__(url="https://graphiti.example")
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self) -> list[str]:
        return ["add_memory", "search_memory_facts", "search_nodes", "delete_episode"]

    def call_tool(self, name: str, arguments: dict | None = None):
        self.calls.append((name, arguments or {}))
        return {"message": "queued"}


def test_write_forwards_no_reference_time_to_add_memory() -> None:
    """The pinned add_memory has no reference_time field, so none is sent."""
    transport = FakeHttpTransport()
    transport.write("{}", "repo-a")
    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert "reference_time" not in arguments
    assert set(arguments) == ADD_MEMORY_ARGUMENTS


def test_write_time_default_is_distinct_never_a_synthesized_timestamp() -> None:
    """No asserted event time means no reference_time at all on the wire.

    The transport must not substitute the wall clock: a write-time default
    smuggled in as ``reference_time`` would corrupt the provider's temporal
    model, so the whitelist keeps it out entirely.
    """
    transport = FakeHttpTransport()
    transport.write("{}", "repo-a")
    tool, arguments = transport.calls[0]
    assert tool == "add_memory"
    assert "reference_time" not in arguments
    assert set(arguments) == ADD_MEMORY_ARGUMENTS


def test_write_refuses_a_caller_supplied_reference_time() -> None:
    """A caller cannot assert an event time the provider does not declare."""
    transport = FakeHttpTransport()
    with pytest.raises(ProjectionError, match="reference_time"):
        transport.write("{}", "repo-a", reference_time="2026-12-06T00:00:00Z")
    assert transport.calls == []


def test_write_never_maps_valid_from_to_reference_time() -> None:
    """``valid_from`` is a canonical bi-temporal coordinate, never a wire argument.

    It stays inside the episode body (``graphiti_projection._projection_payload``)
    and must never be blindly translated into ``reference_time`` at the transport
    seam. A caller passing it is refused before any tool call.
    """
    transport = FakeHttpTransport()
    with pytest.raises(ProjectionError, match="valid_from"):
        transport.write("{}", "repo-a", valid_from="2026-12-06T00:00:00Z")
    assert transport.calls == []
