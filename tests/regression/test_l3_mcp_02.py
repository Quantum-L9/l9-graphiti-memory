"""L3-MCP MCP-02 (operator decision D4): tool execution failures are isError results.

An input-value failure (ValueError/TypeError raised by a handler) and a
non-authorization domain failure (L9MemoryError) are returned as a
``tools/call`` result with ``isError: true`` and a text item naming the error
type and message. Authentication and authorization refusals, envelope and
params-shape errors and an unknown tool keep their JSON-RPC codes. The remote
client maps the new results to exactly the exception it raised before.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from _l3_mcp_support import call, server_raising

from l9_graphite_memory.errors import (
    AuthenticationError,
    AuthorizationError,
    StoreError,
)
from l9_graphite_memory.remote_client import RemoteFailureKind, RemoteMemoryClient


def _is_error_body(response: dict[str, Any]) -> dict[str, Any]:
    assert "error" not in response, response
    result = response["result"]
    assert result["isError"] is True
    text = next(item["text"] for item in result["content"] if item["type"] == "text")
    return json.loads(text)


@pytest.mark.parametrize(
    ("exc", "failure"),
    [
        (ValueError("namespace must not be empty"), "invalid_request"),
        (TypeError("limit must be an integer"), "invalid_request"),
        (StoreError("store is unavailable"), "tool_failure"),
    ],
)
def test_an_execution_failure_is_an_is_error_result(exc: Exception, failure: str) -> None:
    body = _is_error_body(call(server_raising(exc), "memory.health", {}))
    assert body == {"error": type(exc).__name__, "message": str(exc), "failure": failure}


def test_refusals_keep_their_json_rpc_codes() -> None:
    denied = call(server_raising(AuthorizationError("not granted")), "memory.health", {})
    assert denied["error"] == {
        "code": -32010,
        "message": "not granted",
        "data": {"type": "AuthorizationError"},
    }
    unauthenticated = call(server_raising(AuthenticationError("expired")), "memory.health", {})
    assert unauthenticated["error"]["code"] == -32001
    server = server_raising(StoreError("unused"))
    assert call(server, "memory.no_such_tool", {})["error"]["code"] == -32601
    assert call(server, "", {})["error"]["code"] == -32602
    bad_args = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "memory.health", "arguments": []},
        },
        None,  # type: ignore[arg-type]
    )
    assert bad_args is not None and bad_args["error"]["code"] == -32602
    not_object = server.handle(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": []},
        None,  # type: ignore[arg-type]
    )
    assert not_object is not None and not_object["error"]["code"] == -32602


@pytest.mark.parametrize(
    ("exc", "legacy"),
    [
        (ValueError("bad value"), {"code": -32602, "message": "bad value"}),
        (
            StoreError("store down"),
            {"code": -32010, "message": "store down", "data": {"type": "StoreError"}},
        ),
    ],
)
def test_the_remote_client_raises_what_the_json_rpc_error_raised(
    exc: Exception, legacy: dict[str, Any]
) -> None:
    response = call(server_raising(exc), "memory.health", {})
    new = RemoteMemoryClient._is_error_failure("memory.health", response["result"])
    old = RemoteMemoryClient._rpc_failure("tools/call", legacy)
    assert new.as_dict() == old.as_dict()
    assert (new.kind, new.error_type, new.rpc_code) == (old.kind, old.error_type, old.rpc_code)
    assert new.kind in {RemoteFailureKind.INVALID_REQUEST, RemoteFailureKind.TOOL_FAILURE}
