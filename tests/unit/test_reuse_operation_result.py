# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_reuse_operation_result.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""A quarantined reuse is never reported as a recorded one (MEM-I4).

Driven through the MCP tool dispatcher (``MCPToolApplication.call``) and the
JSON-RPC server (``MCPServer.handle``, which every MCP transport, the HTTP
``/mcp`` route included, delegates to), with admission faked at
``MemoryService.write`` to return each write status. ``/mcp`` is the only HTTP
route that reaches ``memory.record_reuse``; ``server.py`` declares no other
route for it.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.contracts.generated_data import MemoryReuseReceipt, MemoryReuseStatus
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.server import MCPServer

PRINCIPAL = MemoryPrincipal(
    principal_id="agent",
    tenant_id="tenant",
    auth_method="signed-agent",
    write_namespaces=("repo",),
)


class _AdmissionFake:
    """``MemoryService``-shaped: ``get`` finds the record, ``write`` returns a status."""

    def __init__(self, write_status: str) -> None:
        self.write_status = write_status
        self.writes = 0

    def get(self, principal: MemoryPrincipal, record_id: UUID) -> Any:
        return SimpleNamespace(namespace="repo")

    def write(self, principal: MemoryPrincipal, request: Any) -> Any:
        self.writes += 1
        return SimpleNamespace(status=SimpleNamespace(value=self.write_status), receipt_id=uuid4())


def _event() -> dict[str, Any]:
    return {
        "event_id": "reuse-event-mem-i4",
        "record_id": str(uuid4()),
        "outcome": "accelerated_execution",
        "body": {},
    }


def _dispatch(write_status: str) -> MemoryReuseReceipt:
    tools = MCPToolApplication(_AdmissionFake(write_status))  # type: ignore[arg-type]
    result = tools.call(PRINCIPAL, "memory.record_reuse", {"event": _event()})
    assert isinstance(result, MemoryReuseReceipt)
    return result


def _envelope(write_status: str) -> tuple[dict[str, Any], dict[str, Any]]:
    runtime = SimpleNamespace(
        service=_AdmissionFake(write_status), graph_service=None, settings=MemorySettings()
    )
    server = MCPServer(runtime)  # type: ignore[arg-type]
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "memory.record_reuse", "arguments": {"event": _event()}},
        },
        PRINCIPAL,
    )
    assert response is not None
    assert "error" not in response, response
    result = response["result"]
    return result, json.loads(result["content"][0]["text"])


# -- the dispatcher ---------------------------------------------------------


def test_admitted_is_recorded() -> None:
    receipt = _dispatch("admitted")
    assert receipt.status is MemoryReuseStatus.RECORDED
    assert receipt.reason is None


def test_duplicate_is_duplicate() -> None:
    assert _dispatch("duplicate").status is MemoryReuseStatus.DUPLICATE


def test_quarantined_is_quarantined_with_its_reason() -> None:
    receipt = _dispatch("quarantined")
    assert receipt.status is MemoryReuseStatus.QUARANTINED
    assert receipt.reason == "reuse event quarantined by admission policy"


def test_rejected_is_rejected() -> None:
    assert _dispatch("rejected").status is MemoryReuseStatus.REJECTED


@pytest.mark.parametrize("unknown", ["pending_review", "accepted", ""])
def test_an_unknown_write_status_is_never_recorded(unknown: str) -> None:
    receipt = _dispatch(unknown)
    assert receipt.status is not MemoryReuseStatus.RECORDED
    assert receipt.status is MemoryReuseStatus.REJECTED
    assert receipt.reason is not None and repr(unknown) in receipt.reason


# -- the JSON-RPC operation result (every MCP transport, HTTP /mcp included) --


def test_admitted_reaches_the_caller_as_recorded_and_success() -> None:
    result, body = _envelope("admitted")
    assert result.get("isError") in (None, False)
    assert body["status"] == "recorded"


@pytest.mark.parametrize(
    ("write_status", "expected"),
    [
        ("duplicate", "duplicate"),
        ("quarantined", "quarantined"),
        ("rejected", "rejected"),
        ("pending_review", "rejected"),
    ],
)
def test_the_caller_never_receives_recorded_for_a_non_admitted_write(
    write_status: str, expected: str
) -> None:
    _, body = _envelope(write_status)
    assert body["status"] == expected
    assert body["status"] != "recorded"


@pytest.mark.parametrize(
    ("write_status", "expected"),
    [("quarantined", "quarantined"), ("rejected", "rejected"), ("pending_review", "rejected")],
)
def test_a_quarantined_or_rejected_reuse_is_not_success(write_status: str, expected: str) -> None:
    """isError marks the outcome; the full receipt stays in content (CTO answer MEM-Q3)."""

    result, body = _envelope(write_status)
    assert result["isError"] is True
    assert body["status"] == expected
    assert body["event_id"] == "reuse-event-mem-i4"
    assert body["write_receipt_id"] is not None
    # Not shaped like a tool failure (server.tool_error): the body is the receipt.
    assert "failure" not in body and "error" not in body


def test_a_duplicate_reuse_is_not_flagged_an_error() -> None:
    result, body = _envelope("duplicate")
    assert result.get("isError") in (None, False)
    assert body["status"] == "duplicate"


def test_no_other_tool_result_gains_is_error() -> None:
    """The flag is keyed to the reuse receipt; another tool's result is unchanged."""

    from l9_graphite_memory.server import _reuse_not_recorded

    rejected_write = SimpleNamespace(status=SimpleNamespace(value="rejected"))
    assert _reuse_not_recorded(rejected_write) is False
    assert _reuse_not_recorded({"status": "rejected"}) is False
