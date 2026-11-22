# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_17.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-17: the password-file URL escapes userinfo and brackets IPv6 hosts."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from l9_graphite_memory.active.credentials import (
    CredentialResolutionError,
    RedisCredentialSettings,
    resolve_redis_credential,
)


def _secret(tmp_path: Path, value: str) -> Path:
    path = tmp_path / "password"
    path.write_text(value, encoding="utf-8")
    path.chmod(0o600)
    return path


@pytest.mark.parametrize("password", ["p@ss:w/rd%", "a#b?c d", "plain"])
def test_reserved_characters_round_trip(tmp_path: Path, password: str) -> None:
    resolved = resolve_redis_credential(
        RedisCredentialSettings(
            username="us:er@x",
            password_file=_secret(tmp_path, password),
            host="redis.internal",
            port=6380,
        ),
        environ={},
    )
    parts = urlsplit(resolved.redis_url)
    assert parts.hostname == "redis.internal"
    assert parts.port == 6380
    assert unquote(parts.password or "") == password
    assert unquote(parts.username or "") == "us:er@x"


def test_ipv6_host_is_bracketed(tmp_path: Path) -> None:
    resolved = resolve_redis_credential(
        RedisCredentialSettings(password_file=_secret(tmp_path, "pw"), host="::1"),
        environ={},
    )
    parts = urlsplit(resolved.redis_url)
    assert parts.hostname == "::1"


def test_secret_is_not_in_the_validation_error(tmp_path: Path) -> None:
    with pytest.raises(CredentialResolutionError) as excinfo:
        resolve_redis_credential(
            RedisCredentialSettings(password_file=_secret(tmp_path, "s3cr3t"), host="/"),
            environ={},
        )
    assert "s3cr3t" not in str(excinfo.value)
