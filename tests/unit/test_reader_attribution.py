"""Every canonical read names its reader (campaign memory-last-mile-v1, G4).

A read used to leave no trace of who read. ``MemoryService`` now emits one
``l9.memory.access`` line per get, search and hydrate. These tests prove the
line names the reading actor, lists the records served (whose provenance names
the writer), and carries no token, subject, client id or other caller
identity. The service path is covered directly; the local signed-agent door
and the OAuth door are covered over a real socket, where they reach it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryPrincipal,
    MemorySearchRequest,
)
from l9_graphite_memory.contracts.identity import (
    HOOK_AUTH_METHOD,
    HOOK_PRINCIPAL_TYPE,
    HookEnvelope,
)
from l9_graphite_memory.errors import AuthorizationError, StoreError
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.observability.logging import ACCESS_LOGGER_NAME, READ_EVENT, JsonFormatter
from l9_graphite_memory.services import MemoryService

NAMESPACE = "repo-a"
REPOSITORY = "Quantum-L9/l9-graphiti-memory"


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    return service


def _principal(agent_id: str | None, **overrides: Any) -> MemoryPrincipal:
    values: dict[str, Any] = {
        "principal_id": f"subject-of-{agent_id}",
        "tenant_id": "l9",
        "organization_id": "quantum-l9",
        "workspace_id": "l9-workspace",
        "user_id": "person-identifier-0001",
        "agent_id": agent_id,
        "read_namespaces": (NAMESPACE,),
        "write_namespaces": (NAMESPACE,),
        "auth_method": "signed-agent",
    }
    values.update(overrides)
    return MemoryPrincipal(**values)


def _write(service: MemoryService, writer: MemoryPrincipal, content: str) -> UUID:
    receipt = MCPToolApplication(service).call(
        writer,
        "memory.write_agent",
        {"namespace": NAMESPACE, "repository": REPOSITORY, "content": content},
    )
    assert receipt.status.value == "admitted", receipt
    assert receipt.record_id is not None
    return UUID(str(receipt.record_id))


def _lines(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    """The access lines, exactly as the JSON formatter would emit them."""

    formatter = JsonFormatter()
    return [
        json.loads(formatter.format(record))
        for record in caplog.records
        if record.name == ACCESS_LOGGER_NAME
    ]


def _assert_no_caller_identity(line: dict[str, Any], *secrets: str) -> None:
    text = json.dumps(line)
    for forbidden in ("principal_id", "user_id", "oauth_client_id", "subject", "token"):
        assert forbidden not in line, line
    for secret in secrets:
        assert secret not in text, (secret, line)


@pytest.fixture
def access(caplog: pytest.LogCaptureFixture) -> Iterator[pytest.LogCaptureFixture]:
    caplog.set_level(logging.INFO, logger=ACCESS_LOGGER_NAME)
    yield caplog


# --- the service path (SDK, CLI and every door end here) ----------------------


def test_a_search_names_its_reader_and_the_records_served(access) -> None:
    service = _service()
    nonce = f"attribution-{uuid4().hex}"
    record_id = _write(service, _principal("claude-code"), f"written by claude {nonce}")
    reader = _principal("cursor", surface_ref="l9.surface-registry/global@1#cursor-ide")
    access.clear()

    receipt = service.search(reader, MemorySearchRequest(query=nonce, namespaces=(NAMESPACE,)))

    assert [hit.record.record_id for hit in receipt.hits] == [record_id]
    assert receipt.hits[0].record.provenance.source_agent_id == "claude-code"
    (line,) = _lines(access)
    assert line["event"] == READ_EVENT
    assert line["operation"] == "search" and line["outcome"] == "served"
    assert line["reader_agent_id"] == "cursor"
    assert line["reader_surface_ref"] == "l9.surface-registry/global@1#cursor-ide"
    assert line["namespaces"] == [NAMESPACE]
    assert line["record_ids"] == [str(record_id)] and line["record_count"] == 1
    assert line["receipt_id"] == str(receipt.receipt_id)
    _assert_no_caller_identity(line, reader.principal_id, "person-identifier-0001", nonce)


def test_a_get_names_its_reader(access) -> None:
    service = _service()
    record_id = _write(service, _principal("claude-code"), "a record to fetch")
    access.clear()

    record = service.get(_principal("codex"), record_id)

    assert record is not None and record.provenance.source_agent_id == "claude-code"
    (line,) = _lines(access)
    assert (line["operation"], line["outcome"]) == ("get", "served")
    assert line["reader_agent_id"] == "codex" and line["reader_surface_ref"] is None
    assert line["record_ids"] == [str(record_id)] and line["namespaces"] == [NAMESPACE]
    _assert_no_caller_identity(line, "subject-of-codex", "person-identifier-0001")


def test_a_missing_record_is_logged_as_not_found(access) -> None:
    assert _service().get(_principal("cursor"), uuid4()) is None
    (line,) = _lines(access)
    assert (line["operation"], line["outcome"]) == ("get", "not_found")
    assert line["reader_agent_id"] == "cursor" and line["record_ids"] == []


def test_a_refused_read_is_logged_as_denied_and_still_refused(access) -> None:
    service = _service()
    record_id = _write(service, _principal("claude-code"), "not for strangers")
    stranger = _principal("manus", read_namespaces=(), write_namespaces=())
    access.clear()

    with pytest.raises(AuthorizationError):
        service.get(stranger, record_id)
    with pytest.raises(AuthorizationError):
        service.search(stranger, MemorySearchRequest(query="x", namespaces=(NAMESPACE,)))
    with pytest.raises(AuthorizationError):
        service.hydrate(stranger, HydrationRequest(task="x", namespaces=(NAMESPACE,)))

    lines = _lines(access)
    assert [(line["operation"], line["outcome"]) for line in lines] == [
        ("get", "denied"),
        ("search", "denied"),
        ("hydrate", "denied"),
    ]
    assert {line["reader_agent_id"] for line in lines} == {"manus"}
    # A denied get names no record: the caller may not learn where it lives.
    assert lines[0]["record_ids"] == [] and lines[0]["namespaces"] == []


def test_a_hydrate_is_one_read_not_a_hydrate_and_a_search(access) -> None:
    service = _service()
    nonce = f"hydrate-{uuid4().hex}"
    record_id = _write(service, _principal("claude-code"), f"context for {nonce}")
    access.clear()

    result = service.hydrate(
        _principal("cursor"), HydrationRequest(task=nonce, namespaces=(NAMESPACE,))
    )

    (line,) = _lines(access)
    assert (line["operation"], line["outcome"]) == ("hydrate", "served")
    assert line["reader_agent_id"] == "cursor"
    assert line["record_ids"] == [str(record_id)]
    assert line["receipt_id"] == str(result.receipt_id)


def test_a_hook_reader_is_named_by_type_not_by_an_invented_actor(access) -> None:
    service = _service()
    _write(service, _principal("claude-code"), "hook-visible")
    access.clear()
    hook = MemoryPrincipal(
        principal_id="hook-client-for-tests@clients",
        tenant_id="l9",
        organization_id="quantum-l9",
        workspace_id="l9-workspace",
        read_namespaces=(NAMESPACE,),
        auth_method=HOOK_AUTH_METHOD,
        principal_type=HOOK_PRINCIPAL_TYPE,
        hook_envelope=HookEnvelope(
            surface="claude-code", operations=("search",), max_records=1, max_bytes=65536
        ),
    )

    service.search(hook, MemorySearchRequest(query="hook-visible", namespaces=(NAMESPACE,)))

    (line,) = _lines(access)
    assert line["reader_principal_type"] == "hook"
    assert line["reader_agent_id"] is None and line["reader_surface_ref"] is None
    assert line["auth_method"] == HOOK_AUTH_METHOD
    _assert_no_caller_identity(line, hook.principal_id)


@pytest.mark.parametrize("operation", ["get", "search", "hydrate"])
def test_a_failed_read_still_leaves_a_line_and_still_fails(
    access, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    service = _service()
    record_id = _write(service, _principal("claude-code"), "behind a failing store")
    access.clear()

    def store_down(*_args: Any, **_kwargs: Any) -> Any:
        raise StoreError("canonical store unavailable")

    reader = _principal("cursor")
    with pytest.raises(StoreError):
        if operation == "get":
            monkeypatch.setattr(service, "_read_for", store_down)
            service.get(reader, record_id)
        elif operation == "search":
            monkeypatch.setattr(service.retrieval, "search", store_down)
            service.search(reader, MemorySearchRequest(query="x", namespaces=(NAMESPACE,)))
        else:
            monkeypatch.setattr(service.retrieval, "search", store_down)
            service.hydrate(reader, HydrationRequest(task="x", namespaces=(NAMESPACE,)))

    (line,) = _lines(access)
    assert (line["operation"], line["outcome"]) == (operation, "error")
    assert line["reader_agent_id"] == "cursor"
    assert line["record_ids"] == [] and line["receipt_id"] is None
    assert "canonical store unavailable" not in json.dumps(line)


# --- the doors, over a real socket --------------------------------------------

pytest.importorskip("fastapi", reason="HTTP transport requires the [server] extra")
pytest.importorskip("uvicorn", reason="HTTP transport requires the [server] extra")
pytest.importorskip("jwt", reason="OAuth validation requires the [server] extra")
httpx2 = pytest.importorskip("httpx2", reason="the HTTP proof needs an HTTP client")

from l9_graphite_memory.authz import oauth
from l9_graphite_memory.authz.oauth import OAUTH_ACTORS_ENV, OAUTH_GRANTS_ENV
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.runtime import MemoryRuntime
from l9_graphite_memory.server import create_http_app
from tests.integration.remote_mcp_harness import (
    AGENT_KEYS,
    ALLOWED_ORIGIN,
    HOME_NAMESPACE,
    READER,
    WRITER,
    credentials,
    mcp_headers,
    serve,
    server_environment,
    tool,
    tool_payload,
)
from tests.oauth_fakes import CLIENT_ID, ISSUER, SUBJECT, FakeIssuer

CURSOR_CLIENT = "cursor-public-client-for-attribution-tests"
CURSOR_SURFACE = "l9.surface-registry/global@1#cursor-ide"


def _http_settings(**overrides: Any) -> MemorySettings:
    values: dict[str, Any] = {
        "http_auth_required": True,
        "http_allowed_origins": (ALLOWED_ORIGIN,),
        "local_tenant_id": "l9",
        "local_organization_id": "quantum-l9",
        "local_workspace_id": "l9-workspace",
    }
    values.update(overrides)
    return MemorySettings(**values)


def _post(http: Any, message: dict[str, Any], headers: dict[str, str]) -> Any:
    return http.post("/mcp", content=json.dumps(message), headers={**mcp_headers(), **headers})


def _runtime(settings: MemorySettings, service: MemoryService) -> MemoryRuntime:
    return MemoryRuntime(settings=settings, service=service)


@pytest.fixture
def door_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in server_environment().items():
        monkeypatch.setenv(name, value)


def _write_and_read_over_the_wire(
    http: Any, writer: dict[str, str], reader: dict[str, str], nonce: str
) -> str:
    """Write through *writer*, then get and search through *reader*; return the id."""

    written = _post(
        http,
        tool(
            "memory.write_agent",
            {
                "namespace": HOME_NAMESPACE,
                "repository": REPOSITORY,
                "content": f"cross-agent note {nonce}",
            },
        ),
        writer,
    )
    assert written.status_code == 200, written.text
    receipt = tool_payload(written.json())
    assert receipt["status"] == "admitted", receipt
    record_id = str(receipt["record_id"])
    got = _post(http, tool("memory.get", {"record_id": record_id}), reader)
    assert tool_payload(got.json())["found"] is True, got.text
    searched = _post(
        http,
        tool("memory.search", {"query": nonce, "namespaces": [HOME_NAMESPACE]}),
        reader,
    )
    hits = tool_payload(searched.json())["hits"]
    assert [hit["record"]["record_id"] for hit in hits] == [record_id], searched.text
    assert hits[0]["record"]["provenance"]["source_agent_id"] == "claude-code"
    return record_id


def _reads(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    return [line for line in _lines(caplog) if line["operation"] in {"get", "search"}]


def test_the_local_signed_agent_door_names_its_reader(access, door_env) -> None:
    runtime = _runtime(_http_settings(http_auth_mode="signed-agent"), _service())
    nonce = f"signed-{uuid4().hex}"
    reader_headers = credentials(READER)
    try:
        with serve(create_http_app(runtime)) as url, httpx2.Client(base_url=url) as http:
            access.clear()
            record_id = _write_and_read_over_the_wire(
                http, credentials(WRITER), reader_headers, nonce
            )
    finally:
        runtime.close()

    lines = _reads(access)
    assert [(line["operation"], line["outcome"]) for line in lines] == [
        ("get", "served"),
        ("search", "served"),
    ]
    for line in lines:
        assert line["reader_agent_id"] == READER == "cursor"
        assert line["auth_method"] == "http-agent-assertion"
        assert line["record_ids"] == [record_id]
        _assert_no_caller_identity(line, AGENT_KEYS[READER], *reader_headers.values(), nonce)


def test_the_oauth_door_names_its_reader_actor_and_surface(
    access, door_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    issuer = FakeIssuer()
    monkeypatch.setattr(oauth, "https_get", issuer.fetch)
    monkeypatch.setenv(
        OAUTH_GRANTS_ENV,
        json.dumps(
            {SUBJECT: {"read_namespaces": [HOME_NAMESPACE], "write_namespaces": [HOME_NAMESPACE]}}
        ),
    )
    monkeypatch.setenv(
        OAUTH_ACTORS_ENV,
        json.dumps(
            {
                SUBJECT: {
                    CLIENT_ID: {
                        "actor_ref": "l9.actor-registry/global@1#claude-code",
                        "surface_ref": "l9.surface-registry/global@1#claude-code-cli",
                    },
                    CURSOR_CLIENT: {
                        "actor_ref": "l9.actor-registry/global@1#cursor",
                        "surface_ref": CURSOR_SURFACE,
                    },
                }
            }
        ),
    )
    runtime = _runtime(_http_settings(http_auth_mode="oauth", http_oauth_issuer=ISSUER), _service())
    nonce = f"oauth-{uuid4().hex}"
    reader_token = issuer.access_token(azp=CURSOR_CLIENT)
    try:
        with serve(create_http_app(runtime)) as url, httpx2.Client(base_url=url) as http:
            access.clear()
            record_id = _write_and_read_over_the_wire(
                http,
                {"Authorization": f"Bearer {issuer.access_token()}"},
                {"Authorization": f"Bearer {reader_token}"},
                nonce,
            )
    finally:
        runtime.close()

    lines = _reads(access)
    assert [(line["operation"], line["outcome"]) for line in lines] == [
        ("get", "served"),
        ("search", "served"),
    ]
    for line in lines:
        assert line["reader_agent_id"] == "cursor"
        assert line["reader_surface_ref"] == CURSOR_SURFACE
        assert line["auth_method"] == "oauth"
        assert line["record_ids"] == [record_id]
        _assert_no_caller_identity(line, reader_token, SUBJECT, CURSOR_CLIENT, nonce)
