# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/transport.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-28

"""Explicit Graphiti MCP transport used only as an optional projection adapter."""

from __future__ import annotations

import email.message
import http.client
import json
import os
import socket
import ssl
import threading
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Protocol

from l9_graphite_memory.circuit_breaker import CircuitBreaker
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.rate_limiter import RateLimiter
from l9_graphite_memory.version import PACKAGE_VERSION

# JSON-RPC codes that describe the request, not the provider's availability.
# Invalid params (-32602) must not open the circuit (F-019). Server errors
# -32000..-32099 are availability faults.
_SEMANTIC_RPC_CODES = frozenset({-32700, -32600, -32601, -32602})
_ADD_MEMORY_ARGUMENTS = frozenset(
    {"name", "episode_body", "source", "source_description", "group_id"}
)
_ADD_MEMORY_OPTIONAL_ARGUMENTS = frozenset({"reference_time"})
# Socket-level faults that urllib does not wrap in URLError: a read timeout
# (socket.timeout is TimeoutError since 3.10), a peer that closed without a
# status line, and resets/refusals raised while reading the body. Each one is
# an availability failure and must reach the breaker (F-002).
_TRANSPORT_FAULTS: tuple[type[BaseException], ...] = (
    TimeoutError,
    socket.timeout,
    http.client.RemoteDisconnected,
    ConnectionError,
)


#: Projection search tools. A search through the Graphiti MCP server is
#: bounded by its own short timeout, so a slow projection degrades a memory
#: search (canonical results still answer, the projection strategy reports
#: failed) instead of holding the request for the transport's 30 s default
#: (MEM-HANG).
PROJECTION_SEARCH_TOOLS = frozenset(
    {"search_memory_facts", "search_facts", "search_nodes", "get_episodes"}
)
PROJECTION_SEARCH_TIMEOUT_ENV = "L9_MEMORY_PROJECTION_SEARCH_TIMEOUT_SECONDS"
DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS = 5.0


def projection_search_timeout_seconds() -> float:
    """The configured projection search timeout, or the default when unset or invalid."""

    raw = os.environ.get(PROJECTION_SEARCH_TIMEOUT_ENV, "").strip()
    if not raw:
        return DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS
    return value if 0 < value <= 120 else DEFAULT_PROJECTION_SEARCH_TIMEOUT_SECONDS


def tool_result_is_error(result: Any) -> bool:
    """Whether an MCP tool result reports a tool-level error.

    ``isError`` is a boolean in MCP. Any value present and not ``False`` is
    an error rather than a guess, so ``"true"`` or ``1`` cannot pass as
    success.
    """

    return isinstance(result, dict) and "isError" in result and result["isError"] is not False


def rpc_error_is_availability(error: Any) -> bool:
    """Whether a JSON-RPC error should count as a Graphiti circuit failure.

    Parse, invalid-request, method-not-found, and invalid-params errors are
    semantic. Every other integer code counts as an availability fault,
    including server errors -32000 through -32099, as does any error without
    an integer code.
    """

    if not isinstance(error, dict):
        return True
    code = error.get("code")
    if not isinstance(code, int) or isinstance(code, bool):
        return True
    return code not in _SEMANTIC_RPC_CODES


class MemoryTransport(Protocol):
    name: str

    def health(self) -> dict[str, Any]: ...

    def search(self, query: str, group_id: str, limit: int = 10) -> list[dict[str, Any]]: ...

    def write(
        self, body: str, group_id: str, kind: str = "observation", **kwargs: Any
    ) -> dict[str, Any]: ...

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any: ...

    def list_tools(self) -> list[str]: ...


class HttpMcpTransport:
    """JSON-RPC transport to the official Graphiti MCP server tool surface."""

    name = "graphiti-http-mcp"

    def __init__(
        self,
        *,
        url: str,
        token: str | None = None,
        timeout_seconds: int = 30,
        circuit_breaker: CircuitBreaker | None = None,
        rate_limiter: RateLimiter | None = None,
        search_timeout_seconds: float | None = None,
    ) -> None:
        normalized = url.rstrip("/")
        if not normalized:
            raise ValueError("Graphiti MCP URL cannot be empty")
        self.url = normalized if normalized.endswith("/mcp") else f"{normalized}/mcp"
        self.token = token
        self.timeout_seconds = timeout_seconds
        # Bounds a search call, its tool listing and the handshake it opens.
        self.search_timeout_seconds = (
            search_timeout_seconds
            if search_timeout_seconds is not None
            else projection_search_timeout_seconds()
        )
        self.circuit = circuit_breaker or CircuitBreaker()
        self.rate = rate_limiter or RateLimiter()
        self._session_id: str | None = None
        self._session_lock = threading.Lock()
        # Identity the server reported in its ``initialize`` result, when it
        # reported one: ``{"name": ..., "version": ...}``. Captured for
        # qualification evidence (G34-D proves the actual pinned server, not
        # the client's expectation); never used to select behaviour.
        self.server_info: dict[str, str] | None = None

    def _headers(self) -> dict[str, str]:
        # The MCP Streamable-HTTP transport requires the client to accept
        # both response encodings the server may choose between; sending
        # "application/json" alone causes the server to reject the request
        # with 406 Not Acceptable.
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    @staticmethod
    def _parse_body(content_type: str, raw: bytes) -> dict[str, Any]:
        text = raw.decode("utf-8")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type == "text/event-stream":
            # SSE framing: one or more "event: ...\ndata: {...}\n\n" blocks.
            # The JSON-RPC response is the data payload of the last event.
            events = [block for block in text.split("\n\n") if block.strip()]
            if not events:
                raise json.JSONDecodeError("empty SSE stream", text, 0)
            data_lines = [
                line[len("data:") :].strip()
                for line in events[-1].splitlines()
                if line.startswith("data:")
            ]
            if not data_lines:
                raise json.JSONDecodeError("no data field in SSE event", text, 0)
            parsed = json.loads("".join(data_lines))
        elif media_type == "application/json":
            parsed = json.loads(text)
        else:
            raise ProjectionError(
                f"Graphiti MCP returned unsupported Content-Type: {content_type!r}"
            )
        if not isinstance(parsed, dict):
            raise ProjectionError(
                f"Graphiti MCP returned a non-object JSON-RPC response: {parsed!r}"
            )
        return parsed

    def _post(
        self, payload: dict[str, Any], *, timeout: float | None = None
    ) -> tuple[email.message.Message, bytes]:
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        context = ssl.create_default_context()
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        with urllib.request.urlopen(
            request,
            timeout=timeout or self.timeout_seconds,
            context=context,
        ) as response:
            # response.headers (http.client.HTTPMessage) does case-insensitive
            # lookups; a plain dict would not, and this server sends lowercase
            # header names ("content-type", "mcp-session-id").
            return response.headers, response.read()

    def _capture_server_info(self, content_type: str, raw: bytes) -> None:
        """Record the ``serverInfo`` object from an ``initialize`` response.

        Best effort by design: a server that answers ``initialize`` with an
        empty or non-JSON body has still opened the session, so this must not
        fail the handshake. Only string ``name``/``version`` fields are kept,
        so a server cannot inject arbitrary structure into qualification
        evidence.
        """
        try:
            decoded = self._parse_body(content_type, raw)
        except (ProjectionError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return
        result = decoded.get("result")
        if not isinstance(result, dict):
            return
        info = result.get("serverInfo")
        if not isinstance(info, dict):
            return
        captured = {
            key: value for key in ("name", "version") if isinstance((value := info.get(key)), str)
        }
        if captured:
            self.server_info = captured

    def _ensure_session(self, *, timeout: float | None = None) -> None:
        """Establish an MCP session if one is not already active.

        The Streamable-HTTP transport is stateful: every RPC after the first
        must carry the `Mcp-Session-Id` the server issued during
        `initialize`. Calling any other method beforehand fails with
        `400 Bad Request: Missing session ID`.
        """
        with self._session_lock:
            if self._session_id:
                return
            init_payload = {
                "jsonrpc": "2.0",
                "id": "l9-memory-init",
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "l9-graphite-memory", "version": PACKAGE_VERSION},
                },
            }
            try:
                headers, raw = self._post(init_payload, timeout=timeout)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:1_000]
                raise ProjectionError(
                    f"Graphiti MCP session initialize failed HTTP {exc.code}: {detail}"
                ) from exc
            except urllib.error.URLError as exc:
                raise ProjectionError(
                    f"Graphiti MCP unreachable during initialize: {exc.reason}"
                ) from exc
            except _TRANSPORT_FAULTS as exc:
                raise ProjectionError(
                    f"Graphiti MCP unreachable during initialize: {type(exc).__name__}: {exc}"
                ) from exc
            session_id = headers.get("Mcp-Session-Id")
            if not session_id:
                raise ProjectionError(
                    "Graphiti MCP initialize response carried no Mcp-Session-Id header"
                )
            self._session_id = session_id
            self._capture_server_info(headers.get("Content-Type", ""), raw)
            # Complete the handshake; the server expects this notification
            # before treating the session as fully initialized.
            try:
                self._post(
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    timeout=timeout,
                )
            except (urllib.error.HTTPError, urllib.error.URLError) as exc:
                self._session_id = None
                raise ProjectionError(
                    f"Graphiti MCP notifications/initialized failed: {exc}"
                ) from exc
            except _TRANSPORT_FAULTS as exc:
                self._session_id = None
                raise ProjectionError(
                    f"Graphiti MCP notifications/initialized failed: {type(exc).__name__}: {exc}"
                ) from exc

    def _rpc(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self.circuit.can_execute():
            raise ProjectionError("Graphiti MCP circuit is open")
        if method != "initialize":
            try:
                self._ensure_session(timeout=timeout)
            except ProjectionError:
                # A failed handshake must report the probe. Leaving HALF_OPEN
                # without record_failure wedges the breaker (F-002).
                self._session_id = None
                self.circuit.record_failure()
                raise
        payload = {
            "jsonrpc": "2.0",
            "id": "l9-memory",
            "method": method,
            "params": params or {},
        }
        decoded = self._rpc_once(payload, timeout=timeout, retry_on_session_error=True)
        if "error" in decoded:
            if rpc_error_is_availability(decoded["error"]):
                self.circuit.record_failure()
            raise ProjectionError(json.dumps(decoded["error"], sort_keys=True))
        result = decoded.get("result", decoded)
        if tool_result_is_error(result):
            # A tool-level isError is breaker-neutral (operator decision
            # 2026-11-02): the provider answered, so it is not an availability
            # failure, but the call did not succeed either, so it must not
            # reset failures recorded by earlier calls. Persistent tool errors
            # are left to outbox retry and dead-letter. Reading content first
            # would treat "Error: ..." text as a successful payload and install
            # a link (F-001).
            tool = (params or {}).get("name", method)
            raise ProjectionError(f"Graphiti tool {tool} isError: {result.get('content')}")
        self.circuit.record_success()
        if not isinstance(result, dict):
            return {"value": result}
        return result

    def _rpc_once(
        self,
        payload: dict[str, Any],
        *,
        timeout: float | None,
        retry_on_session_error: bool,
    ) -> dict[str, Any]:
        try:
            headers, raw = self._post(payload, timeout=timeout)
            return self._parse_body(headers.get("Content-Type", ""), raw)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1_000]
            if retry_on_session_error and exc.code in (400, 404) and "session" in detail.lower():
                # The server-side session expired or the process restarted;
                # re-handshake once and retry this exact call.
                self._session_id = None
                try:
                    self._ensure_session(timeout=timeout)
                except ProjectionError:
                    self.circuit.record_failure()
                    raise
                return self._rpc_once(payload, timeout=timeout, retry_on_session_error=False)
            self.circuit.record_failure()
            raise ProjectionError(f"Graphiti MCP HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            self.circuit.record_failure()
            raise ProjectionError(f"Graphiti MCP unreachable: {exc.reason}") from exc
        except _TRANSPORT_FAULTS as exc:
            self.circuit.record_failure()
            raise ProjectionError(f"Graphiti MCP unreachable: {type(exc).__name__}: {exc}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.circuit.record_failure()
            raise ProjectionError(f"Graphiti MCP returned invalid JSON: {exc}") from exc

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        # _rpc refuses an isError result before recording success. A search
        # tool runs under the short search timeout; a timeout is a
        # ProjectionError and an availability failure for the breaker.
        timeout = self.search_timeout_seconds if name in PROJECTION_SEARCH_TOOLS else None
        result = self._rpc(
            "tools/call", {"name": name, "arguments": arguments or {}}, timeout=timeout
        )
        content = result.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            text = content[0].get("text")
            if isinstance(text, str):
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return text
        return result

    def list_tools(self) -> list[str]:
        # Every projection search lists tools first, so the listing shares the
        # search bound (never more than the 10 s it always had).
        result = self._rpc("tools/list", {}, timeout=min(10.0, self.search_timeout_seconds))
        tools = result.get("tools", [])
        if not isinstance(tools, list):
            return []
        return sorted(
            str(item.get("name", ""))
            for item in tools
            if isinstance(item, dict) and item.get("name")
        )

    def health(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "name": self.name,
            "healthy": False,
            "circuit": self.circuit.status(),
        }
        try:
            tools = self.list_tools()
            result.update({"healthy": True, "tool_count": len(tools), "tools": tools})
        except ProjectionError as exc:
            result["error"] = str(exc)
        result["circuit"] = self.circuit.status()
        return result

    def search(self, query: str, group_id: str, limit: int = 10) -> list[dict[str, Any]]:
        tools = set(self.list_tools())
        official_dialect = "search_memory_facts" in tools or "add_memory" in tools
        candidates = [
            ("search_memory_facts", "max_facts")
            if "search_memory_facts" in tools
            else ("search_facts", "max_facts"),
            ("search_nodes", "max_nodes"),
        ]
        failures: list[str] = []
        attempted = False
        for tool, limit_key in candidates:
            if tool not in tools:
                continue
            attempted = True
            arguments: dict[str, Any] = {"query": query, limit_key: limit}
            if official_dialect:
                arguments["group_ids"] = [group_id]
            else:
                arguments["group_id"] = group_id
            try:
                result = self.call_tool(tool, arguments)
                if isinstance(result, dict):
                    if result.get("error"):
                        raise ProjectionError(str(result["error"]))
                    values = (
                        result.get("facts") or result.get("nodes") or result.get("results") or []
                    )
                else:
                    values = result
                if isinstance(values, list) and values:
                    return [
                        item if isinstance(item, dict) else {"content": str(item)}
                        for item in values
                    ]
            except ProjectionError as exc:
                failures.append(f"{tool}: {exc}")
        if failures:
            raise ProjectionError("; ".join(failures))
        if not attempted:
            raise ProjectionError("Graphiti MCP exposes no supported search tool")
        return []

    def write(
        self, body: str, group_id: str, kind: str = "observation", **kwargs: Any
    ) -> dict[str, Any]:
        self.rate.check_and_record()
        tools = set(self.list_tools())
        tool = (
            "add_memory"
            if "add_memory" in tools
            else "add_episode"
            if "add_episode" in tools
            else ""
        )
        if not tool:
            raise ProjectionError("Graphiti MCP exposes neither add_memory nor add_episode")
        metadata = kwargs.pop("metadata", None)
        source_description = str(kwargs.pop("source_description", f"l9-memory/{kind}"))
        if metadata is not None:
            # Official add_memory does not declare metadata (U-002). Translate
            # it out of the tool arguments instead of forwarding an unknown key.
            source_description = f"{source_description} [metadata translated]"
        reference_time = kwargs.pop("reference_time", None)
        if reference_time is not None and (
            not isinstance(reference_time, datetime)
            or reference_time.tzinfo is None
            or reference_time.tzinfo.utcoffset(reference_time) is None
        ):
            # v0.30.2 add_memory reads a timezone-naive reference_time as UTC,
            # but the canonical event time is asserted with an offset; refusing
            # a naive value here keeps the wire unambiguous (ADR-029).
            raise ProjectionError(
                f"Graphiti {tool} reference_time must be a timezone-aware datetime"
            )
        arguments = {
            "name": str(kwargs.pop("name", f"{kind}:{body[:80]}")),
            "episode_body": body,
            "source": str(kwargs.pop("source", "json")),
            "source_description": source_description,
            "group_id": group_id,
        }
        if reference_time is not None:
            arguments["reference_time"] = reference_time.isoformat()
        if "uuid" in kwargs:
            # Graphiti reads a caller-supplied uuid as "update the existing
            # episode"; for a new one the queued write fails silently. Episodes
            # are created without identity and located by name (ADR-091).
            raise ProjectionError(
                f"Graphiti {tool} rejected unsupported arguments: uuid "
                "(ADR-091: episodes are created without a caller-supplied uuid)"
            )
        if kwargs:
            rejected = ", ".join(sorted(kwargs))
            raise ProjectionError(f"Graphiti {tool} rejected unsupported arguments: {rejected}")
        if set(arguments) not in (
            _ADD_MEMORY_ARGUMENTS,
            _ADD_MEMORY_ARGUMENTS | _ADD_MEMORY_OPTIONAL_ARGUMENTS,
        ):
            raise ProjectionError(f"Graphiti {tool} argument schema drifted: {sorted(arguments)}")
        result = self.call_tool(tool, arguments)
        if isinstance(result, dict) and result.get("error"):
            raise ProjectionError(str(result["error"]))
        return result if isinstance(result, dict) else {"result": result}
