# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_cursor_http_client_config.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-12-01

"""Unit coverage for the native Streamable HTTP managed Cursor entry.

The http entry is Cursor's static OAuth shape for a remote server
(cursor.com/docs/mcp): ``url`` plus ``auth.CLIENT_ID`` / ``auth.scopes``.
It must carry no env block, headers, bearer, token or client secret, and it
must go through the same atomic, receipted lifecycle as the stdio entry.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from pydantic import ValidationError

from l9_graphite_memory.cli import main
from l9_graphite_memory.client_config import (
    CURSOR_NATIVE_CLIENT_ID,
    MANAGED_SERVER_KEY,
    MEMORY_OAUTH_SCOPES,
    ClientConfigStatus,
    CursorClientConfigurator,
    ManagedServerEntry,
    ManagedTransport,
    managed_server_entry,
    probe_installed_entry,
    resolve_transport,
)
from l9_graphite_memory.client_config.cursor import LAUNCHER_COMMAND_ENV
from l9_graphite_memory.errors import ConfigurationError
from l9_graphite_memory.version import MEMORY_RESOURCE_IDENTIFIER
from tests.secret_fixtures import credentialed_url, placeholder

EXPECTED_HTTP_ENTRY = {
    "type": "http",
    "url": "https://memory.quantumaipartners.com/mcp",
    "auth": {
        "CLIENT_ID": "nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6",
        "scopes": ["memory.read", "memory.write"],
    },
}
_CREDENTIAL_MARKERS = (
    "CLIENT_SECRET",
    "client_secret",
    "access_token",
    "refresh_token",
    "Authorization",
    "Bearer",
    "headers",
    '"env"',
)


def _http(tmp_path: Path) -> CursorClientConfigurator:
    return CursorClientConfigurator(tmp_path / "mcp.json", transport=ManagedTransport.HTTP)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Entry shape
# ---------------------------------------------------------------------------


def test_http_entry_is_the_exact_cursor_static_oauth_shape() -> None:
    entry = managed_server_entry(transport="http")
    assert entry.as_config() == EXPECTED_HTTP_ENTRY
    assert entry.url == MEMORY_RESOURCE_IDENTIFIER
    assert entry.client_id == CURSOR_NATIVE_CLIENT_ID
    assert entry.scopes == MEMORY_OAUTH_SCOPES
    assert entry.argv == ()


def test_http_entry_carries_no_command_env_headers_or_secret() -> None:
    config = managed_server_entry(transport=ManagedTransport.HTTP).as_config()
    assert "command" not in config
    assert "args" not in config
    assert "env" not in config
    assert "headers" not in config
    assert set(config["auth"]) == {"CLIENT_ID", "scopes"}
    serialized = json.dumps(config)
    for marker in _CREDENTIAL_MARKERS:
        assert marker not in serialized


def test_http_entry_ignores_interpreter_and_launcher_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = tmp_path / "run_memory_mcp.sh"
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    launcher.chmod(0o755)
    monkeypatch.setenv(LAUNCHER_COMMAND_ENV, str(launcher))
    entry = managed_server_entry("/opt/python", transport="http")
    assert entry.as_config() == EXPECTED_HTTP_ENTRY
    # A broken launcher cannot block a remote entry it does not use.
    monkeypatch.setenv(LAUNCHER_COMMAND_ENV, "relative/launcher")
    assert managed_server_entry(transport="http").as_config() == EXPECTED_HTTP_ENTRY


def test_resolve_transport_rejects_unknown_names() -> None:
    assert resolve_transport("HTTP") is ManagedTransport.HTTP
    assert resolve_transport("stdio") is ManagedTransport.STDIO
    for bad in ("sse", "streamable-http", ""):
        with pytest.raises(ConfigurationError):
            resolve_transport(bad)


@pytest.mark.parametrize(
    "fields",
    [
        {"url": "http://memory.quantumaipartners.com/mcp"},
        {
            "url": credentialed_url(
                "https", "user", placeholder("userinfo"), "memory.quantumaipartners.com/mcp"
            )
        },
        {"url": "https://memory.quantumaipartners.com/mcp?token=x"},
        {"client_id": " "},
        {"scopes": ()},
        {"command": "/usr/bin/python3"},
    ],
)
def test_http_entry_model_rejects_unsafe_shapes(fields: dict) -> None:
    base = {
        "key": MANAGED_SERVER_KEY,
        "transport": ManagedTransport.HTTP,
        "url": MEMORY_RESOURCE_IDENTIFIER,
        "client_id": CURSOR_NATIVE_CLIENT_ID,
        "scopes": MEMORY_OAUTH_SCOPES,
    }
    with pytest.raises(ValidationError):
        ManagedServerEntry(**{**base, **fields})


def test_entry_model_has_no_field_for_a_credential() -> None:
    for name in ("env", "headers", "client_secret", "token"):
        with pytest.raises(ValidationError):
            ManagedServerEntry(
                key=MANAGED_SERVER_KEY,
                transport=ManagedTransport.HTTP,
                url=MEMORY_RESOURCE_IDENTIFIER,
                client_id=CURSOR_NATIVE_CLIENT_ID,
                scopes=MEMORY_OAUTH_SCOPES,
                **{name: "x"},
            )


def test_stdio_entry_model_rejects_remote_fields() -> None:
    with pytest.raises(ValidationError):
        ManagedServerEntry(key=MANAGED_SERVER_KEY, command="/usr/bin/python3", url="https://x/y")


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def test_http_install_writes_entry_atomically_at_0600(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    receipt = configurator.install()
    assert receipt.status == ClientConfigStatus.COMPLETE
    assert receipt.changed is True
    assert receipt.transport is ManagedTransport.HTTP
    assert receipt.server_url == MEMORY_RESOURCE_IDENTIFIER
    assert receipt.command_argv == ()
    assert _read(configurator.path)["mcpServers"][MANAGED_SERVER_KEY] == EXPECTED_HTTP_ENTRY
    assert stat.S_IMODE(os.stat(configurator.path).st_mode) == 0o600
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_http_reinstall_is_idempotent(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    first = configurator.install()
    again = configurator.install()
    assert again.status == ClientConfigStatus.UNCHANGED
    assert again.changed is False
    assert again.pre_sha256 == again.post_sha256 == first.post_sha256
    assert not list(tmp_path.glob("mcp.json.backup.*"))


def test_http_install_preserves_unmanaged_servers_and_keys(tmp_path: Path) -> None:
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps({"mcpServers": {"other": {"url": "https://example.com/mcp"}}, "extra": 1}),
        encoding="utf-8",
    )
    receipt = _http(tmp_path).install()
    assert receipt.preserved_server_keys == ("other",)
    written = _read(path)
    assert written["extra"] == 1
    assert written["mcpServers"]["other"] == {"url": "https://example.com/mcp"}


def test_http_install_replaces_a_stdio_entry_with_backup(tmp_path: Path) -> None:
    stdio = CursorClientConfigurator(tmp_path / "mcp.json", transport="stdio")
    stdio.install()
    receipt = _http(tmp_path).install()
    assert receipt.status == ClientConfigStatus.COMPLETE
    assert receipt.backup_path is not None
    backup = _read(Path(receipt.backup_path))
    assert "command" in backup["mcpServers"][MANAGED_SERVER_KEY]
    assert _read(stdio.path)["mcpServers"][MANAGED_SERVER_KEY] == EXPECTED_HTTP_ENTRY


def test_http_dry_run_writes_nothing(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    receipt = configurator.install(dry_run=True)
    assert receipt.status == ClientConfigStatus.DRY_RUN
    assert not configurator.path.exists()


def test_http_inspect_and_status_report_transport(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    configurator.install()
    inspection = configurator.inspect()
    assert inspection.managed_entry_current is True
    assert inspection.managed_entry_transport is ManagedTransport.HTTP
    assert inspection.managed_entry_has_credential is False
    status = configurator.status()
    assert status.status == ClientConfigStatus.COMPLETE
    assert status.warnings == ()


@pytest.mark.parametrize(
    "tamper",
    [
        lambda entry: entry["auth"].__setitem__("CLIENT_SECRET", "s3cr3t"),
        lambda entry: entry.__setitem__("headers", {"Authorization": "Bearer abc"}),
        lambda entry: entry.__setitem__(
            "url",
            credentialed_url(
                "https", "u", placeholder("userinfo"), "memory.quantumaipartners.com/mcp"
            ),
        ),
    ],
)
def test_http_status_flags_a_credential_as_drift(tmp_path: Path, tamper) -> None:
    configurator = _http(tmp_path)
    configurator.install()
    config = _read(configurator.path)
    tamper(config["mcpServers"][MANAGED_SERVER_KEY])
    configurator.path.write_text(json.dumps(config), encoding="utf-8")
    inspection = configurator.inspect()
    assert inspection.managed_entry_has_credential is True
    assert inspection.managed_entry_current is False
    status = configurator.status()
    assert status.status == ClientConfigStatus.BLOCKED
    assert any("credentials are forbidden" in warning for warning in status.warnings)
    # Re-install repairs the drift; the receipt never echoes the credential.
    repaired = configurator.install()
    assert repaired.status == ClientConfigStatus.COMPLETE
    assert _read(configurator.path)["mcpServers"][MANAGED_SERVER_KEY] == EXPECTED_HTTP_ENTRY
    for marker in ("s3cr3t", "Bearer abc", "u:p@"):
        assert marker not in repaired.model_dump_json()


def test_http_uninstall_removes_only_the_managed_key(tmp_path: Path) -> None:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    configurator = _http(tmp_path)
    configurator.install()
    receipt = configurator.uninstall()
    assert receipt.status == ClientConfigStatus.COMPLETE
    assert _read(path)["mcpServers"] == {"other": {"command": "x"}}
    assert configurator.uninstall().status == ClientConfigStatus.UNCHANGED


def test_http_receipts_never_carry_a_credential(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    receipts = [
        configurator.install(dry_run=True),
        configurator.install(),
        configurator.install(),
        configurator.status(),
        configurator.uninstall(),
    ]
    for receipt in receipts:
        payload = receipt.model_dump_json()
        for marker in _CREDENTIAL_MARKERS:
            assert marker not in payload


# ---------------------------------------------------------------------------
# Proof boundary
# ---------------------------------------------------------------------------


def test_probe_never_claims_proof_for_a_remote_entry(tmp_path: Path) -> None:
    configurator = _http(tmp_path)
    configurator.install()
    probe = probe_installed_entry(configurator.path, timeout_seconds=5)
    assert probe.status == ClientConfigStatus.BLOCKED
    assert probe.command_argv == ()
    assert probe.argv_source == "installed"
    assert any("host-managed" in reason for reason in probe.reasons)


def test_cli_http_lifecycle_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "mcp.json"

    def run(*args: str) -> tuple[int, dict]:
        code = main(["client", "cursor", *args, "--path", str(path), "--transport", "http"])
        return code, json.loads(capsys.readouterr().out)

    code, installed = run("install")
    assert code == 0 and installed["status"] == "complete"
    assert installed["transport"] == "http"
    assert installed["server_url"] == MEMORY_RESOURCE_IDENTIFIER
    code, again = run("install")
    assert code == 0 and again["status"] == "unchanged"
    code, status = run("status")
    assert code == 0 and status["status"] == "complete"
    code, verified = run("verify")
    assert code == 1 and verified["status"] == "blocked"
    code, removed = run("uninstall")
    assert code == 0 and removed["status"] == "complete"


def test_cli_verify_without_config_does_not_probe_a_remote_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    code = main(["client", "cursor", "verify", "--transport", "http"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["status"] == "blocked"
    assert payload["command_argv"] == []
