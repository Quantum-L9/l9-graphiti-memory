# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_mem_hang_bounds.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-11

"""MEM-HANG: no authenticated hosted call waits without bound.

Hosted 3.4.7 answered /readyz and an unauthenticated /mcp at once while every
authenticated call hung (2026-12-11). Each test pins one bound on that path:
the tool-call timeout, the event-loop methods, the default read deadline, the
projection search timeout, the JWKS failure backoff, and the per-call log line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from l9_graphite_memory import server as server_module
from l9_graphite_memory.adapters import GraphitiProjection, InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.oauth import JWKS_FAILURE_BACKOFF_SECONDS, AccessTokenValidator
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.errors import AuthenticationError, ProjectionError
from l9_graphite_memory.retrieval.deadline import current_deadline
from l9_graphite_memory.runtime import MemoryRuntime
from l9_graphite_memory.server import (
    DEFAULT_READ_DEADLINE_MS,
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    HTTP_TOOL_WORKERS,
    TOOL_TIMEOUT_CODE,
    TOOL_TIMEOUT_TYPE,
    MCPServer,
    await_blocking,
    call_with_read_deadline,
    dispatch_http,
)
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.transport import (
    DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS,
    PROJECTION_SEARCH_TIMEOUT_ENV,
    HttpMcpTransport,
    projection_search_timeout_seconds,
)
from tests.oauth_fakes import ISSUER, FakeIssuer

NAMESPACE = "repo-a"
PRINCIPAL = MemoryPrincipal(
    principal_id="mem-hang",
    tenant_id="t",
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)


def _server() -> MCPServer:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    return MCPServer(MemoryRuntime(settings=MemorySettings(), service=service))


def _call(name: str, arguments: dict[str, Any], request_id: int = 1) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


# --- a tool call past the server timeout answers an error --------------------


def test_the_defaults_leave_the_read_deadline_inside_the_tool_timeout() -> None:
    assert DEFAULT_READ_DEADLINE_MS / 1000 < DEFAULT_TOOL_TIMEOUT_SECONDS
    # The remote client gives up at 30 s; the server answers before that.
    assert DEFAULT_TOOL_TIMEOUT_SECONDS < 30


def test_a_tool_call_past_the_timeout_returns_a_json_rpc_error_in_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(server_module.TOOL_TIMEOUT_ENV, "0.2")
    release = threading.Event()
    mcp = _server()

    def stuck_handle(body: dict[str, Any], principal: MemoryPrincipal) -> dict[str, Any]:
        release.wait(5)
        return {"jsonrpc": "2.0", "id": body["id"], "result": {}}

    monkeypatch.setattr(mcp, "handle", stuck_handle)

    async def scenario() -> tuple[dict[str, Any] | None, float]:
        started = time.monotonic()
        reply = await dispatch_http(mcp, _call("memory.search", {"query": "q"}, 7), PRINCIPAL)
        return reply, time.monotonic() - started

    try:
        reply, elapsed = asyncio.run(scenario())
    finally:
        release.set()
    assert elapsed < 1.5
    assert reply is not None and reply["id"] == 7
    assert reply["error"]["code"] == TOOL_TIMEOUT_CODE
    assert reply["error"]["data"] == {"type": TOOL_TIMEOUT_TYPE, "timeout_seconds": 0.2}
    assert "timed out after 0.2s" in reply["error"]["message"]
    assert "outcome is unknown" in reply["error"]["message"]


@pytest.mark.parametrize("value", ["", "abc", "0", "-1", "500000"])
def test_an_unset_or_invalid_timeout_falls_back_to_the_default(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(server_module.TOOL_TIMEOUT_ENV, value)
    monkeypatch.setenv(server_module.READ_DEADLINE_ENV, value)
    assert server_module.tool_timeout_seconds() == DEFAULT_TOOL_TIMEOUT_SECONDS
    assert server_module.default_read_deadline_ms() == DEFAULT_READ_DEADLINE_MS


# --- initialize, tools/list and ping never wait for a tool worker ------------


@pytest.mark.parametrize("method", ["initialize", "tools/list", "ping"])
def test_lifecycle_methods_answer_while_every_tool_worker_is_busy(method: str) -> None:
    release = threading.Event()
    mcp = _server()

    async def scenario() -> dict[str, Any] | None:
        stuck = [
            asyncio.ensure_future(await_blocking(release.wait, 5)) for _ in range(HTTP_TOOL_WORKERS)
        ]
        try:
            await asyncio.sleep(0.05)  # every tool worker is now occupied
            body = {"jsonrpc": "2.0", "id": 3, "method": method, "params": {}}
            return await asyncio.wait_for(dispatch_http(mcp, body, PRINCIPAL), timeout=1.0)
        finally:
            release.set()
            await asyncio.gather(*stuck)

    reply = asyncio.run(scenario())
    assert reply is not None and reply["id"] == 3 and "result" in reply


# --- search and hydrate run under the default deadline ---------------------


class _RecordingTools:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], int | None]] = []

    def call(self, principal: MemoryPrincipal, name: str, arguments: dict[str, Any]) -> str:
        deadline = current_deadline()
        self.calls.append((name, arguments, deadline.budget_ms if deadline else None))
        return "ok"


@pytest.mark.parametrize("name", ["memory.search", "search", "graphiti.query"])
def test_a_search_without_a_caller_deadline_runs_under_the_default(name: str) -> None:
    tools = _RecordingTools()
    call_with_read_deadline(tools, PRINCIPAL, name, {"query": "q"})  # type: ignore[arg-type]
    assert tools.calls == [(name, {"query": "q"}, DEFAULT_READ_DEADLINE_MS)]
    assert current_deadline() is None  # the deadline ends with the call


def test_a_hydrate_without_a_caller_deadline_gets_the_default_deadline_ms() -> None:
    tools = _RecordingTools()
    call_with_read_deadline(tools, PRINCIPAL, "memory.hydrate", {"task": "t"})  # type: ignore[arg-type]
    assert tools.calls == [
        ("memory.hydrate", {"task": "t", "deadline_ms": DEFAULT_READ_DEADLINE_MS}, None)
    ]


def test_a_caller_deadline_and_other_tools_are_left_alone() -> None:
    tools = _RecordingTools()
    call_with_read_deadline(tools, PRINCIPAL, "memory.hydrate", {"task": "t", "deadline_ms": 900})  # type: ignore[arg-type]
    call_with_read_deadline(tools, PRINCIPAL, "memory.get", {"record_id": "x"})  # type: ignore[arg-type]
    assert tools.calls == [
        ("memory.hydrate", {"task": "t", "deadline_ms": 900}, None),
        ("memory.get", {"record_id": "x"}, None),
    ]


def test_the_default_read_deadline_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(server_module.READ_DEADLINE_ENV, "1500")
    tools = _RecordingTools()
    call_with_read_deadline(tools, PRINCIPAL, "memory.search", {"query": "q"})  # type: ignore[arg-type]
    assert tools.calls[0][2] == 1500


def test_a_real_search_and_hydrate_still_answer_under_the_default_deadline() -> None:
    mcp = _server()
    mcp.runtime.service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE, content="falcon plan", provenance=Provenance(source="t")
        ),
    )
    search = mcp.handle(
        _call("memory.search", {"query": "falcon", "namespaces": [NAMESPACE]}), PRINCIPAL
    )
    hydrate = mcp.handle(
        _call("memory.hydrate", {"task": "falcon", "namespaces": [NAMESPACE]}), PRINCIPAL
    )
    for reply in (search, hydrate):
        assert reply is not None and "result" in reply
        assert not reply["result"].get("isError"), reply
    assert "falcon plan" in search["result"]["content"][0]["text"]


# --- a slow projection search times out and degrades the search ------------


class _SlowGraphiti(BaseHTTPRequestHandler):
    """A Graphiti MCP stand-in that answers everything at once except searches."""

    search_delay = 3.0

    def log_message(self, *args: Any) -> None:  # quiet test output
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        method = message.get("method")
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        if method == "initialize":
            result: Any = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "slow"}}
        elif method == "tools/list":
            result = {
                "tools": [
                    {"name": n}
                    for n in ("add_memory", "search_memory_facts", "search_nodes", "get_episodes")
                ]
            }
        else:
            name = message.get("params", {}).get("name", "")
            if name.startswith("search"):
                time.sleep(self.search_delay)
            result = {"content": [{"type": "text", "text": json.dumps({"facts": [], "nodes": []})}]}
        body = json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "result": result}).encode()
        try:
            self._answer(body)
        except (BrokenPipeError, ConnectionResetError):
            # The client gave up on a slow search, which is what the test wants.
            return

    def _answer(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "s-1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def slow_graphiti() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _SlowGraphiti)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}/mcp"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_projection_search_timeout_defaults_to_five_seconds_and_is_configurable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(PROJECTION_SEARCH_TIMEOUT_ENV, raising=False)
    assert projection_search_timeout_seconds() == DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS == 5.0
    assert HttpMcpTransport(url="http://x").search_timeout_seconds == 5.0
    monkeypatch.setenv(PROJECTION_SEARCH_TIMEOUT_ENV, "2.5")
    assert HttpMcpTransport(url="http://x").search_timeout_seconds == 2.5
    monkeypatch.setenv(PROJECTION_SEARCH_TIMEOUT_ENV, "nope")
    assert projection_search_timeout_seconds() == 5.0


def test_a_slow_projection_search_raises_within_the_search_timeout(slow_graphiti: str) -> None:
    transport = HttpMcpTransport(url=slow_graphiti, search_timeout_seconds=0.3)
    started = time.monotonic()
    with pytest.raises(ProjectionError):
        transport.call_tool("search_memory_facts", {"query": "q", "group_ids": ["g"]})
    assert time.monotonic() - started < 2.0
    # A non-search tool keeps the transport's own timeout and answers.
    assert transport.call_tool("add_memory", {}) == {"facts": [], "nodes": []}


def test_a_projection_search_timeout_degrades_the_memory_search(slow_graphiti: str) -> None:
    projection = GraphitiProjection(HttpMcpTransport(url=slow_graphiti, search_timeout_seconds=0.3))
    service = MemoryService(InMemoryRecordStore(), projection)
    service.initialize()
    write = service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE, content="falcon plan", provenance=Provenance(source="t")
        ),
    )
    started = time.monotonic()
    receipt = service.search(
        PRINCIPAL, MemorySearchRequest(query="falcon plan", namespaces=(NAMESPACE,))
    )
    assert time.monotonic() - started < 5.0
    # Canonical results still answer; the projection strategies report failed.
    assert write.record_id in {hit.record.record_id for hit in receipt.hits}
    assert receipt.strategies_failed
    assert all(not item.succeeded for item in receipt.projection_evidence)


# --- the JWKS failure backoff starts when the failure is known --------------


class _AdvancingClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_a_failed_key_read_stamps_the_backoff_after_the_failure() -> None:
    issuer = FakeIssuer()
    clock = _AdvancingClock()
    reads: list[str] = []

    def slow_failing_fetch(url: str) -> bytes:
        reads.append(url)
        clock.now += 8.0  # two bounded fetches can take longer than the backoff
        raise OSError("timed out")

    validator = AccessTokenValidator(ISSUER, fetch=slow_failing_fetch, clock=clock)
    token = issuer.access_token()
    with pytest.raises(AuthenticationError, match="unavailable"):
        validator.verify(token)
    assert len(reads) == 1
    # One second after the failure, well inside the backoff: no new read.
    clock.now += 1.0
    with pytest.raises(AuthenticationError, match="unavailable"):
        validator.verify(token)
    assert len(reads) == 1
    clock.now += JWKS_FAILURE_BACKOFF_SECONDS
    with pytest.raises(AuthenticationError, match="unavailable"):
        validator.verify(token)
    assert len(reads) == 2


# --- one duration line per tool call, no payload ---------------------------


def test_each_tool_call_logs_one_duration_line_without_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mcp = _server()
    secret = "do-not-log-this-query-text"
    with caplog.at_level(logging.INFO, logger="l9.memory.mcp"):
        mcp.handle(_call("memory.search", {"query": secret, "namespaces": [NAMESPACE]}), PRINCIPAL)
        mcp.handle(_call("memory.nope", {}), PRINCIPAL)
    lines = [r for r in caplog.records if r.getMessage() == "mcp tool call"]
    assert [(r.tool, r.status) for r in lines] == [  # type: ignore[attr-defined]
        ("memory.search", "ok"),
        ("memory.nope", "error"),
    ]
    for record in lines:
        # The fixture principal is a local one; a hook principal would log "hook".
        assert record.principal_type == "local"  # type: ignore[attr-defined]
        assert isinstance(record.duration_ms, int) and record.duration_ms >= 0  # type: ignore[attr-defined]
    assert secret not in caplog.text


def test_a_timed_out_call_logs_status_timeout(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(server_module.TOOL_TIMEOUT_ENV, "0.1")
    release = threading.Event()
    mcp = _server()
    monkeypatch.setattr(mcp, "handle", lambda body, principal: release.wait(5))
    with caplog.at_level(logging.INFO, logger="l9.memory.mcp"):
        try:
            asyncio.run(dispatch_http(mcp, _call("memory.search", {"query": "q"}), PRINCIPAL))
        finally:
            release.set()
    lines = [r for r in caplog.records if r.getMessage() == "mcp tool call"]
    assert [(r.tool, r.status) for r in lines] == [("memory.search", "timeout")]  # type: ignore[attr-defined]


def test_the_real_mcp_route_logs_exactly_one_line_per_call_timed_out_or_not(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Through POST /mcp and MCPServer.handle: the late worker of a timed-out
    call logs nothing, so each call has exactly one duration line."""

    from fastapi.testclient import TestClient

    from l9_graphite_memory.config import TokenPrincipalConfig
    from l9_graphite_memory.mcp_tools import MCPToolApplication
    from l9_graphite_memory.server import create_http_app

    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    settings = MemorySettings(
        http_auth_required=True,
        auth_tokens={
            "test-token": TokenPrincipalConfig(
                principal_id="mem-hang-http",
                tenant_id="t",
                read_namespaces=(NAMESPACE,),
                write_namespaces=(NAMESPACE,),
                promote_namespaces=(),
                is_admin=False,
            )
        },
    )
    app = create_http_app(MemoryRuntime(settings=settings, service=service))

    release = threading.Event()
    late_worker_done = threading.Event()
    real_call = MCPToolApplication.call

    def call(self: MCPToolApplication, principal: Any, name: str, arguments: Any) -> Any:
        if arguments.get("query") == "stuck":
            try:
                release.wait(5)
                return real_call(self, principal, name, {**arguments, "query": "late"})
            finally:
                late_worker_done.set()
        return real_call(self, principal, name, arguments)

    monkeypatch.setattr(MCPToolApplication, "call", call)
    monkeypatch.setenv(server_module.TOOL_TIMEOUT_ENV, "0.3")
    headers = {
        "Authorization": "Bearer test-token",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-06-18",
    }
    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="l9.memory.mcp"):
        try:
            timed_out = client.post(
                "/mcp",
                headers=headers,
                json=_call("memory.search", {"query": "stuck", "namespaces": [NAMESPACE]}, 1),
            )
        finally:
            release.set()
        assert timed_out.status_code == 200, timed_out.text
        assert "error" in timed_out.json(), timed_out.text
        assert late_worker_done.wait(5)
        time.sleep(0.1)  # let the late worker return through handle()
        normal = client.post(
            "/mcp",
            headers=headers,
            json=_call("memory.search", {"query": "falcon", "namespaces": [NAMESPACE]}, 2),
        )
    assert timed_out.status_code == 200, timed_out.text
    assert timed_out.json()["error"]["data"]["type"] == TOOL_TIMEOUT_TYPE
    assert normal.status_code == 200 and "result" in normal.json(), normal.text
    lines = [r for r in caplog.records if r.getMessage() == "mcp tool call"]
    assert [(r.tool, r.status, r.principal_type) for r in lines] == [  # type: ignore[attr-defined]
        ("memory.search", "timeout", "bearer"),
        ("memory.search", "ok", "bearer"),
    ]
