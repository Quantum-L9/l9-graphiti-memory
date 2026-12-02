"""Unit contract of the remote consumer client (ADR-082, amendment 2026-10-16): no network.

The transport is replaced at ``_send``, so every case here pins what the
client does with a given wire answer: how it classifies a refusal, what it
refuses to send, and what it binds to.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest

from l9_graphite_memory.contracts import (
    SEARCH_SELECTOR_CANONICALIZATION,
    SEARCH_SELECTOR_CANONICALIZATION_V1,
    SEARCH_SELECTOR_CANONICALIZATION_V2,
    MemorySearchRequest,
    OperationStatus,
    SearchReceipt,
)
from l9_graphite_memory.contracts.capabilities import build_capabilities
from l9_graphite_memory.mcp_tools import canonical_tool_names
from l9_graphite_memory.remote_client import (
    AGENT_ASSERTION_ENV,
    IDENTITY_ASSERTION_HMAC_ENV,
    IDENTITY_ASSERTION_JSON_ENV,
    REMOTE_BLOCKED_OPERATIONS,
    REMOTE_OPERATION_TOOLS,
    AgentCredentials,
    RemoteFailureKind,
    RemoteMemoryClient,
    RemoteMemoryError,
    normalize_endpoint,
)
from tests.secret_fixtures import credentialed_url, placeholder

NOW = 1_800_000_000
ASSERTION = f"cursor.{NOW + 600}.{'ab' * 16}.{'cd' * 32}"
IDENTITY = {"schema": "l9.identity-assertion/v1", "assertion_digest": "sha256:" + "e" * 64}
HMAC = "f" * 64


def credentials(**overrides: Any) -> AgentCredentials:
    values: dict[str, Any] = {
        "agent_assertion": ASSERTION,
        "identity_assertion": IDENTITY,
        "identity_assertion_hmac": HMAC,
    }
    values.update(overrides)
    return AgentCredentials(**values)


# -- endpoint policy ---------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "endpoint"),
    [
        ("https://memory.example", "https://memory.example/mcp"),
        ("https://memory.example/", "https://memory.example/mcp"),
        ("https://memory.example/mcp/", "https://memory.example/mcp"),
        ("https://memory.example:8443/l9/mcp", "https://memory.example:8443/l9/mcp"),
        ("http://127.0.0.1:9000", "http://127.0.0.1:9000/mcp"),
        ("http://localhost:9000/mcp", "http://localhost:9000/mcp"),
        ("http://[::1]:9000", "http://[::1]:9000/mcp"),
    ],
)
def test_endpoint_normalization(url: str, endpoint: str) -> None:
    assert normalize_endpoint(url) == endpoint


@pytest.mark.parametrize(
    "url",
    [
        "http://memory.example",  # clear text to a remote host
        "http://10.0.0.5:9000",
        "ftp://memory.example",
        "memory.example",
        pytest.param(
            credentialed_url("https", "user", placeholder("userinfo"), "memory.example"),
            id="userinfo-in-url",
        ),
        "https://memory.example/mcp?token=abc",
        "https://memory.example/mcp#frag",
        "https://memory.example:99999",
        "",
    ],
)
def test_endpoint_refusals(url: str) -> None:
    with pytest.raises(RemoteMemoryError) as caught:
        normalize_endpoint(url)
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION
    assert caught.value.error_type == "ConfigurationError"
    assert "abc" not in str(caught.value)
    assert "pass" not in str(caught.value)


# -- credentials -------------------------------------------------------------


def test_credentials_expose_identity_but_never_values() -> None:
    held = credentials()
    assert held.agent_id == "cursor"
    assert held.expires_at == NOW + 600
    assert ASSERTION not in repr(held)
    assert HMAC not in repr(held)
    headers = held.headers(now=NOW)
    assert headers["Authorization"] == f"Bearer {ASSERTION}"
    assert headers["L9-Identity-Assertion-HMAC"] == HMAC
    assert set(headers) == {"Authorization", "L9-Identity-Assertion", "L9-Identity-Assertion-HMAC"}


def test_expired_and_nearly_expired_credentials_are_refused_locally() -> None:
    held = credentials()
    for now in (NOW + 600, NOW + 596, NOW + 10_000):
        with pytest.raises(RemoteMemoryError) as caught:
            held.headers(now=now)
        assert caught.value.kind is RemoteFailureKind.CREDENTIAL_EXPIRED
        assert caught.value.error_type == "AuthenticationError"
        assert ASSERTION not in str(caught.value)


@pytest.mark.parametrize(
    "overrides",
    [
        {"agent_assertion": "not-an-assertion"},
        {"agent_assertion": "cursor.soon.nonce.sig"},
        {"agent_assertion": f"cursor.{'9' * 13}.n.s"},
        {"agent_assertion": ASSERTION + "\r\nX-Injected: 1"},
        {"identity_assertion_hmac": "ab cd"},
        {"identity_assertion": {"schema": "unsealed"}},
    ],
)
def test_malformed_credentials_are_configuration_failures(overrides: dict[str, Any]) -> None:
    with pytest.raises(RemoteMemoryError) as caught:
        credentials(**overrides)
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION


def test_credentials_from_environment() -> None:
    env = {
        AGENT_ASSERTION_ENV: ASSERTION,
        IDENTITY_ASSERTION_JSON_ENV: json.dumps(IDENTITY),
        IDENTITY_ASSERTION_HMAC_ENV: HMAC,
    }
    assert AgentCredentials.from_environment(env).agent_id == "cursor"
    with pytest.raises(RemoteMemoryError, match=IDENTITY_ASSERTION_HMAC_ENV):
        AgentCredentials.from_environment({**env, IDENTITY_ASSERTION_HMAC_ENV: ""})
    with pytest.raises(RemoteMemoryError, match="not valid JSON"):
        AgentCredentials.from_environment({**env, IDENTITY_ASSERTION_JSON_ENV: "{"})


# -- the client against scripted wire answers -------------------------------


def _capabilities(**overrides: Any) -> dict[str, Any]:
    receipt = build_capabilities(cli_commands=(), mcp_tools=canonical_tool_names()).model_dump(
        mode="json"
    )
    receipt.update(overrides)
    return receipt


class ScriptedClient(RemoteMemoryClient):
    """A client whose wire answers are scripted; records what it would send."""

    def __init__(self, answers: Iterator[Any], **kwargs: Any) -> None:
        super().__init__("https://memory.example", credentials(), clock=lambda: NOW, **kwargs)
        self.answers = answers
        self.sent: list[dict[str, Any]] = []

    def _send(self, message: dict[str, Any]) -> tuple[int, str, bytes]:
        self.sent.append(message)
        answer = next(self.answers)
        if isinstance(answer, BaseException):
            raise answer
        if answer == 202:
            return 202, "", b""
        if callable(answer):
            answer = answer(message)
        return 200, "application/json", json.dumps(answer).encode("utf-8")


def result(payload: Any) -> Any:
    def build(message: dict[str, Any]) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {"content": [{"type": "text", "text": json.dumps(payload)}]},
        }

    return build


def rpc_error(code: int, message: str, data: dict[str, Any] | None = None) -> Any:
    def build(request: dict[str, Any]) -> dict[str, Any]:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": request["id"], "error": error}

    return build


def initialize(version: str = "2025-11-25") -> Any:
    def build(message: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": version}}

    return build


def handshake(**capability_overrides: Any) -> list[Any]:
    return [initialize(), 202, result(_capabilities(**capability_overrides))]


def test_connect_binds_the_contract_and_carries_the_negotiated_revision() -> None:
    client = ScriptedClient(iter(handshake()))
    capabilities = client.connect()
    assert capabilities.remote_mcp_contract_version == "memory-remote-mcp/v1"
    initialize_message, notification, capability_call = client.sent
    assert initialize_message["method"] == "initialize"
    assert "id" not in notification
    assert notification["method"] == "notifications/initialized"
    assert capability_call["params"]["name"] == "memory.capabilities"
    assert client.protocol_version == "2025-11-25"
    assert client.connect() is capabilities  # bound once
    assert len(client.sent) == 3


@pytest.mark.parametrize(
    "overrides",
    [
        {"contract_version": "memory-control-plane/v2"},
        {"remote_mcp_contract_version": "memory-remote-mcp/v2"},
        {"http_mcp_protocol_versions": ["2025-06-18"]},
        {"transports": []},
    ],
)
def test_a_server_outside_the_contract_is_refused(overrides: dict[str, Any]) -> None:
    client = ScriptedClient(iter(handshake(**overrides)))
    with pytest.raises(RemoteMemoryError) as caught:
        client.connect()
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


@pytest.mark.parametrize(
    "omitted",
    [
        "package_version",
        "contract_version",
        "remote_mcp_contract_version",
        "http_mcp_protocol_versions",
        "transports",
    ],
)
def test_a_receipt_omitting_a_binding_field_is_refused(omitted: str) -> None:
    """Regression (Codex P1 on #100): model defaults must not stand in for evidence."""

    receipt = _capabilities()
    del receipt[omitted]
    client = ScriptedClient(iter([initialize(), 202, result(receipt)]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.connect()
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH
    assert omitted in str(caught.value)


def test_a_non_object_content_entry_is_a_protocol_failure() -> None:
    """Regression (Codex P2 on #100): ``{"content": ["bad"]}`` was an AttributeError."""

    def malformed(message: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"content": ["bad"]}}

    client = ScriptedClient(iter([*handshake(), malformed]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.health()
    assert caught.value.kind is RemoteFailureKind.PROTOCOL


def test_an_unspeakable_negotiated_revision_is_refused() -> None:
    client = ScriptedClient(iter([initialize("2026-07-28")]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.connect()
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


@pytest.mark.parametrize(
    ("answer", "kind", "error_type"),
    [
        (rpc_error(-32001, "bad agent"), RemoteFailureKind.AUTHENTICATION, "AuthenticationError"),
        (
            rpc_error(-32010, "not granted", {"type": "AuthorizationError"}),
            RemoteFailureKind.AUTHORIZATION,
            "AuthorizationError",
        ),
        (
            rpc_error(-32010, "store down", {"type": "StoreError"}),
            RemoteFailureKind.TOOL_FAILURE,
            "StoreError",
        ),
        (rpc_error(-32602, "bad args"), RemoteFailureKind.INVALID_REQUEST, "ValueError"),
        (
            rpc_error(-32601, "unknown tool"),
            RemoteFailureKind.CONTRACT_MISMATCH,
            "RemoteContractMismatch",
        ),
        (
            rpc_error(-32603, "internal error", {"type": "KeyError"}),
            RemoteFailureKind.TOOL_FAILURE,
            "KeyError",
        ),
        (
            lambda m: {"jsonrpc": "2.0", "id": m["id"] + 1, "result": {}},
            RemoteFailureKind.PROTOCOL,
            "RemoteProtocolError",
        ),
        (
            lambda m: {"jsonrpc": "2.0", "id": m["id"], "result": {"content": []}},
            RemoteFailureKind.PROTOCOL,
            "RemoteProtocolError",
        ),
        (
            result({"status": "complete"}),
            RemoteFailureKind.CONTRACT_MISMATCH,
            "RemoteContractMismatch",
        ),
    ],
)
def test_tool_outcomes_are_classified(
    answer: Any, kind: RemoteFailureKind, error_type: str
) -> None:
    client = ScriptedClient(iter([*handshake(), answer]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.health()
    assert caught.value.kind is kind
    assert caught.value.error_type == error_type
    assert caught.value.as_dict()["remote"]["failure_kind"] == kind.value


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, RemoteFailureKind.PROTOCOL),
        (401, RemoteFailureKind.AUTHENTICATION),
        (403, RemoteFailureKind.PROTOCOL),
        (406, RemoteFailureKind.PROTOCOL),
        (307, RemoteFailureKind.PROTOCOL),
        (404, RemoteFailureKind.UNREACHABLE),
        (502, RemoteFailureKind.UNREACHABLE),
        (503, RemoteFailureKind.UNREACHABLE),
    ],
)
def test_http_refusals_are_classified(status: int, kind: RemoteFailureKind) -> None:
    body = json.dumps({"jsonrpc": "2.0", "error": {"code": -32600, "message": "refused"}})
    refusal = RemoteMemoryClient._http_refusal(
        RemoteMemoryClient.__new__(RemoteMemoryClient), status, body.encode()
    )
    assert refusal.kind is kind
    assert refusal.http_status == status


@pytest.mark.parametrize("operation", sorted(REMOTE_BLOCKED_OPERATIONS))
def test_blocked_operations_send_nothing(operation: str) -> None:
    client = ScriptedClient(iter([]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.call(operation, {"namespace": "repo-a", "path": "/etc/passwd"})
    assert caught.value.kind is RemoteFailureKind.UNSUPPORTED_REMOTELY
    assert "administrator" in str(caught.value)
    assert client.sent == []


def test_only_lifecycle_and_agent_write_tools_are_reachable() -> None:
    assert set(REMOTE_OPERATION_TOOLS.values()) == {
        "memory.health",
        "memory.capabilities",
        "memory.hydrate",
        "memory.search",
        "memory.get",
        "memory.ingest",
        "memory.ingest_governed_candidate",
        "memory.close",
        "memory.conflicts",
        "memory.phase_lock",
        "memory.verify_phase_lock",
        "memory.write_agent",
        "memory.write_governed",
    }
    client = ScriptedClient(iter([]))
    for operation in ("delete", "promote", "retention", "lineage", "graph.search"):
        with pytest.raises(RemoteMemoryError) as caught:
            client.call(operation, {})
        assert caught.value.kind is RemoteFailureKind.UNSUPPORTED_REMOTELY
    assert client.sent == []


def test_an_is_error_tool_result_is_not_a_successful_payload() -> None:
    client = ScriptedClient(iter([]))
    client._request = lambda *_args, **_kwargs: {  # type: ignore[method-assign]
        "isError": True,
        "content": [{"type": "text", "text": "Error: boom"}],
    }
    with pytest.raises(RemoteMemoryError, match="isError") as caught:
        client._tool_payload("memory.write_agent", {})
    assert caught.value.kind is RemoteFailureKind.TOOL_FAILURE


def test_a_search_field_the_tool_lacks_is_refused_not_dropped() -> None:
    client = ScriptedClient(iter([]))
    request = MemorySearchRequest(query="x", namespaces=("repo-a",), token_budget=256)
    with pytest.raises(RemoteMemoryError) as caught:
        client.search(request)
    assert caught.value.kind is RemoteFailureKind.INVALID_REQUEST
    assert client.sent == []


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), float("-inf")])
def test_a_nonpositive_or_nonfinite_timeout_is_a_configuration_failure(timeout: float) -> None:
    """Regression (Codex P2 on #100): nan/inf passed the check and failed in the socket."""

    held = credentials()
    with pytest.raises(RemoteMemoryError) as caught:
        RemoteMemoryClient("https://memory.example", held, timeout_seconds=timeout)
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION


@pytest.mark.parametrize("raw", ["nan", "inf", "-1", "soon"])
def test_a_bad_timeout_variable_is_a_configuration_failure(raw: str) -> None:
    env = {
        "L9_MEMORY_REMOTE_URL": "https://memory.example",
        "L9_MEMORY_REMOTE_TIMEOUT_SECONDS": raw,
        AGENT_ASSERTION_ENV: ASSERTION,
        IDENTITY_ASSERTION_JSON_ENV: json.dumps(IDENTITY),
        IDENTITY_ASSERTION_HMAC_ENV: HMAC,
    }
    with pytest.raises(RemoteMemoryError) as caught:
        RemoteMemoryClient.from_environment(environ=env)
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION


# -- M-0 compatibility: additive responses, strict selectors ---------------


def test_a_capability_receipt_with_an_unknown_field_binds() -> None:
    """A newer server may add receipt fields; a pinned client must still bind (M-0)."""

    client = ScriptedClient(iter(handshake(unexpected_field=True)))
    capabilities = client.connect()
    assert capabilities.contract_version == _capabilities()["contract_version"]
    assert not hasattr(capabilities, "unexpected_field")


def _search_receipt(**overrides: Any) -> dict[str, Any]:
    receipt = SearchReceipt(
        status=OperationStatus.COMPLETE,
        query="x",
        namespaces_authorized=("repo-a",),
        result_digest="sha256:" + "0" * 64,
        # A plain request uses only 3.1.0 selectors, so it is answered under v1 (D27).
        selector_canonicalization=SEARCH_SELECTOR_CANONICALIZATION_V1,
    ).model_dump(mode="json")
    receipt.update(overrides)
    return receipt


def _search(receipt: dict[str, Any]) -> SearchReceipt:
    client = ScriptedClient(iter([*handshake(), result(receipt)]))
    return client.search(MemorySearchRequest(query="x", namespaces=("repo-a",)))


def test_a_search_response_with_extra_fields_parses() -> None:
    receipt = _search_receipt(future_top_level={"a": 1})
    receipt["strategies_failed"] = {}
    parsed = _search(receipt)
    assert parsed.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1
    assert parsed.query == "x"


def test_a_nested_unknown_field_is_dropped_not_refused() -> None:
    capabilities = _capabilities()
    capabilities["transports"][0]["future_nested"] = "x"
    client = ScriptedClient(iter([initialize(), 202, result(capabilities)]))
    bound = client.connect()
    assert bound.transports[0].transport == capabilities["transports"][0]["transport"]


@pytest.mark.parametrize(
    "canonicalization", ["memory.search-selectors/v0", "memory.search-selectors/v2", None]
)
def test_a_search_under_another_canonicalization_is_refused(
    canonicalization: str | None,
) -> None:
    """A server that may have ignored a selector never yields its hits (fail closed)."""

    with pytest.raises(RemoteMemoryError) as caught:
        _search(_search_receipt(selector_canonicalization=canonicalization))
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH
    assert "selector canonicalization" in str(caught.value)


def test_a_search_receipt_omitting_canonicalization_is_refused() -> None:
    receipt = _search_receipt()
    del receipt["selector_canonicalization"]
    with pytest.raises(RemoteMemoryError) as caught:
        _search(receipt)
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


@pytest.mark.parametrize(
    "receipt_change",
    [
        {"status": "not-a-status"},  # a known field with a wrong value
        {"query": None},
    ],
)
def test_a_wrong_known_field_is_still_a_contract_mismatch(receipt_change: dict[str, Any]) -> None:
    with pytest.raises(RemoteMemoryError) as caught:
        _search(_search_receipt(**receipt_change, future_field=1))
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


def test_requests_stay_strict() -> None:
    """Tolerance is for responses only: a request model still forbids unknown fields."""

    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        MemorySearchRequest.model_validate(
            {"query": "x", "namespaces": ["repo-a"], "unknown_selector": "a"}
        )


# -- M-C1 read selectors ----------------------------------------------------


def _sent_arguments(client: ScriptedClient, tool: str) -> dict[str, Any]:
    calls = [
        message["params"]["arguments"]
        for message in client.sent
        if message.get("method") == "tools/call" and message["params"]["name"] == tool
    ]
    assert len(calls) == 1, client.sent
    return calls[0]


def test_search_sends_the_m_c1_selectors_it_sets() -> None:
    from datetime import datetime, timezone

    receipt = _search_receipt(selector_canonicalization=SEARCH_SELECTOR_CANONICALIZATION_V2)
    client = ScriptedClient(iter([*handshake(), result(receipt)]))
    client.search(
        MemorySearchRequest(
            query="x",
            namespaces=("repo-a",),
            author="agent-a",
            recorded_after=datetime(2026, 12, 1, tzinfo=timezone.utc),
            idempotency_key="op-1",
        )
    )
    arguments = _sent_arguments(client, "memory.search")
    assert arguments["author"] == "agent-a"
    assert arguments["recorded_after"] == "2026-12-01T00:00:00+00:00"
    assert arguments["idempotency_key"] == "op-1"


def test_search_omits_the_m_c1_selectors_it_does_not_set() -> None:
    """Unset selectors are not sent, so the wire carries only what was asked."""

    client = ScriptedClient(iter([*handshake(), result(_search_receipt())]))
    client.search(MemorySearchRequest(query="x", namespaces=("repo-a",)))
    arguments = _sent_arguments(client, "memory.search")
    assert not {"author", "recorded_after", "idempotency_key"} & set(arguments)


def test_hydrate_sends_the_m_c1_selectors_it_sets() -> None:
    from l9_graphite_memory.contracts import HydrationRequest

    client = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        client.hydrate(
            HydrationRequest(
                task="resume", namespaces=("repo-a",), author="agent-a", idempotency_key="op-1"
            )
        )
    arguments = _sent_arguments(client, "memory.hydrate")
    assert arguments["author"] == "agent-a"
    assert arguments["idempotency_key"] == "op-1"
    assert "recorded_after" not in arguments


def test_the_server_advertises_its_search_selector_canonicalization() -> None:
    assert _capabilities()["search_selector_canonicalization"] == SEARCH_SELECTOR_CANONICALIZATION


def test_a_3_1_0_shaped_client_connects_to_a_server_advertising_the_canonicalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 3.1.0 client's capability model has no ``search_selector_canonicalization``
    and forbids extra fields. M-0's tolerant response parsing must still bind a
    3.2.0 server's receipt, dropping the field it does not know (D22)."""

    from pydantic import ConfigDict, create_model

    from l9_graphite_memory import remote_client as module
    from l9_graphite_memory.contracts import ControlPlaneCapabilities

    fields = {
        name: (info.annotation, info)
        for name, info in ControlPlaneCapabilities.model_fields.items()
        if name != "search_selector_canonicalization"
    }
    shaped_3_1_0 = create_model(  # type: ignore[call-overload]
        "ControlPlaneCapabilities",
        __config__=ConfigDict(frozen=True, extra="forbid"),
        **fields,
    )
    monkeypatch.setattr(module, "ControlPlaneCapabilities", shaped_3_1_0)

    client = ScriptedClient(iter(handshake()))
    capabilities = client.connect()
    assert isinstance(capabilities, shaped_3_1_0)
    assert capabilities.contract_version == _capabilities()["contract_version"]
    assert not hasattr(capabilities, "search_selector_canonicalization")


def test_a_v2_request_answered_under_v1_is_refused() -> None:
    """A server that answered a selector-bearing search under v1 may have
    ignored the selector: its hits could be unfiltered, so they are refused."""

    client = ScriptedClient(iter([*handshake(), result(_search_receipt())]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.search(MemorySearchRequest(query="x", namespaces=("repo-a",), author="agent-a"))
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


# ---------------------------------------------------------------------------
# M-G hydrate extension
# ---------------------------------------------------------------------------


def _m_g_hydrate_result(status: str = "complete") -> dict[str, Any]:
    """A server hydrate result carrying every M-G response field."""

    from datetime import datetime, timezone
    from uuid import uuid4

    from l9_graphite_memory.contracts import (
        ContextSection,
        HydrationResult,
        MemoryClass,
        RecordAttribution,
    )

    served, dropped = uuid4(), uuid4()
    return HydrationResult(
        status=OperationStatus(status),
        task="resume",
        sections=(
            ContextSection(
                memory_class=MemoryClass.DECISION,
                content="kept",
                record_ids=(served,),
                tokens_estimated=2,
                highest_score=0.5,
                dropped_record_ids=(dropped,),
                attributions=(
                    RecordAttribution(
                        record_id=served,
                        author="agent-a",
                        recorded_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                        effective_trust=0.8,
                    ),
                ),
            ),
        ),
        token_budget=1_200,
        tokens_used=2,
        search_receipt_id=uuid4(),
        result_digest="sha256:" + "0" * 64,
        deadline_ms=250 if status == "deferred" else None,
    ).model_dump(mode="json")


def test_hydrate_sends_sections_and_deadline_only_when_set() -> None:
    from l9_graphite_memory.contracts import HydrationRequest, MemoryClass

    client = ScriptedClient(iter([*handshake(), result(_m_g_hydrate_result())]))
    client.hydrate(HydrationRequest(task="resume", namespaces=("repo-a",)))
    plain = _sent_arguments(client, "memory.hydrate")
    assert not {"sections", "deadline_ms"} & set(plain)

    client = ScriptedClient(iter([*handshake(), result(_m_g_hydrate_result("deferred"))]))
    received = client.hydrate(
        HydrationRequest(
            task="resume",
            namespaces=("repo-a",),
            sections=(MemoryClass.DECISION,),
            deadline_ms=250,
        )
    )
    arguments = _sent_arguments(client, "memory.hydrate")
    assert arguments["sections"] == ["decision"]
    assert arguments["deadline_ms"] == 250
    assert received.status is OperationStatus.DEFERRED
    assert received.deadline_ms == 250
    (section,) = received.sections
    assert len(section.dropped_record_ids) == 1
    assert section.attributions[0].author == "agent-a"


def test_a_3_1_0_shaped_client_parses_the_m_g_hydrate_result() -> None:
    """A pinned client whose models predate M-G still parses the new result.

    The models below are the 3.1.0 ``HydrationResult`` / ``ContextSection``
    shapes, strict as they shipped. M-0's response tolerance drops the fields
    they do not know (dropped ids, attributions, deadline echo) instead of
    refusing the receipt. A result without a deadline is never ``deferred``,
    so the 3.1.0 status enum always parses.
    """

    from datetime import datetime
    from uuid import UUID

    from pydantic import BaseModel, ConfigDict

    from l9_graphite_memory.contracts import MemoryClass

    class ContextSection310(BaseModel):
        model_config = ConfigDict(frozen=True, extra="forbid")

        memory_class: MemoryClass
        content: str
        record_ids: tuple[UUID, ...]
        tokens_estimated: int
        highest_score: float

    class HydrationResult310(BaseModel):
        model_config = ConfigDict(frozen=True, extra="forbid")

        receipt_id: UUID
        status: str
        task: str
        sections: tuple[ContextSection310, ...] = ()
        token_budget: int
        tokens_used: int
        search_receipt_id: UUID
        result_digest: str
        warnings: tuple[str, ...] = ()
        created_at: datetime

    payload = _m_g_hydrate_result()
    parsed = RemoteMemoryClient._typed(HydrationResult310, payload)
    assert parsed.status == "complete"
    (section,) = parsed.sections
    assert [str(item) for item in section.record_ids] == payload["sections"][0]["record_ids"]
