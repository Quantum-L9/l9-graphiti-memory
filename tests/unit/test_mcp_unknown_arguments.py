"""An MCP tool refuses an argument its advertised input schema does not declare (M-0).

Every tool advertises ``additionalProperties: false``. Before M-0 the server
still ran the handler and silently dropped an undeclared argument, so a newer
client's selector sent to an older server returned unfiltered results. Now the
call is refused with a typed error before any handler runs, on every transport.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.mcp_tools import (
    _CANONICAL_HANDLER_METHODS,
    _TOOL_INPUT_PROPERTIES,
    ALIASES,
    MCPToolApplication,
    UnknownToolArgumentsError,
    tool_definitions,
)
from l9_graphite_memory.server import MCPServer
from l9_graphite_memory.services import MemoryService

PRINCIPAL = MemoryPrincipal(
    principal_id="agent",
    tenant_id="tenant",
    auth_method="signed-agent",
    read_namespaces=("repo",),
    write_namespaces=("repo",),
)


class _RecordingService(MemoryService):
    """Counts handler entry, so a refusal provably happens before any work."""

    def __init__(self) -> None:
        super().__init__(InMemoryRecordStore(), NullProjection())
        self.searches = 0
        self.last_request: Any = None

    def search(self, *args: Any, **kwargs: Any) -> Any:
        self.searches += 1
        self.last_request = args[1] if len(args) > 1 else kwargs.get("request")
        return super().search(*args, **kwargs)


def test_every_tool_advertises_a_closed_input_schema() -> None:
    for definition in tool_definitions():
        assert definition["inputSchema"]["additionalProperties"] is False, definition["name"]
    assert set(_CANONICAL_HANDLER_METHODS) <= set(_TOOL_INPUT_PROPERTIES)


def test_an_unknown_search_selector_is_refused_not_ignored() -> None:
    service = _RecordingService()
    tools = MCPToolApplication(service)
    with pytest.raises(UnknownToolArgumentsError) as caught:
        tools.call(
            PRINCIPAL,
            "memory.search",
            {"query": "x", "namespaces": ["repo"], "future_selector": "someone-else"},
        )
    assert isinstance(caught.value, ValueError)
    assert "future_selector" in str(caught.value)
    assert "invalid memory.search arguments" in str(caught.value)
    assert service.searches == 0


def test_a_declared_selector_still_searches() -> None:
    service = _RecordingService()
    tools = MCPToolApplication(service)
    receipt = tools.call(PRINCIPAL, "memory.search", {"query": "x", "namespaces": ["repo"]})
    assert receipt.query == "x"
    assert service.searches == 1


def test_the_m_c1_selectors_are_declared_and_reach_the_search() -> None:
    """``author``, ``recorded_after`` and ``idempotency_key`` are declared on
    memory.search (M-C1), so the guard admits them and the service sees them."""

    service = _RecordingService()
    tools = MCPToolApplication(service)
    tools.call(
        PRINCIPAL,
        "memory.search",
        {
            "query": "x",
            "namespaces": ["repo"],
            "author": "agent-a",
            "recorded_after": "2026-12-01T00:00:00Z",
            "idempotency_key": "op-1",
        },
    )
    assert service.searches == 1
    request = service.last_request
    assert request.author == "agent-a"
    assert request.recorded_after.isoformat() == "2026-12-01T00:00:00+00:00"
    assert request.idempotency_key == "op-1"


def test_an_unknown_write_argument_writes_nothing() -> None:
    store = InMemoryRecordStore()
    tools = MCPToolApplication(MemoryService(store, NullProjection()))
    with pytest.raises(UnknownToolArgumentsError, match="future_flag"):
        tools.call(
            PRINCIPAL,
            "memory.write_agent",
            {"namespace": "repo", "content": "fact", "future_flag": True},
        )
    receipt = tools.call(PRINCIPAL, "memory.search", {"query": "fact", "namespaces": ["repo"]})
    assert receipt.hits == ()


def test_an_alias_is_checked_against_its_canonical_schema() -> None:
    alias, canonical = next(iter(ALIASES.items()))
    tools = MCPToolApplication(MemoryService(InMemoryRecordStore(), NullProjection()))
    with pytest.raises(UnknownToolArgumentsError, match=canonical):
        tools.call(PRINCIPAL, alias, {"not_declared_anywhere": 1})


def test_the_server_reports_it_as_a_typed_invalid_request() -> None:
    service = _RecordingService()
    runtime = SimpleNamespace(service=service, graph_service=None, settings=MemorySettings())
    server = MCPServer(runtime)  # type: ignore[arg-type]
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "memory.search",
                "arguments": {"query": "x", "namespaces": ["repo"], "future_selector": "a"},
            },
        },
        PRINCIPAL,
    )
    assert response is not None
    result = response["result"]
    assert result["isError"] is True
    body = json.loads(result["content"][0]["text"])
    assert body["error"] == "UnknownToolArgumentsError"
    assert body["failure"] == "invalid_request"
    assert "future_selector" in body["message"]
    assert service.searches == 0
