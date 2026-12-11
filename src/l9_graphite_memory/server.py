# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/server.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""MCP server adapter over the canonical MemoryService."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from typing import Any

# Import the HTTP request/response types at module scope so that, under
# `from __future__ import annotations`, FastAPI can resolve the postponed
# string annotations (`request: Request`, `-> JSONResponse`) on the route
# handlers. When these types are imported only inside create_http_app(), they
# are absent from this module's globals and FastAPI misreads `request` as a
# required query parameter, making every POST /mcp return 422. Starlette is a
# hard dependency of FastAPI, so it is present whenever the [server] extra is.
try:
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response
except ModuleNotFoundError:  # [server] extra not installed; create_http_app() will error
    Request = None  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    Response = None  # type: ignore[assignment,misc]

from l9_graphite_memory.authz import TokenAuthenticator
from l9_graphite_memory.authz.oauth import (
    PROTECTED_RESOURCE_METADATA_PATH,
    PROTECTED_RESOURCE_METADATA_URL,
    OAuthResourceServer,
)
from l9_graphite_memory.authz.remote_agent import (
    IDENTITY_ASSERTION_HEADER,
    IDENTITY_ASSERTION_HMAC_HEADER,
    SignedAgentAuthenticator,
    administrator_grant_refusal,
)
from l9_graphite_memory.authz.signed_assertion import (
    agent_grant_from_config,
    agent_principal,
    load_identity_authority_receipt,
    signing_keys_from_config,
    verify_assertion,
    verify_canonical_identity_assertion,
)
from l9_graphite_memory.authz.signed_assertion import (
    decode_json_object as _json_object,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.contracts.generated_data import MemoryReuseReceipt, MemoryReuseStatus
from l9_graphite_memory.contracts.identity import OAUTH_AUTH_METHOD
from l9_graphite_memory.errors import (
    AuthenticationError,
    ConfigurationError,
    L9MemoryError,
    StoreConnectionError,
    StoreError,
)
from l9_graphite_memory.mcp_tools import ALIASES, MCPToolApplication, tool_definitions_for
from l9_graphite_memory.observability import configure_logging, get_logger
from l9_graphite_memory.public_probe import public_health, public_readiness
from l9_graphite_memory.redaction import redact_connection_error
from l9_graphite_memory.retrieval.deadline import Deadline, active_deadline
from l9_graphite_memory.runtime import (
    MemoryRuntime,
    build_runtime,
    resolve_local_context,
)
from l9_graphite_memory.secrets import load_secrets_sync
from l9_graphite_memory.version import (
    HTTP_MCP_PROTOCOL_VERSIONS,
    MCP_PROTOCOL_VERSION,
    MEMORY_RESOURCE_IDENTIFIER,
    PACKAGE_VERSION,
)

log = get_logger("l9.memory.mcp")

POSTGRES_DSN_VARIABLE = "L9_MEMORY_POSTGRES_DSN"
JSONRPC_VERSION = "2.0"
SERVER_INFO = {
    "name": "l9-graphite-memory",
    "version": PACKAGE_VERSION,
    "description": "Contract-governed bi-temporal memory service",
}
CAPABILITIES = {"tools": {"listChanged": False}}

#: Reuse outcomes that are not a recorded reuse (MEM-I4). Duplicate is not one:
#: the event is already recorded.
_REUSE_NOT_RECORDED = frozenset({MemoryReuseStatus.QUARANTINED, MemoryReuseStatus.REJECTED})


def _reuse_not_recorded(result: Any) -> bool:
    """True only for a ``memory.record_reuse`` receipt held or refused by admission."""

    return isinstance(result, MemoryReuseReceipt) and result.status in _REUSE_NOT_RECORDED


class MCPServer:
    """JSON-RPC dispatch shared by every MCP transport.

    ``protocol_versions`` is the transport's supported set, newest first.
    ``initialize`` echoes a requested version the set contains and otherwise
    answers with the newest. The stdio default is the single
    :data:`MCP_PROTOCOL_VERSION`, so stdio keeps answering exactly as it did.
    """

    def __init__(
        self,
        runtime: MemoryRuntime,
        *,
        protocol_versions: tuple[str, ...] = (MCP_PROTOCOL_VERSION,),
    ) -> None:
        if not protocol_versions:
            raise ValueError("an MCP transport must support at least one protocol version")
        self.runtime = runtime
        self.protocol_versions = protocol_versions
        self.tools = MCPToolApplication(
            runtime.service,
            runtime.graph_service,
            distill_ingest_root=runtime.settings.distill_ingest_root,
        )

    def negotiate(self, requested: Any) -> str:
        """The revision answered for a requested one (MCP lifecycle negotiation)."""

        if isinstance(requested, str) and requested in self.protocol_versions:
            return requested
        return self.protocol_versions[0]

    @staticmethod
    def response(request_id: Any, result: Any) -> dict[str, Any]:
        if hasattr(result, "model_dump"):
            result = result.model_dump(mode="json")
        return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "result": result}

    @staticmethod
    def error(
        request_id: Any, code: int, message: str, *, data: Any | None = None
    ) -> dict[str, Any]:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "error": error}

    def handle(self, request: dict[str, Any], principal: MemoryPrincipal) -> dict[str, Any] | None:
        # Imported here so this change stays inside handle(); errors is
        # already loaded by the module import above, so this costs a lookup.
        from l9_graphite_memory.errors import AuthorizationError

        def tool_error(exc: BaseException, failure: str) -> dict[str, Any]:
            # A tool execution failure is a tools/call result with isError
            # (MCP; operator decision D4), so the caller sees it as the tool's
            # own outcome. Refusals of the request itself (authentication,
            # authorization, envelope and params shape, unknown tool) stay
            # JSON-RPC errors. The text item is a JSON object naming the
            # exception type, its message and the failure class; the remote
            # client maps it back to the exception and failure kind it raised
            # when these were JSON-RPC errors (-32602 / -32010).
            body = {"error": type(exc).__name__, "message": str(exc), "failure": failure}
            return {"isError": True, "content": [{"type": "text", "text": json.dumps(body)}]}

        if "id" not in request:
            # A message without an id is a notification. JSON-RPC 2.0 and MCP
            # forbid any response to one, an error included, and none of the
            # methods served here has an effect worth taking unacknowledged.
            return None
        request_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params", {})
        if not isinstance(params, dict):
            return self.error(request_id, -32602, "params must be an object")
        if method == "initialize":
            return self.response(
                request_id,
                {
                    "protocolVersion": self.negotiate(params.get("protocolVersion")),
                    "capabilities": CAPABILITIES,
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return self.response(request_id, {"tools": tool_definitions_for(principal)})
        if method == "tools/call":

            def tools_call() -> dict[str, Any]:
                name = params.get("name")
                arguments = params.get("arguments", {})
                if not isinstance(name, str) or not name:
                    return self.error(request_id, -32602, "tool name is required")
                if not isinstance(arguments, dict):
                    return self.error(request_id, -32602, "tool arguments must be an object")
                try:
                    result = call_with_read_deadline(self.tools, principal, name, arguments)
                except KeyError as exc:
                    missing = exc.args[0] if exc.args else ""
                    if isinstance(missing, str) and missing.startswith("unknown tool:"):
                        return self.error(request_id, -32601, missing)
                    field = missing if isinstance(missing, str) else "argument"
                    return self.error(request_id, -32602, f"invalid params: missing {field}")
                except AuthenticationError as exc:
                    return self.error(request_id, -32001, str(exc))
                except AuthorizationError as exc:
                    return self.error(
                        request_id, -32010, str(exc), data={"type": type(exc).__name__}
                    )
                except L9MemoryError as exc:
                    return self.response(request_id, tool_error(exc, "tool_failure"))
                except (ValueError, TypeError) as exc:
                    return self.response(request_id, tool_error(exc, "invalid_request"))
                except Exception as exc:
                    log.exception("unhandled tool failure", extra={"tool": name})
                    return self.error(
                        request_id,
                        -32603,
                        "internal error",
                        data={"type": type(exc).__name__},
                    )
                tool_result: dict[str, Any] = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                result.model_dump(mode="json")
                                if hasattr(result, "model_dump")
                                else result,
                                indent=2,
                                default=str,
                            ),
                        }
                    ]
                }
                if _reuse_not_recorded(result):
                    # memory.record_reuse only (MEM-I4, CTO answer MEM-Q3): a
                    # quarantined or rejected reuse is the tool's own truthful
                    # outcome, not a success, so the result carries isError while
                    # the full receipt stays in content. It is not a tool failure
                    # and is not shaped like one; every other tool is unchanged.
                    tool_result["isError"] = True
                return self.response(request_id, tool_result)

            started = time.monotonic()
            reply = tools_call()
            log_tool_call(params.get("name"), principal, tool_call_status(reply), started)
            return reply
        if method == "ping":
            return self.response(request_id, {})
        return self.error(request_id, -32601, f"method not found: {method}")


# Tool handlers call MemoryService synchronously. A fixed pool keeps that work
# off the event loop so one slow tool cannot stall /healthz. The size is the
# backpressure limit: a full pool queues, it does not spawn another thread.
HTTP_TOOL_WORKERS = 8
_http_tool_executor: ThreadPoolExecutor | None = None


def _tool_executor() -> ThreadPoolExecutor:
    global _http_tool_executor
    if _http_tool_executor is None:
        _http_tool_executor = ThreadPoolExecutor(
            max_workers=HTTP_TOOL_WORKERS,
            thread_name_prefix="l9-mcp-tool",
        )
    return _http_tool_executor


async def await_blocking(func: Any, /, *args: Any) -> Any:
    """Run one synchronous MCP tool call on the bounded tool pool."""

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_tool_executor(), func, *args)


# --- MEM-HANG: no authenticated call waits without bound ---------------------
#
# Hosted 3.4.7 (2026-12-11) answered /readyz and unauthenticated /mcp at once
# while every authenticated call hung until a redeploy. Without C1 logs the
# root cause is unknown, so each unbounded wait on that path is bounded here:
# a tool call that outlives TOOL_TIMEOUT answers a JSON-RPC error, the methods
# that need no tool worker answer on the event loop, and a search or hydrate
# with no caller deadline runs under the server default one.

TOOL_TIMEOUT_ENV = "L9_MEMORY_TOOL_TIMEOUT_SECONDS"
DEFAULT_TOOL_TIMEOUT_SECONDS = 25.0
READ_DEADLINE_ENV = "L9_MEMORY_DEFAULT_READ_DEADLINE_MS"
DEFAULT_READ_DEADLINE_MS = 20_000
#: The largest ``deadline_ms`` a hydrate request accepts (MemoryHydrateRequest).
MAX_READ_DEADLINE_MS = 120_000
#: JSON-RPC code of a tool call that outlived the server timeout. The same code
#: as any other server-side failure of the call (``internal error``); the type
#: in ``data`` names it, and the remote client maps it to a tool failure.
TOOL_TIMEOUT_CODE = -32603
TOOL_TIMEOUT_TYPE = "ToolTimeoutError"
#: Methods that read no store and run no tool: answered on the event loop, so
#: a saturated tool pool can never stall the handshake or a keep-alive.
EVENT_LOOP_METHODS = frozenset({"initialize", "tools/list", "ping"})
#: Reads bounded by the server default deadline when the caller sets none.
SEARCH_TOOL = "memory.search"
HYDRATE_TOOL = "memory.hydrate"


def _env_number(name: str, default: float, *, maximum: float) -> float:
    """A positive number from the environment, or ``default`` when unset or invalid."""

    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        log.warning("ignoring a non-numeric setting", extra={"setting": name})
        return default
    if not 0 < value <= maximum:
        log.warning("ignoring an out-of-range setting", extra={"setting": name})
        return default
    return value


def tool_timeout_seconds() -> float:
    """How long one HTTP tool call may run before the caller gets an error."""

    return _env_number(TOOL_TIMEOUT_ENV, DEFAULT_TOOL_TIMEOUT_SECONDS, maximum=600.0)


def default_read_deadline_ms() -> int:
    """The deadline a search or hydrate runs under when the caller sends none."""

    return int(
        _env_number(
            READ_DEADLINE_ENV, float(DEFAULT_READ_DEADLINE_MS), maximum=MAX_READ_DEADLINE_MS
        )
    )


def call_with_read_deadline(
    tools: MCPToolApplication,
    principal: MemoryPrincipal,
    name: str,
    arguments: dict[str, Any],
) -> Any:
    """Run one tool; a search or hydrate without a deadline gets the default one.

    Hydrate takes its deadline as ``deadline_ms`` (it activates it itself, and
    reports an expiry as deferred). Search has no such argument, so the
    deadline is activated around the call: each store query is bounded by the
    time left, and an expired deadline is an error, never an empty success.
    """

    canonical = ALIASES.get(name, name)
    if canonical == HYDRATE_TOOL and arguments.get("deadline_ms") is None:
        arguments = {**arguments, "deadline_ms": default_read_deadline_ms()}
    elif canonical == SEARCH_TOOL:
        with active_deadline(Deadline.after_ms(default_read_deadline_ms())):
            return tools.call(principal, name, arguments)
    return tools.call(principal, name, arguments)


def _principal_type(principal: MemoryPrincipal | None) -> str:
    if principal is None:
        return "none"
    return principal.principal_type or principal.auth_method or "unknown"


def tool_call_status(reply: dict[str, Any] | None) -> str:
    """``ok``, ``tool_error`` (isError result) or ``error`` (JSON-RPC error)."""

    if not isinstance(reply, dict) or "error" in reply:
        return "error"
    result = reply.get("result")
    if isinstance(result, dict) and result.get("isError"):
        return "tool_error"
    return "ok"


class _OneLine:
    """Claims a call's single duration line for whichever side finishes first.

    A timed-out HTTP call answers on the event loop while its worker thread may
    still finish later; both would otherwise log. The first :meth:`take` wins.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._taken = False

    def take(self) -> bool:
        with self._lock:
            if self._taken:
                return False
            self._taken = True
            return True


#: The line claim of the HTTP call this worker thread is running, if any.
#: Stdio and direct ``handle`` calls carry none and always log.
_CALL_LINE: ContextVar[_OneLine | None] = ContextVar("l9_mcp_call_line", default=None)


def log_tool_call(
    name: Any, principal: MemoryPrincipal | None, status: str, started: float
) -> None:
    """One INFO line per tool call: tool, principal type, status, duration.

    No arguments, results, identities or credentials are logged. A worker that
    finishes after its HTTP call already timed out logs nothing: the timeout
    line was that call's one line.
    """

    line = _CALL_LINE.get()
    if line is not None and not line.take():
        return
    _emit_tool_line(name, principal, status, started)


def _emit_tool_line(
    name: Any, principal: MemoryPrincipal | None, status: str, started: float
) -> None:
    log.info(
        "mcp tool call",
        extra={
            "tool": name if isinstance(name, str) else "",
            "principal_type": _principal_type(principal),
            "status": status,
            "duration_ms": round((time.monotonic() - started) * 1000.0),
        },
    )


def _handle_with_line(
    server: MCPServer, body: dict[str, Any], principal: MemoryPrincipal, line: _OneLine
) -> dict[str, Any] | None:
    """Run ``server.handle`` on a worker with this call's line claim active."""

    token = _CALL_LINE.set(line)
    try:
        return server.handle(body, principal)
    finally:
        _CALL_LINE.reset(token)


async def dispatch_http(
    server: MCPServer, body: dict[str, Any], principal: MemoryPrincipal
) -> dict[str, Any] | None:
    """Answer one JSON-RPC request within a bound.

    ``initialize``, ``tools/list`` and ``ping`` answer on the event loop. A
    tool call runs on the bounded pool and, past :func:`tool_timeout_seconds`,
    answers a JSON-RPC error instead of holding the request. The worker thread
    is not interrupted (Python cannot stop it); the call may still finish, so
    its outcome is unknown, and a write is retried with the same
    ``idempotency_key``.
    """

    if body.get("method") in EVENT_LOOP_METHODS:
        return server.handle(body, principal)
    timeout = tool_timeout_seconds()
    started = time.monotonic()
    line = _OneLine()
    try:
        return await asyncio.wait_for(
            await_blocking(_handle_with_line, server, body, principal, line), timeout
        )
    except (asyncio.TimeoutError, TimeoutError):
        params = body.get("params")
        name = params.get("name") if isinstance(params, dict) else None
        if line.take():
            _emit_tool_line(name, principal, "timeout", started)
        return server.error(
            body.get("id"),
            TOOL_TIMEOUT_CODE,
            f"tool timed out after {timeout:g}s; the call may still complete, so its outcome "
            "is unknown (retry a write with the same idempotency_key)",
            data={"type": TOOL_TIMEOUT_TYPE, "timeout_seconds": timeout},
        )


# /healthz and /readyz run on their own pool. Sharing the tool pool would queue
# a liveness probe behind saturated tool calls and could restart the container
# exactly when it is under load.
HTTP_HEALTH_WORKERS = 2
_http_health_executor: ThreadPoolExecutor | None = None


def _health_executor() -> ThreadPoolExecutor:
    global _http_health_executor
    if _http_health_executor is None:
        _http_health_executor = ThreadPoolExecutor(
            max_workers=HTTP_HEALTH_WORKERS,
            thread_name_prefix="l9-mcp-health",
        )
    return _http_health_executor


async def await_health(func: Any, /, *args: Any) -> Any:
    """Run one synchronous health call off the loop, independent of tool load."""

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_health_executor(), func, *args)


# OAuth access-token validation runs on its own pool. Verifying a signature is
# quick, but the first token, an unknown key id and an expired key cache each
# read the issuer's keys over the network, and that wait must stall neither
# the event loop nor a tool call. A full pool queues; it does not grow.
HTTP_AUTH_WORKERS = 4
_http_auth_executor: ThreadPoolExecutor | None = None


def _auth_executor() -> ThreadPoolExecutor:
    global _http_auth_executor
    if _http_auth_executor is None:
        _http_auth_executor = ThreadPoolExecutor(
            max_workers=HTTP_AUTH_WORKERS,
            thread_name_prefix="l9-mcp-auth",
        )
    return _http_auth_executor


async def await_authentication(func: Any, /, *args: Any) -> Any:
    """Run one synchronous access-token validation off the event loop."""

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_auth_executor(), func, *args)


def _agents_door_env(name: str) -> str:
    """A variable the agents door requires once its secret is set."""

    value = os.environ.get(name, "").strip()
    if not value:
        raise AuthenticationError(f"L9_MEMORY_AGENTS_DOOR_SECRET is set but {name} is missing")
    return value


def _human_door_principal(settings: MemorySettings) -> MemoryPrincipal | None:
    """Tier 1 — the local-stdio human door, a presence flag (ADR-083, D6).

    ``L9_MEMORY_HUMAN_DOOR_SECRET`` is a presence flag, not a secret that is
    checked: when it is set and non-empty this local stdio process serves the
    administrator principal. Its value is never compared with anything a
    caller sends, so it authenticates no one; the trust boundary is who can
    start the stdio process with that environment. The HTTP transport never
    consults it (``_http_local_principal`` and the HTTP auth modes do not call
    this function), so the door is unreachable over HTTP.
    """

    if not os.environ.get("L9_MEMORY_HUMAN_DOOR_SECRET", "").strip():
        return None
    return MemoryPrincipal(
        principal_id="human",
        tenant_id=settings.local_tenant_id,
        organization_id=settings.local_organization_id,
        workspace_id=settings.local_workspace_id,
        user_id=settings.local_user_id or "human",
        agent_id="human",
        roles=("admin", "local-operator"),
        read_namespaces=("*",),
        write_namespaces=("*",),
        promote_namespaces=("*",),
        is_admin=True,
        auth_method="stdio-human-door",
    )


def _agent_door_principal(settings: MemorySettings) -> MemoryPrincipal | None:
    """Tier 2 — a signed agent assertion verified against a configured key.

    ``L9_MEMORY_AGENTS_DOOR_SECRET`` being set makes every other variable
    mandatory, including the canonical identity assertion and its HMAC. A
    half-configured door fails loudly rather than falling through to the
    weaker local fallback, which would be a silent downgrade of the trust
    model.

    Order: verify the signed-agent token, then the canonical identity
    assertion against that agent's key, then load the grant. The identity
    assertion is evidence that the actor resolution matches the authenticated
    agent id. It does not grant roles or namespaces.
    """

    if not os.environ.get("L9_MEMORY_AGENTS_DOOR_SECRET", "").strip():
        return None

    assertion = _agents_door_env("L9_MEMORY_AGENT_ASSERTION")
    # Key material is typed before any assertion is checked against it: hmac
    # raises TypeError for a non-string key, which is not an authentication
    # outcome and would leave the door as an unhandled error.
    keys_by_agent_id = signing_keys_from_config(
        _json_object(
            _agents_door_env("L9_MEMORY_AGENT_SIGNING_KEYS_JSON"),
            "L9_MEMORY_AGENT_SIGNING_KEYS_JSON",
        )
    )
    agent_id = verify_assertion(assertion, keys_by_agent_id)
    verify_canonical_identity_assertion(
        _json_object(
            _agents_door_env("L9_MEMORY_IDENTITY_ASSERTION_JSON"),
            "L9_MEMORY_IDENTITY_ASSERTION_JSON",
        ),
        supplied_hmac=_agents_door_env("L9_MEMORY_IDENTITY_ASSERTION_HMAC"),
        agent_id=agent_id,
        signing_key=keys_by_agent_id[agent_id],
    )

    grants_map = _json_object(
        _agents_door_env("L9_MEMORY_AGENT_GRANTS_JSON"),
        "L9_MEMORY_AGENT_GRANTS_JSON",
    )
    # Typed at the trust boundary rather than coerced. Every claim below is now
    # a validated field: `is_admin` can only become True from a real boolean,
    # where `bool(grants.get("is_admin"))` made the string "false" an
    # administrator, and a malformed namespace or roles value is an error
    # instead of a silently empty grant.
    grant = agent_grant_from_config(agent_id, grants_map.get(agent_id))

    return agent_principal(settings, agent_id, grant, auth_method="stdio-agent-assertion")


def _door_principal(settings: MemorySettings) -> MemoryPrincipal | None:
    """The principal from a configured door, or ``None`` to fall through.

    Tier 1 is the human door, Tier 2 the signed agent door; each is a function
    above, because one body doing environment parsing, JSON decoding,
    signature verification and grant construction for two trust tiers is hard
    to read in exactly the place where reading it matters most.

    Both tiers read their claims from the environment, so they are resolved
    once and do not vary per request. ``None`` means Tier 3 — the local
    operator fallback, whose claims come from repository identity and are
    resolved once, server-side, by :class:`StdioPrincipalResolver`.
    """

    return _human_door_principal(settings) or _agent_door_principal(settings)


def _stdio_principal(settings: MemorySettings) -> MemoryPrincipal:
    """The stdio principal: a door principal, else the Tier 3 cwd principal.

    Every claim is established server-side, from the environment (Tiers 1/2)
    or from the repository the process runs in plus any operator-configured
    ``local_*_namespaces`` (Tier 3). No request data is consulted (ADR-006).
    """

    principal = _door_principal(settings)
    if principal is not None:
        return principal
    _, local = resolve_local_context(settings)
    return local.model_copy(update={"auth_method": "stdio-local"})


def _http_local_principal(settings: MemorySettings) -> MemoryPrincipal:
    """The auth-disabled HTTP principal: the signed agent door, else Tier 3.

    The signed agent is served over HTTP here, so an administrator grant is
    refused at startup exactly as signed-agent mode refuses it: reaching a
    loopback port does not make a process the human administrator.
    """

    principal = _agent_door_principal(settings)
    if principal is not None:
        if principal.is_admin:
            raise administrator_grant_refusal(principal.agent_id or principal.principal_id)
        return principal
    _, local = resolve_local_context(settings)
    return local


class StdioPrincipalResolver:
    """Resolve the principal a local transport serves every request under.

    Claims are fixed before the first request is read. Tiers 1 and 2 come from
    the environment and are verified eagerly, so a misconfigured door fails at
    startup. Tier 3 comes from the process's repository identity (cwd) or the
    operator-configured ``local_*_namespaces`` ceiling.

    ``for_request`` deliberately ignores the request. A requested namespace is
    an address that MemoryService checks against these claims; it must never
    produce the claim it is checked against (ADR-006, ADR-083). A registered
    repository slug is a namespace hint and grants nothing. Multi-root agent
    writes use the signed Tier 2 grant map; a multi-root local operator lists
    its roots in ``local_*_namespaces``.
    """

    def __init__(self, settings: MemorySettings) -> None:
        self._settings = settings
        self._door = _door_principal(settings)
        self._principal = self._door or _stdio_principal(settings)

    @property
    def door_principal(self) -> MemoryPrincipal | None:
        """The static Tier 1/Tier 2 principal, or ``None`` when on Tier 3."""

        return self._door

    @property
    def principal(self) -> MemoryPrincipal:
        """The one principal every request on this transport is served under."""

        return self._principal

    def for_request(self, request: dict[str, Any]) -> MemoryPrincipal:
        del request  # authority is never derived from request data
        return self._principal


def _write_json_line(obj: Any) -> None:
    """Write a JSON-RPC response line to stdout."""
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def run_stdio(runtime: MemoryRuntime) -> int:
    server = MCPServer(runtime)
    principals = StdioPrincipalResolver(runtime.settings)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_json_line(server.error(None, -32700, f"parse error: {exc}"))
            continue
        if not isinstance(decoded, dict):
            _write_json_line(server.error(None, -32600, "batch requests are not supported"))
            continue
        try:
            principal = principals.for_request(decoded)
        except AuthenticationError as exc:
            _write_json_line(server.error(decoded.get("id"), -32001, str(exc)))
            continue
        response = server.handle(decoded, principal)
        if response is not None:
            _write_json_line(response)
    return 0


# --- Streamable HTTP (ADR-098) ---------------------------------------------
# A stateless Streamable HTTP endpoint: one JSON-RPC message per POST, a JSON
# body for each request, 202 for each notification or client response, no
# server-initiated SSE stream and no MCP-Session-Id.

MCP_ENDPOINT_PATHS = ("/mcp", "/mcp/")
# The one endpoint an OAuth deployment serves (ADR-102). A token is bound to
# the resource a client derives from the URL it connects to, so two spellings
# of the endpoint would be two resources. The canonical one is the path of
# MEMORY_RESOURCE_IDENTIFIER, without a trailing slash; "/mcp/" is refused.
MCP_CANONICAL_ENDPOINT_PATH = MCP_ENDPOINT_PATHS[0]
# What a server must assume when MCP-Protocol-Version is absent and nothing
# else identifies the revision. It is not in HTTP_MCP_PROTOCOL_VERSIONS, so
# such a request is refused with 400 instead of being served unversioned.
HTTP_ASSUMED_PROTOCOL_VERSION = "2025-03-26"
HTTP_MAX_BODY_BYTES = 4 * 1024 * 1024
WWW_AUTHENTICATE_REALM = 'Bearer realm="l9-graphite-memory"'
# Query parameters that look like credentials. The spec forbids tokens in the
# URI, so a request carrying one is refused before it is authenticated and is
# never echoed back.
CREDENTIAL_QUERY_PARAMETERS = frozenset(
    {
        "access_token",
        "token",
        "authorization",
        "assertion",
        "api_key",
        "apikey",
        "identity_assertion",
        "identity_assertion_hmac",
    }
)
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class _InvalidMessage(ValueError):
    """The POST body is JSON but not a valid single MCP JSON-RPC message."""


def _transport_error(
    status: int,
    code: int,
    message: str,
    *,
    data: Any | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """An HTTP error whose body is a JSON-RPC error response without an ``id``."""

    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return JSONResponse(
        status_code=status,
        content={"jsonrpc": JSONRPC_VERSION, "error": error},
        headers=headers,
    )


def _accepted_media_types(header: str | None) -> set[str]:
    """Media ranges an Accept header admits; a range with ``q=0`` is refused."""

    admitted: set[str] = set()
    for item in (header or "").split(","):
        media, *parameters = item.split(";")
        media = media.strip().lower()
        if not media:
            continue
        refused = False
        for parameter in parameters:
            name, _, value = parameter.partition("=")
            if name.strip().lower() == "q":
                try:
                    refused = float(value.strip()) <= 0
                except ValueError:
                    refused = True
        if not refused:
            admitted.add(media)
    return admitted


def _admits(admitted: set[str], media_type: str) -> bool:
    family = media_type.split("/", 1)[0]
    return bool(admitted & {media_type, f"{family}/*", "*/*"})


def _classify_message(message: dict[str, Any]) -> str:
    """``request``, ``notification`` or ``response``; raise for anything else."""

    if message.get("jsonrpc") != JSONRPC_VERSION:
        raise _InvalidMessage('jsonrpc must be "2.0"')
    has_id = "id" in message
    if has_id:
        message_id = message["id"]
        if isinstance(message_id, bool) or not isinstance(message_id, (str, int)):
            raise _InvalidMessage("id must be a string or an integer")
    if "method" in message:
        method = message["method"]
        if not isinstance(method, str) or not method:
            raise _InvalidMessage("method must be a non-empty string")
        if not has_id:
            return "notification"
        if method.startswith("notifications/"):
            raise _InvalidMessage("a notification must not carry an id")
        return "request"
    if has_id and (("result" in message) != ("error" in message)):
        return "response"
    raise _InvalidMessage("message is neither a request, a notification, nor a response")


def _origin_allowed(origin: str | None, allowed: tuple[str, ...]) -> bool:
    if origin is None:
        return True
    return origin.strip().rstrip("/").lower() in {
        item.strip().rstrip("/").lower() for item in allowed
    }


def require_identity_authority_receipt() -> None:
    """Refuse to start a door that verifies canonical identity without its receipt.

    Every canonical identity assertion is bound to the operator-pinned
    projection receipt (ADR-083, 2026-12-01). A signed-agent server started
    without a valid one would refuse every agent request, so it stops here
    instead. The stdio agents door already resolves at startup and refuses the
    same way.
    """

    try:
        load_identity_authority_receipt()
    except AuthenticationError as exc:
        raise ConfigurationError(f"signed-agent identity cannot start: {exc}") from exc


def create_http_app(runtime: MemoryRuntime) -> Any:
    try:
        from fastapi import FastAPI
    except ImportError as exc:
        raise RuntimeError(
            "HTTP server dependencies missing; install l9-graphite-memory[server]"
        ) from exc

    settings = runtime.settings
    if settings.http_auth_mode == "signed-agent" and not settings.http_auth_required:
        raise ConfigurationError(
            "http_auth_mode=signed-agent requires http_auth_required=true; "
            "an unauthenticated transport cannot establish an agent identity"
        )
    if settings.http_auth_mode == OAUTH_AUTH_METHOD and not settings.http_auth_required:
        raise ConfigurationError(
            f"http_auth_mode={OAUTH_AUTH_METHOD} requires http_auth_required=true; "
            "an unauthenticated transport validates no access token"
        )
    # OAuth mode reads the issuer and the subject grants once, so a missing
    # issuer, a non-https issuer or a malformed grant stops the server before
    # it serves. The issuer's keys are read on the first token, not here.
    oauth_server = (
        OAuthResourceServer.from_environment(settings)
        if settings.http_auth_mode == OAUTH_AUTH_METHOD
        else None
    )
    authenticator = TokenAuthenticator(settings.auth_tokens)
    # Signed-agent mode loads the agent key and grant registry once, so a
    # missing or malformed registry stops the server before it serves.
    agent_authenticator = (
        SignedAgentAuthenticator.from_environment(settings)
        if settings.http_auth_required and settings.http_auth_mode == "signed-agent"
        else None
    )
    if agent_authenticator is not None:
        require_identity_authority_receipt()
    server = MCPServer(runtime, protocol_versions=HTTP_MCP_PROTOCOL_VERSIONS)
    # Auth-disabled HTTP is the local trust model, established server-side
    # before any body is read and never wider than stdio. It is never the
    # human door: that tier belongs to the process holding the secret, not to
    # every local process able to reach a loopback port (ADR-098).
    local_principal = (
        None
        if settings.http_auth_required
        else _http_local_principal(settings).model_copy(
            update={"auth_method": "http-auth-disabled"}
        )
    )
    app = FastAPI(title="L9 Graphite Memory", version=PACKAGE_VERSION)

    async def principal_for(request: Request) -> MemoryPrincipal:
        """Authenticate this request on its own evidence; nothing carries over."""

        if local_principal is not None:
            return local_principal
        if oauth_server is not None:
            # The only door in OAuth mode: a refusal here is the answer, and
            # neither the signed-agent nor the bearer verifier is consulted.
            principal: MemoryPrincipal = await await_authentication(
                oauth_server.authenticate, request.headers.get("Authorization")
            )
            return principal
        if agent_authenticator is not None:
            return agent_authenticator.authenticate(
                authorization=request.headers.get("Authorization"),
                identity_assertion=request.headers.get(IDENTITY_ASSERTION_HEADER),
                identity_assertion_hmac=request.headers.get(IDENTITY_ASSERTION_HMAC_HEADER),
            )
        return authenticator.authenticate(request.headers.get("Authorization"))

    def refuse_origin(request: Request) -> Any | None:
        if _origin_allowed(request.headers.get("Origin"), settings.http_allowed_origins):
            return None
        return _transport_error(403, -32600, "forbidden Origin")

    def protocol_refusal(request: Request, message: dict[str, Any], kind: str) -> Any | None:
        header = request.headers.get("MCP-Protocol-Version")
        if header is None and kind == "request" and message["method"] == "initialize":
            return None  # initialize negotiates the revision in its body
        requested = HTTP_ASSUMED_PROTOCOL_VERSION if header is None else header.strip()
        if requested in HTTP_MCP_PROTOCOL_VERSIONS:
            return None
        reason = (
            "MCP-Protocol-Version header is missing; assumed "
            f"{HTTP_ASSUMED_PROTOCOL_VERSION}, which this server does not support"
            if header is None
            else "unsupported MCP-Protocol-Version"
        )
        return _transport_error(
            400,
            -32600,
            reason,
            data={"supported": list(HTTP_MCP_PROTOCOL_VERSIONS), "requested": requested},
        )

    def method_not_allowed(request: Request) -> Any:
        refused = refuse_origin(request)
        if refused is not None:
            return refused
        # No standalone server-to-client SSE stream and no session to delete.
        return _transport_error(
            405, -32600, "method not allowed; use POST", headers={"Allow": "POST"}
        )

    async def mcp_endpoint(request: Request) -> Any:
        refused = refuse_origin(request)
        if refused is not None:
            return refused
        if CREDENTIAL_QUERY_PARAMETERS & {key.lower() for key in request.query_params}:
            return _transport_error(400, -32600, "credentials must not be sent in the URL")
        try:
            principal = await principal_for(request)
        except AuthenticationError as exc:
            challenge = WWW_AUTHENTICATE_REALM
            if oauth_server is not None:
                # RFC 9728 section 5.1: where the client finds the
                # authorization server for this resource.
                challenge += f', resource_metadata="{PROTECTED_RESOURCE_METADATA_URL}"'
            if request.headers.get("Authorization"):
                challenge += ', error="invalid_token"'
            return _transport_error(401, -32001, str(exc), headers={"WWW-Authenticate": challenge})
        content_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return _transport_error(415, -32600, "Content-Type must be application/json")
        admitted = _accepted_media_types(request.headers.get("Accept"))
        if not (_admits(admitted, "application/json") and _admits(admitted, "text/event-stream")):
            return _transport_error(
                406, -32600, "Accept must list both application/json and text/event-stream"
            )
        declared_length = request.headers.get("Content-Length", "")
        if declared_length.isdigit() and int(declared_length) > HTTP_MAX_BODY_BYTES:
            return _transport_error(413, -32600, "request body is too large")
        # Read incrementally so a chunked body is refused at the limit
        # instead of being buffered whole first.
        chunks: list[bytes] = []
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > HTTP_MAX_BODY_BYTES:
                return _transport_error(413, -32600, "request body is too large")
            chunks.append(chunk)
        try:
            body = json.loads(b"".join(chunks), parse_constant=_reject_json_constant)
        except (ValueError, RecursionError) as exc:  # JSONDecodeError, UnicodeDecodeError
            return _transport_error(400, -32700, f"parse error: {type(exc).__name__}")
        if not isinstance(body, dict):
            return _transport_error(400, -32600, "the body must be one JSON-RPC message")
        try:
            kind = _classify_message(body)
        except _InvalidMessage as exc:
            return _transport_error(400, -32600, f"invalid request: {exc}")
        refused = protocol_refusal(request, body, kind)
        if refused is not None:
            return refused
        if kind != "request":
            # A stateless server has nothing to update for a notification or
            # a client response; accepting it is the whole contract.
            return Response(status_code=202)
        return JSONResponse(content=await dispatch_http(server, body, principal))

    def noncanonical_endpoint(request: Request) -> Any:
        refused = refuse_origin(request)
        if refused is not None:
            return refused
        return _transport_error(
            404,
            -32600,
            f"not an MCP endpoint; connect to {MCP_CANONICAL_ENDPOINT_PATH} without a "
            f"trailing slash (resource {MEMORY_RESOURCE_IDENTIFIER})",
        )

    served_paths = MCP_ENDPOINT_PATHS if oauth_server is None else (MCP_CANONICAL_ENDPOINT_PATH,)
    for path in served_paths:
        app.add_api_route(path, mcp_endpoint, methods=["POST"])
        app.add_api_route(path, method_not_allowed, methods=["GET", "DELETE"])
    if oauth_server is not None:
        for path in MCP_ENDPOINT_PATHS:
            if path not in served_paths:
                # Every method: the spelling is not an endpoint at all, so no
                # verb may answer 405 and suggest another one would work.
                app.add_api_route(
                    path,
                    noncanonical_endpoint,
                    methods=["POST", "GET", "DELETE", "PUT", "PATCH", "OPTIONS", "HEAD"],
                )
        resource_metadata = oauth_server.metadata

        def protected_resource_metadata() -> Any:
            # Unauthenticated by design: a client reads it to learn where to
            # obtain the token it does not have yet (RFC 9728).
            return JSONResponse(content=resource_metadata)

        app.add_api_route(
            PROTECTED_RESOURCE_METADATA_PATH, protected_resource_metadata, methods=["GET"]
        )

    # Both probes are unauthenticated, so their bodies are public: built by
    # allowlist in public_probe, never a dump of the internal report (U-011).
    # The full report is the authenticated memory.health tool's.
    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        report = await await_health(runtime.service.health)
        code = 200 if report.status.value != "failed" else 503
        return JSONResponse(status_code=code, content=public_health(report))

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        # Every capability family is probed on its own evidence (ADR-097):
        # canonical always gates; a projection gates only through an active
        # target declared required (D3), and graph and active memory gate only
        # when the deployment marks them required.
        readiness = await runtime.readiness()
        health = await await_health(runtime.service.health)
        content = public_readiness(
            health,
            readiness,
            graph_present=runtime.graph_service is not None,
            projection_runtime=runtime.settings.projection_runtime,
        )
        return JSONResponse(status_code=200 if readiness.ready else 503, content=content)

    return app


def run_http(runtime: MemoryRuntime, *, host: str, port: int) -> int:
    settings = runtime.settings
    if settings.http_auth_required and settings.http_auth_mode == "bearer":
        if not settings.auth_tokens:
            raise ConfigurationError(
                "HTTP authentication is required but no L9_MEMORY_AUTH_TOKENS_JSON or file is configured"
            )
        log.info(
            "HTTP bearer mode serves configured service principals; remote agent "
            "identity requires L9_MEMORY_HTTP_AUTH_MODE=signed-agent (ADR-098)"
        )
    if not settings.http_auth_required and host not in _LOOPBACK_HOSTS:
        raise ConfigurationError("authentication may only be disabled on a loopback bind address")
    if host not in _LOOPBACK_HOSTS:
        log.warning(
            "serving MCP on a non-loopback address: terminate TLS in front of it; "
            "the remote credentials are bearer-equivalent until they expire"
        )
    http_server(runtime, host=host, port=port).run()
    return 0


def _reject_json_constant(name: str) -> Any:
    """``NaN`` and ``Infinity`` are not JSON (RFC 8259); refuse them as a parse error."""

    raise ValueError(f"non-JSON constant {name}")


class QueryRedactingAccessFilter(logging.Filter):
    """Drop the query string from uvicorn access-log request lines.

    A request carrying a credential in its query string is refused, but the
    access log would still record the full URL, credential included. Logging
    the path alone keeps the request visible without the secret.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            path = args[2].split("?", 1)[0]
            record.args = (*args[:2], path, *args[3:])
        return True


def http_server(runtime: MemoryRuntime, *, host: str, port: int) -> Any:
    """Build the uvicorn server for the HTTP transport.

    ``uvicorn.Config`` configures logging when constructed, so the access-log
    filter is attached after it and survives into ``Server.run``.
    """

    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("uvicorn is missing; install l9-graphite-memory[server]") from exc
    config = uvicorn.Config(
        create_http_app(runtime),
        host=host,
        port=port,
        log_level=runtime.settings.log_level.lower(),
    )
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, QueryRedactingAccessFilter) for f in access.filters):
        access.addFilter(QueryRedactingAccessFilter())
    return uvicorn.Server(config)


def _startup_refusal(exc: StoreError) -> str:
    """Why the canonical store refused startup, without the value that failed.

    Names the variable and the class of failure. The driver's text (which
    quotes the DSN, or its host, port and user) is never printed: a connection
    failure is reported by class alone, any other store failure through the
    shared redaction path (U-011).
    """

    if isinstance(exc, StoreConnectionError):
        kind = {
            "ProgrammingError": "the DSN is malformed",
            "OperationalError": "the database is unreachable or refused the connection",
        }.get(exc.driver_error, "the connection could not be opened")
        return (
            f"l9-memory-server: cannot start: postgres connection failed "
            f"({exc.driver_error}): {kind}; check {POSTGRES_DSN_VARIABLE}"
        )
    detail = redact_connection_error(str(exc), os.environ.get(POSTGRES_DSN_VARIABLE))
    return f"l9-memory-server: cannot start: canonical store failed: {detail}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="L9 Graphite Memory MCP server")
    parser.add_argument("--transport", choices=["stdio", "http", "sse"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8200)
    parser.add_argument("--config", default=None)
    args = parser.parse_args(argv)

    load_secrets_sync()
    try:
        runtime = build_runtime(args.config)
    except StoreError as exc:
        sys.stderr.write(_startup_refusal(exc) + "\n")
        return 70
    configure_logging(runtime.settings.log_level, json_output=runtime.settings.json_logs)
    try:
        if args.transport == "stdio":
            return run_stdio(runtime)
        if args.transport == "sse":
            log.warning(
                "transport name 'sse' is retained as an HTTP compatibility alias; use --transport http"
            )
        return run_http(runtime, host=args.host, port=args.port)
    finally:
        runtime.close()


if __name__ == "__main__":
    raise SystemExit(main())
