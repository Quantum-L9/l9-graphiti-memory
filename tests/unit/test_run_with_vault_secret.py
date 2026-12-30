"""The nightly's model key is read from Infisical at run time, one secret only (ADR-093)."""

from __future__ import annotations

import importlib.util
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

PATH = Path(__file__).resolve().parents[2] / "tools" / "ci" / "run_with_vault_secret.py"
SPEC = importlib.util.spec_from_file_location("run_with_vault_secret", PATH)
assert SPEC and SPEC.loader
vault = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vault)

VALUE = "made-up%value"
GITHUB = "https://token.example.invalid/request?api-version=1"
ARGS = [
    "--secret",
    "DEEPSEEK_API_KEY",
    "--into",
    "L9_QUAL_LLM_API_KEY",
    "--project",
    "memory-slug",
    "--",
    "run-tests",
    "-q",
]


class Services:
    """GitHub and Infisical, as far as the reader calls them."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.projects: Any = [{"slug": "other", "id": "p0"}, {"slug": "memory-slug", "id": "p1"}]
        self.secret: Any = {"secretValue": VALUE, "secretValueHidden": False}
        self.refuse = ""

    def __call__(self, step: str, url: str, *, bearer: str = "", form: Any = None) -> Any:
        self.calls.append((url, bearer, form))
        if self.refuse and self.refuse in url:
            raise vault.VaultError(f"{step}: refused with HTTP 403")
        if urllib.parse.urlsplit(url).hostname == "token.example.invalid":
            return {"value": "github-assertion"}
        if url.endswith("/oidc-auth/login"):
            return {"accessToken": "short-lived"}
        if url.endswith("/api/v1/projects"):
            return {"projects": self.projects}
        return {"secret": self.secret}


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Services:
    fake = Services()
    monkeypatch.setattr(vault, "_call", fake)
    monkeypatch.setenv(vault.TOKEN_URL, GITHUB)
    monkeypatch.setenv(vault.TOKEN_BEARER, "job-bearer")
    monkeypatch.setenv("L9_QUAL_INFISICAL_IDENTITY_ID", "identity-1")
    return fake


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str], dict[str, str]]]:
    runs: list[tuple[str, list[str], dict[str, str]]] = []
    monkeypatch.setattr(vault.os, "execvpe", lambda *call: runs.append(call))
    return runs


def test_the_command_gets_the_value_and_not_the_means_to_ask_again(
    services: Services, started: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    vault.main(ARGS)

    (program, command, env) = started[0]
    assert (program, command) == ("run-tests", ["run-tests", "-q"])
    assert env["L9_QUAL_LLM_API_KEY"] == VALUE
    assert vault.TOKEN_URL not in env
    assert vault.TOKEN_BEARER not in env
    # The one line printed is the mask, in the form GitHub decodes.
    assert capsys.readouterr().out == "::add-mask::made-up%25value\n"


def test_it_reads_one_secret_of_the_named_project(services: Services, started: list[Any]) -> None:
    vault.main(ARGS)

    urls = [url for url, _, _ in services.calls]
    assert "audience=https%3A%2F%2Fgithub.com%2FQuantum-L9" in urls[0]
    assert services.calls[1][2] == {"identityId": "identity-1", "jwt": "github-assertion"}
    secret = urllib.parse.urlsplit(urls[-1])
    assert secret.path == "/api/v4/secrets/DEEPSEEK_API_KEY"
    assert dict(urllib.parse.parse_qsl(secret.query)) == {
        "projectId": "p1",
        "environment": "prod",
        "secretPath": "/",
        "expandSecretReferences": "false",
        "includeImports": "false",
    }
    assert len(urls) == 4


@pytest.mark.parametrize("identity", ["", "   "])
def test_without_an_identity_id_it_says_so_and_calls_nobody(
    services: Services,
    started: list[Any],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    identity: str,
) -> None:
    monkeypatch.setenv("L9_QUAL_INFISICAL_IDENTITY_ID", identity)

    assert vault.main(ARGS) == 1
    assert "no Infisical identity id is set" in capsys.readouterr().out
    assert services.calls == []
    assert started == []


def test_without_a_github_token_it_names_the_permission(
    services: Services,
    started: list[Any],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(vault.TOKEN_BEARER)

    assert vault.main(ARGS) == 1
    assert "id-token: write" in capsys.readouterr().out
    assert started == []


@pytest.mark.parametrize("refused", ["token.example", "oidc-auth", "v1/projects", "v4/secrets"])
def test_a_refusal_anywhere_stops_before_the_command(
    services: Services, started: list[Any], capsys: pytest.CaptureFixture[str], refused: str
) -> None:
    services.refuse = refused

    assert vault.main(ARGS) == 1
    assert "refused with HTTP 403" in capsys.readouterr().out
    assert started == []


@pytest.mark.parametrize(
    ("secret", "said"),
    [
        ({"secretValue": "  ", "secretValueHidden": False}, "holds no secretValue"),
        ({"secretValue": "<hidden>", "secretValueHidden": True}, "not read its value"),
        ({"secretValue": "<hidden>"}, "not read its value"),
        ({"secretValue": "a\nb", "secretValueHidden": False}, "control character"),
        (None, "holds no secretValue"),
    ],
)
def test_an_unusable_value_stops_before_the_command(
    services: Services,
    started: list[Any],
    capsys: pytest.CaptureFixture[str],
    secret: Any,
    said: str,
) -> None:
    services.secret = secret

    assert vault.main(ARGS) == 1
    printed = capsys.readouterr().out
    assert said in printed
    assert "<hidden>" not in printed
    assert started == []


@pytest.mark.parametrize("projects", [[], None, [{"slug": "memory-slug", "id": "a"}] * 2])
def test_the_project_must_be_exactly_one(
    services: Services, started: list[Any], projects: Any
) -> None:
    services.projects = projects

    assert vault.main(ARGS) == 1
    assert started == []


def test_a_failed_request_never_repeats_what_was_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    class Opener:
        def open(self, request: Any, timeout: int) -> Any:
            raise vault.urllib.error.HTTPError(request.full_url, 401, "echo tok-1", None, None)

    monkeypatch.setattr(vault.urllib.request, "build_opener", lambda *_: Opener())

    with pytest.raises(vault.VaultError) as caught:
        vault._call("Infisical login", "https://vault.example.invalid/x", bearer="tok-1")
    assert str(caught.value) == "Infisical login: refused with HTTP 401"


def test_only_https_and_no_redirect() -> None:
    with pytest.raises(vault.VaultError, match="not https"):
        vault._call("step", "http://vault.example.invalid/x")
    assert vault._NoRedirect().redirect_request() is None


def test_a_command_that_cannot_start_is_an_error(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    assert vault.main([*ARGS[:7], "no-such-program-here"]) == 1
    assert "cannot start no-such-program-here" in capsys.readouterr().out


def test_a_real_process_fails_closed_without_the_identity() -> None:
    done = vault_process([sys.executable, str(PATH), *ARGS])
    assert done.returncode == 1
    assert done.stdout.startswith("::error::no Infisical identity id is set")


def vault_process(command: list[str]) -> Any:
    import subprocess

    return subprocess.run(command, env={}, capture_output=True, text=True, check=False, timeout=30)
