"""L3-MCP MCP-03: the remote client accepts an OAuth bearer token provider.

Since ADR-100 OAuth is the only hosted door, so the client takes an optional
``BearerTokenCredentials`` whose provider returns the current access token on
every request (no refresh logic in the client). The signed-agent assertion
stays the unchanged default.
"""

from __future__ import annotations

from typing import Any

import pytest
from _l3_mcp_support import ASSERTION, NOW, FakeOpener, connected, tool_result

from l9_graphite_memory.remote_client import (
    AGENT_ASSERTION_ENV,
    IDENTITY_ASSERTION_HMAC_ENV,
    IDENTITY_ASSERTION_JSON_ENV,
    AgentCredentials,
    BearerTokenCredentials,
    RemoteFailureKind,
    RemoteMemoryClient,
    RemoteMemoryError,
)


def test_a_bearer_token_provider_is_read_on_every_request() -> None:
    tokens = iter(["access-1", "access-2"])
    opener = FakeOpener(tool_result({"status": "ok"}))
    client = connected(
        RemoteMemoryClient(
            "https://memory.example",
            BearerTokenCredentials(lambda: next(tokens)),
            clock=lambda: NOW,
        ),
        opener,
    )
    client.call("health", {})
    client.call("health", {})
    sent = [{k.lower(): v for k, v in headers.items()} for headers, _ in opener.requests]
    assert [h["authorization"] for h in sent] == ["Bearer access-1", "Bearer access-2"]
    for headers in sent:
        assert not any(name.startswith("x-l9-") for name in headers), headers


def test_an_authentication_refusal_is_retried_once_with_a_fresh_token() -> None:
    tokens = iter(["stale", "fresh"])
    answers = iter([401, tool_result({"status": "ok"})])

    def answer(message: dict[str, Any]) -> Any:
        scripted = next(answers)
        return scripted(message) if callable(scripted) else scripted

    opener = FakeOpener(answer)
    client = connected(
        RemoteMemoryClient(
            "https://memory.example",
            BearerTokenCredentials(lambda: next(tokens)),
            clock=lambda: NOW,
        ),
        opener,
    )
    assert client.call("health", {}) == {"status": "ok"}
    assert [h["Authorization"] for h, _ in opener.requests] == ["Bearer stale", "Bearer fresh"]


@pytest.mark.parametrize("token", ["", "two words", "line\nbreak", 7])
def test_an_unusable_token_is_refused_before_sending(token: object) -> None:
    opener = FakeOpener(tool_result({}))
    client = connected(
        RemoteMemoryClient(
            "https://memory.example",
            BearerTokenCredentials(lambda: token),  # type: ignore[arg-type,return-value]
            clock=lambda: NOW,
        ),
        opener,
    )
    with pytest.raises(RemoteMemoryError) as caught:
        client.call("health", {})
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION
    assert opener.requests == []


def test_the_signed_agent_assertion_stays_the_default() -> None:
    client = RemoteMemoryClient.from_environment(
        "https://memory.example",
        environ={
            AGENT_ASSERTION_ENV: ASSERTION,
            IDENTITY_ASSERTION_JSON_ENV: '{"assertion_digest": "sha256:x"}',
            IDENTITY_ASSERTION_HMAC_ENV: "f" * 64,
        },
    )
    assert isinstance(client._credentials, AgentCredentials)
