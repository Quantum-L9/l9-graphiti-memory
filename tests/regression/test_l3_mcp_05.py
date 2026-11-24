"""L3-MCP MCP-05: a message without an id is a notification and gets no response.

JSON-RPC 2.0 and MCP forbid replying to a notification, an error included.
Before this fix only ``notifications/initialized`` returned nothing; any other
id-less message (stdio is the transport that reaches ``handle`` with one) got
a response with ``id: null``.
"""

from __future__ import annotations

import pytest
from _l3_mcp_support import PRINCIPAL, server_raising

from l9_graphite_memory.errors import StoreError


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}},
        {"jsonrpc": "2.0", "method": "ping"},
        {"jsonrpc": "2.0", "method": "tools/list"},
        {"jsonrpc": "2.0", "method": "no/such/method"},
        {"jsonrpc": "2.0", "method": "tools/call", "params": []},
    ],
)
def test_a_notification_gets_no_response(message: dict[str, object]) -> None:
    assert server_raising(StoreError("unused")).handle(message, PRINCIPAL) is None


def test_a_tool_call_without_an_id_is_not_executed() -> None:
    calls: list[str] = []
    server = server_raising(StoreError("unused"))
    server.tools.call = lambda *_a, **_k: calls.append("called")  # type: ignore[method-assign]
    message = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": "memory.health", "arguments": {}},
    }
    assert server.handle(message, PRINCIPAL) is None
    assert calls == []


def test_a_request_with_an_id_is_still_answered() -> None:
    response = server_raising(StoreError("unused")).handle(
        {"jsonrpc": "2.0", "id": 4, "method": "ping"}, PRINCIPAL
    )
    assert response == {"jsonrpc": "2.0", "id": 4, "result": {}}
