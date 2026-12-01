"""The operator-pinned identity authority receipt: validation and startup.

``L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`` holds the consumer's
``l9.projection-receipt/v1`` (ADR-083, 2026-12-01). An unset, empty or
malformed receipt is never defaulted: it refuses every canonical identity
assertion, and a signed-agent HTTP server refuses to start without it. The
coordinate binding itself is tested in ``test_identity_authority_revision.py``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.signed_assertion import (
    IdentityAuthorityReceipt,
    load_identity_authority_receipt,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts.identity import IDENTITY_AUTHORITY_RECEIPT_ENV
from l9_graphite_memory.errors import AuthenticationError, ConfigurationError
from l9_graphite_memory.runtime import MemoryRuntime
from l9_graphite_memory.services import MemoryService
from tests.unit.test_identity_authority_revision import (
    CANONICAL_IDENTITY_RECEIPT,
    _assertion,
    _pin,
    _receipt,
    _verify,
)


def test_receipt_from_the_environment_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    _pin(monkeypatch, CANONICAL_IDENTITY_RECEIPT)
    assert load_identity_authority_receipt() == IdentityAuthorityReceipt.from_receipt(
        CANONICAL_IDENTITY_RECEIPT
    )


def test_explicit_environment_mapping_is_read() -> None:
    environ = {IDENTITY_AUTHORITY_RECEIPT_ENV: json.dumps(CANONICAL_IDENTITY_RECEIPT)}
    bound = load_identity_authority_receipt(environ)
    assert bound.global_identity_authority_revision == ("d0d292721046cc5e6e5083ee798aa652728d9af1")


def test_unknown_receipt_members_are_ignored() -> None:
    receipt = _receipt()
    receipt["projection"]["profile_digest"] = "sha256:" + "f" * 64
    receipt["extra"] = {"anything": True}
    assert IdentityAuthorityReceipt.from_receipt(receipt) == IdentityAuthorityReceipt.from_receipt(
        CANONICAL_IDENTITY_RECEIPT
    )


# --- missing or malformed configuration refuses, never defaults -------------


@pytest.mark.parametrize("value", [None, "", "   "])
def test_unconfigured_receipt_refuses(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(IDENTITY_AUTHORITY_RECEIPT_ENV, raising=False)
    else:
        monkeypatch.setenv(IDENTITY_AUTHORITY_RECEIPT_ENV, value)
    with pytest.raises(AuthenticationError, match=f"{IDENTITY_AUTHORITY_RECEIPT_ENV} is not"):
        _verify(_assertion())


def _mutate(path: tuple[str, ...], value: object) -> dict[str, Any]:
    receipt = _receipt()
    node: Any = receipt
    for key in path[:-1]:
        node = node[key]
    if value is _DELETE:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return receipt


_DELETE = object()

MALFORMED_RECEIPTS = {
    "not json": "{not json",
    "not an object": "[]",
    "wrong schema": _mutate(("schema",), "l9.projection-receipt/v2"),
    "other projection": _mutate(("projection", "artifact_ref"), "l9.projection/other@1"),
    "other authority repository": _mutate(("projection", "source_repository"), "Fork/.github"),
    "short revision": _mutate(("projection", "source_revision"), "d0d29272"),
    "uppercase revision": _mutate(
        ("projection", "source_revision"), "D0D292721046CC5E6E5083EE798AA652728D9AF1"
    ),
    "missing revision": _mutate(("projection", "source_revision"), _DELETE),
    "missing output digest": _mutate(("output", "digest"), _DELETE),
    "output digest not semantic": _mutate(("output", "digest"), "39e727f9"),
    "other actor registry": _mutate(
        ("projection", "sources", "actor_registry", "artifact_ref"), "l9.actor-registry/other@1"
    ),
    "missing surface registry": _mutate(("projection", "sources", "surface_registry"), _DELETE),
    "surface registry not an object": _mutate(
        ("projection", "sources", "surface_registry"), "sha256:" + "7" * 64
    ),
}


@pytest.mark.parametrize("name", sorted(MALFORMED_RECEIPTS))
def test_malformed_receipt_refuses(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    _pin(monkeypatch, MALFORMED_RECEIPTS[name])
    with pytest.raises(
        AuthenticationError,
        match=f"{IDENTITY_AUTHORITY_RECEIPT_ENV} is not a valid identity authority receipt",
    ):
        load_identity_authority_receipt()
    with pytest.raises(AuthenticationError):
        _verify(_assertion())


# --- a signed-agent HTTP server refuses to start without the receipt ---------

_AGENT = "claude-code"


def _signed_agent_runtime(monkeypatch: pytest.MonkeyPatch) -> MemoryRuntime:
    monkeypatch.setenv("L9_MEMORY_AGENT_SIGNING_KEYS_JSON", json.dumps({_AGENT: "k" * 32}))
    monkeypatch.setenv(
        "L9_MEMORY_AGENT_GRANTS_JSON",
        json.dumps({_AGENT: {"read_namespaces": ["receipt-proof"]}}),
    )
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    settings = MemorySettings(http_auth_required=True, http_auth_mode="signed-agent")
    return MemoryRuntime(settings=settings, service=service)


@pytest.mark.parametrize("value", [None, "", "{not json"])
def test_signed_agent_http_refuses_to_start_without_a_valid_receipt(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    pytest.importorskip("fastapi")
    from l9_graphite_memory.server import create_http_app

    if value is None:
        monkeypatch.delenv(IDENTITY_AUTHORITY_RECEIPT_ENV, raising=False)
    else:
        monkeypatch.setenv(IDENTITY_AUTHORITY_RECEIPT_ENV, value)
    runtime = _signed_agent_runtime(monkeypatch)
    try:
        with pytest.raises(ConfigurationError, match="signed-agent identity cannot start"):
            create_http_app(runtime)
    finally:
        runtime.close()


def test_signed_agent_http_starts_with_the_pinned_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    from l9_graphite_memory.server import create_http_app

    _pin(monkeypatch, CANONICAL_IDENTITY_RECEIPT)
    runtime = _signed_agent_runtime(monkeypatch)
    try:
        assert create_http_app(runtime) is not None
    finally:
        runtime.close()
