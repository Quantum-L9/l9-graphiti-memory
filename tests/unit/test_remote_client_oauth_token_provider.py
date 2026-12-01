"""OAuth access-token providers for the headless remote client (ADR-100): no network.

``RemoteMemoryClient.from_environment`` (and so ``l9-memory --remote-url``)
selects an OAuth bearer credential when the host names where it keeps a
user-delegated access token. The client never acquires or refreshes a token,
never sends signed-agent HMAC evidence on that path, fails closed when the
provider yields nothing, and never puts the token in an error, a repr or a log.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.authz.remote_agent import (
    IDENTITY_ASSERTION_HEADER,
    IDENTITY_ASSERTION_HMAC_HEADER,
)
from l9_graphite_memory.remote_client import (
    ACCESS_TOKEN_COMMAND_ENV,
    ACCESS_TOKEN_ENV_ENV,
    ACCESS_TOKEN_FILE_ENV,
    AGENT_ASSERTION_ENV,
    IDENTITY_ASSERTION_HMAC_ENV,
    IDENTITY_ASSERTION_JSON_ENV,
    REMOTE_URL_ENV,
    BearerTokenCredentials,
    CommandTokenProvider,
    EnvironmentTokenProvider,
    FileTokenProvider,
    RemoteFailureKind,
    RemoteMemoryClient,
    RemoteMemoryError,
    bearer_credentials_from_environment,
)

NOW = 1_800_000_000
# A fresh random value per run: no credential literal lives in the source, and
# every "never appears" assertion checks a value nothing else could contain.
TOKEN = secrets.token_urlsafe(32)
URL = "https://memory.example"
AGENT_ENV = {
    AGENT_ASSERTION_ENV: f"cursor.{NOW + 600}.{'ab' * 16}.{'cd' * 32}",
    IDENTITY_ASSERTION_JSON_ENV: json.dumps({"assertion_digest": "sha256:" + "e" * 64}),
    IDENTITY_ASSERTION_HMAC_ENV: "f" * 64,
}


def _python_argv(code: str) -> str:
    return f'"{sys.executable}" -c "{code}"'


def _client(env: dict[str, str]) -> RemoteMemoryClient:
    return RemoteMemoryClient.from_environment(environ={REMOTE_URL_ENV: URL, **env})


class _Captured(RemoteMemoryClient):
    """Records the headers each request would carry; answers from a script.

    The script holds HTTP statuses (an ``int`` is refused as the server would)
    or callables building a JSON-RPC response.
    """

    def __init__(self, base: RemoteMemoryClient, answers: Iterator[Any]) -> None:
        super().__init__(base.endpoint, base._credentials, clock=lambda: NOW)
        self.answers = answers
        self.headers_sent: list[dict[str, str]] = []

    def _send(self, message: dict[str, Any]) -> tuple[int, str, bytes]:
        credentials = self._current_credentials()
        self.headers_sent.append(credentials.headers(now=NOW))
        answer = next(self.answers)
        if isinstance(answer, int):
            body = json.dumps({"error": {"message": "invalid_token"}}).encode()
            raise self._http_refusal(answer, body)
        return 200, "application/json", json.dumps(answer(message)).encode()


def _ok(message: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": "2025-11-25"}}


# -- selection -------------------------------------------------------------


def test_no_provider_keeps_the_signed_agent_credentials() -> None:
    assert bearer_credentials_from_environment({}) is None
    client = _client(AGENT_ENV)
    assert not isinstance(client._credentials, BearerTokenCredentials)


def test_env_provider_supplies_the_bearer_and_no_hmac_evidence() -> None:
    # The signed-agent variables are present too: the token provider wins and
    # nothing of the signed-agent door is sent to the hosted door.
    client = _client({**AGENT_ENV, ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": TOKEN})
    assert isinstance(client._credentials, BearerTokenCredentials)
    headers = client._credentials.headers(now=NOW)
    assert headers == {"Authorization": f"Bearer {TOKEN}"}
    assert IDENTITY_ASSERTION_HEADER not in headers
    assert IDENTITY_ASSERTION_HMAC_HEADER not in headers


def test_env_provider_needs_no_signed_agent_identity() -> None:
    client = _client({ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": TOKEN})
    assert client._credentials.headers(now=NOW)["Authorization"] == f"Bearer {TOKEN}"


def test_env_provider_follows_a_refreshed_value() -> None:
    env = {ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": "first-token"}
    credentials = bearer_credentials_from_environment(env)
    assert credentials is not None
    assert credentials.headers(now=NOW)["Authorization"] == "Bearer first-token"
    env["HOST_TOKEN"] = "second-token"
    assert credentials.headers(now=NOW)["Authorization"] == "Bearer second-token"


def test_file_provider_reads_the_current_file(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN + "\n")
    credentials = bearer_credentials_from_environment({ACCESS_TOKEN_FILE_ENV: str(token_file)})
    assert credentials is not None
    assert credentials.headers(now=NOW)["Authorization"] == f"Bearer {TOKEN}"
    token_file.write_text("rotated-token")
    assert credentials.headers(now=NOW)["Authorization"] == "Bearer rotated-token"


def test_command_provider_reads_standard_output() -> None:
    argv = _python_argv(f"print('{TOKEN}')")
    credentials = bearer_credentials_from_environment({ACCESS_TOKEN_COMMAND_ENV: argv})
    assert credentials is not None
    assert credentials.headers(now=NOW)["Authorization"] == f"Bearer {TOKEN}"


def test_more_than_one_provider_is_ambiguous_and_refused() -> None:
    with pytest.raises(RemoteMemoryError) as caught:
        bearer_credentials_from_environment(
            {ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", ACCESS_TOKEN_FILE_ENV: "/nonexistent"}
        )
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION


def test_an_unparsable_command_is_a_configuration_failure() -> None:
    with pytest.raises(RemoteMemoryError) as caught:
        bearer_credentials_from_environment({ACCESS_TOKEN_COMMAND_ENV: '"unterminated'})
    assert caught.value.kind is RemoteFailureKind.CONFIGURATION


# -- fail closed -----------------------------------------------------------


@pytest.mark.parametrize(
    "env",
    [
        {ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN"},  # named variable unset
        {ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": "   "},  # blank
        {ACCESS_TOKEN_FILE_ENV: "/nonexistent/l9-memory-token"},  # unreadable
        {ACCESS_TOKEN_COMMAND_ENV: _python_argv("print()")},  # empty output
        {ACCESS_TOKEN_COMMAND_ENV: _python_argv("import sys; sys.exit(3)")},  # failed
    ],
)
def test_a_missing_token_is_refused_before_anything_is_sent(env: dict[str, str]) -> None:
    client = _Captured(_client(env), iter([_ok, _ok]))
    with pytest.raises(RemoteMemoryError) as caught:
        client.connect()
    assert caught.value.kind is RemoteFailureKind.AUTHENTICATION
    assert caught.value.error_type == "AuthenticationError"
    assert client.headers_sent == []


def test_an_empty_token_file_is_refused(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("\n")
    provider = FileTokenProvider(str(token_file))
    with pytest.raises(RemoteMemoryError) as caught:
        provider()
    assert caught.value.kind is RemoteFailureKind.AUTHENTICATION


def test_a_401_surfaces_as_authentication_without_the_token() -> None:
    client = _Captured(
        _client({ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": TOKEN}), iter([401, 401])
    )
    with pytest.raises(RemoteMemoryError) as caught:
        client.connect()
    error = caught.value
    assert error.kind is RemoteFailureKind.AUTHENTICATION
    assert error.error_type == "AuthenticationError"
    assert error.http_status == 401
    # One retry with a freshly read token, then the refusal stands.
    assert len(client.headers_sent) == 2
    assert TOKEN not in str(error)
    assert TOKEN not in json.dumps(error.as_dict())
    assert TOKEN not in repr(error)


# -- no secret in repr, errors or logs --------------------------------------


def test_the_token_never_appears_in_repr_errors_or_logs(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    caplog.set_level(logging.DEBUG)
    secret_argv = _python_argv(f"print('{TOKEN}'); import sys; sys.exit(1)")
    providers: list[Any] = [
        EnvironmentTokenProvider("HOST_TOKEN", {"HOST_TOKEN": TOKEN}),
        FileTokenProvider(str(tmp_path / "token")),
        CommandTokenProvider(("tool", f"--token={TOKEN}")),
    ]
    for provider in providers:
        assert TOKEN not in repr(provider)
        assert TOKEN not in repr(BearerTokenCredentials(provider))
    env_client = _client({ACCESS_TOKEN_ENV_ENV: "HOST_TOKEN", "HOST_TOKEN": TOKEN})
    assert TOKEN not in repr(env_client.__dict__)

    # A failing command whose output and argv carry the token: neither is echoed.
    failing = bearer_credentials_from_environment({ACCESS_TOKEN_COMMAND_ENV: secret_argv})
    assert failing is not None
    with pytest.raises(RemoteMemoryError) as caught:
        failing.headers(now=NOW)
    assert TOKEN not in str(caught.value)
    assert TOKEN not in json.dumps(caught.value.as_dict())

    # A token that is not header-safe is refused without being echoed.
    bad = "line-one\nline-two-" + TOKEN
    with pytest.raises(RemoteMemoryError) as refused:
        BearerTokenCredentials(lambda: bad).headers(now=NOW)
    assert TOKEN not in str(refused.value)

    assert TOKEN not in caplog.text
