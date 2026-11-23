"""Shared fixtures for the L3-MCP regression tests (no network)."""

from __future__ import annotations

import io
import json
import urllib.error
from collections.abc import Callable
from email.message import Message
from typing import Any

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.remote_client import AgentCredentials, RemoteMemoryClient
from l9_graphite_memory.runtime import MemoryRuntime
from l9_graphite_memory.server import MCPServer
from l9_graphite_memory.services import MemoryService

NOW = 1_800_000_000
ASSERTION = f"cursor.{NOW + 600}.{'ab' * 16}.{'cd' * 32}"
IDENTITY = {"schema": "l9.identity-assertion/v1", "assertion_digest": "sha256:" + "e" * 64}
PRINCIPAL = MemoryPrincipal(
    principal_id="agent",
    tenant_id="tenant",
    auth_method="signed-agent",
    write_namespaces=("repo",),
    read_namespaces=("repo",),
)


def agent_credentials() -> AgentCredentials:
    return AgentCredentials(
        agent_assertion=ASSERTION, identity_assertion=IDENTITY, identity_assertion_hmac="f" * 64
    )


def server_raising(exc: BaseException) -> MCPServer:
    """A server whose ``memory.health`` handler raises ``exc``."""

    service = MemoryService(InMemoryRecordStore(), NullProjection())

    def raising(*_args: Any, **_kwargs: Any) -> Any:
        raise exc

    service.health = raising  # type: ignore[method-assign]
    # The runtime port includes settings. A missing distill root stays None.
    return MCPServer(MemoryRuntime(settings=MemorySettings(), service=service))


def call(server: MCPServer, name: str, arguments: dict[str, Any], **extra: Any) -> Any:
    message: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
        **extra,
    }
    return server.handle(message, PRINCIPAL)


class _Response:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self._body = body

    def read(self, _limit: int = -1) -> bytes:
        return self._body

    def __enter__(self) -> _Response:  # noqa: PYI034 -- a test double, never subclassed
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


class FakeOpener:
    """Stands in for the urllib opener: records requests, scripts answers."""

    def __init__(self, answer: Callable[[dict[str, Any]], Any]) -> None:
        self.answer = answer
        self.requests: list[tuple[dict[str, str], dict[str, Any]]] = []

    def open(self, request: Any, timeout: float) -> _Response:
        message = json.loads(request.data)
        self.requests.append((dict(request.header_items()), message))
        answer = self.answer(message)
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, int):
            raise urllib.error.HTTPError(
                request.full_url, answer, "error", Message(), io.BytesIO(b"{}")
            )
        return _Response(200, json.dumps(answer).encode("utf-8"))


def tool_result(payload: Any) -> Callable[[dict[str, Any]], Any]:
    def build(message: dict[str, Any]) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {"content": [{"type": "text", "text": json.dumps(payload)}]},
        }

    return build


def connected(client: RemoteMemoryClient, opener: FakeOpener) -> RemoteMemoryClient:
    """Skip the capability handshake: these tests pin one tools/call."""

    client._opener = opener  # type: ignore[assignment]
    client.protocol_version = "2025-11-25"
    client.server_capabilities = object()  # type: ignore[assignment]
    return client
