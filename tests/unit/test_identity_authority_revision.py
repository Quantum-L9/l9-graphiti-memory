"""Identity authority coordinates come from the operator-pinned projection receipt.

A resolved identity assertion must carry the ``Quantum-L9/.github`` revision and
the identity projection, actor registry and surface registry digests of the
projection receipt the server operator pinned in
``L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`` (ADR-083, 2026-12-01). There is no
built-in revision: an unset, malformed or mismatched receipt refuses every
canonical assertion, and the receipt is never read from the assertion itself.

The receipt below is a committed copy, not a network read. Provenance:
Quantum-L9/Cursor-Governance#1270 (head ``35f4bc38``),
``generated/governance/canonical_identity.receipt.yaml``, projected at
``Quantum-L9/.github`` ``d0d29272``.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

import l9_graphite_memory.contracts.identity as identity_contract
from l9_graphite_memory.authz.signed_assertion import (
    identity_assertion_hmac,
    load_identity_authority_receipt,
    local_assertion_digest,
    verify_canonical_identity_assertion,
)
from l9_graphite_memory.contracts.identity import (
    AGENT_BINDINGS_REF,
    IDENTITY_AUTHORITY_RECEIPT_ENV,
    IDENTITY_BINDING_REF,
    IDENTITY_PROJECTION_REF,
    IDENTITY_RESOLVER_REF,
    MEMORY_PRODUCT_REF,
    IdentityAuthorityReceipt,
)
from l9_graphite_memory.errors import AuthenticationError

#: Committed copy of the consumer's ``l9.projection-receipt/v1``.
CANONICAL_IDENTITY_RECEIPT: dict[str, Any] = {
    "schema": "l9.projection-receipt/v1",
    "projection": {
        "artifact_ref": "l9.projection/cursor-governance-identity@1",
        "profile_ref": "l9.projection/cursor-governance-identity@1",
        "profile_digest": (
            "sha256:0eb691b922a71e5d2ee335b42f28dcd7ec457f8f4a90b542dff3e361d4a8bb6a"
        ),
        "source_repository": "Quantum-L9/.github",
        "source_revision": "d0d292721046cc5e6e5083ee798aa652728d9af1",
        "sources": {
            "actor_registry": {
                "artifact_ref": "l9.actor-registry/global@1",
                "digest": (
                    "sha256:942f9274770c44a28083645782715b5dd5b81cd2b4dfd0c4abc8cf0421ec5ddf"
                ),
            },
            "surface_registry": {
                "artifact_ref": "l9.surface-registry/global@1",
                "digest": (
                    "sha256:761b6cb77396e98a4b1d0420d7e6cd24af21f5fdd7cd273ffae3903d85af2245"
                ),
            },
        },
    },
    "output": {
        "path": "generated/governance/canonical_identity.yaml",
        "schema": "l9.projection.cursor-governance-identity/v1",
        "digest": "sha256:39e727f9a734d452e7bdf97728046470142f9dc7d9bad0ca69a09eb8d0984f29",
    },
    "generator": {
        "id": "cursor-governance.canonical-identity-projector/v1",
        "deterministic": True,
    },
}

#: Revisions earlier releases pinned as a constant. Each must now be refused.
SUPERSEDED_REVISIONS = (
    "08b2d072651083011a708c1ffd07497fc0d0e6b3",
    "9b27869dd893fcd28f76f99c9184a90435542c76",
)
BOUND_COORDINATES = (
    "global_identity_authority_revision",
    "identity_projection_digest",
    "actor_registry_digest",
    "surface_registry_digest",
)

_KEY = "identity-authority-receipt-test-key"
_AGENT = "claude-code"
_ACTOR = f"l9.actor-registry/global@1#{_AGENT}"


def _receipt() -> dict[str, Any]:
    return copy.deepcopy(CANONICAL_IDENTITY_RECEIPT)


def _pin(monkeypatch: pytest.MonkeyPatch, receipt: object) -> None:
    text = receipt if isinstance(receipt, str) else json.dumps(receipt)
    monkeypatch.setenv(IDENTITY_AUTHORITY_RECEIPT_ENV, text)


def _assertion(**overrides: str) -> dict[str, Any]:
    """An assertion built the way the consumer builds it from the receipt."""

    projection = CANONICAL_IDENTITY_RECEIPT["projection"]
    sources = projection["sources"]
    coordinates = {
        "global_identity_authority_revision": projection["source_revision"],
        "identity_projection_ref": IDENTITY_PROJECTION_REF,
        "identity_projection_digest": CANONICAL_IDENTITY_RECEIPT["output"]["digest"],
        "actor_registry_digest": sources["actor_registry"]["digest"],
        "surface_registry_digest": sources["surface_registry"]["digest"],
        "identity_binding_ref": IDENTITY_BINDING_REF,
        "agent_bindings_ref": AGENT_BINDINGS_REF,
    }
    coordinates.update(overrides)
    return {
        "schema": "l9.identity-assertion/v1",
        "subject_ref": _ACTOR,
        "product_ref": MEMORY_PRODUCT_REF,
        "resolved_dimensions": {
            "actor_identity": _ACTOR,
            "release_identity": "unknown",
            "runtime_identity": "unknown",
            "surface_identity": "l9.surface-registry/global@1#claude-code-cli",
        },
        "bindings": [IDENTITY_BINDING_REF, f"{AGENT_BINDINGS_REF}#{_AGENT}"],
        "evidence_refs": [
            IDENTITY_PROJECTION_REF,
            IDENTITY_BINDING_REF,
            f"{AGENT_BINDINGS_REF}#{_AGENT}",
        ],
        "resolver_ref": IDENTITY_RESOLVER_REF,
        "governing_coordinates": coordinates,
        "result": "resolved",
        "provenance": {"runtime_evidence_digest": "sha256:" + "b" * 64},
    }


def _verify(body: dict[str, Any], **kwargs: Any):
    digest = local_assertion_digest(body)
    sealed = {**body, "assertion_digest": digest}
    return verify_canonical_identity_assertion(
        sealed,
        supplied_hmac=identity_assertion_hmac(digest, _KEY),
        agent_id=_AGENT,
        signing_key=_KEY,
        **kwargs,
    )


# --- the constant is gone ---------------------------------------------------


def test_no_built_in_authority_revision_remains() -> None:
    assert not hasattr(identity_contract, "GLOBAL_IDENTITY_AUTHORITY_REVISION")


# --- the pinned receipt binds all four coordinates --------------------------


def test_receipt_yields_the_four_bound_coordinates() -> None:
    bound = IdentityAuthorityReceipt.from_receipt(CANONICAL_IDENTITY_RECEIPT)
    assert bound.model_dump() == {
        "global_identity_authority_revision": "d0d292721046cc5e6e5083ee798aa652728d9af1",
        "identity_projection_digest": (
            "sha256:39e727f9a734d452e7bdf97728046470142f9dc7d9bad0ca69a09eb8d0984f29"
        ),
        "actor_registry_digest": (
            "sha256:942f9274770c44a28083645782715b5dd5b81cd2b4dfd0c4abc8cf0421ec5ddf"
        ),
        "surface_registry_digest": (
            "sha256:761b6cb77396e98a4b1d0420d7e6cd24af21f5fdd7cd273ffae3903d85af2245"
        ),
    }
    assert set(bound.model_dump()) == set(BOUND_COORDINATES)


def test_assertion_matching_the_pinned_receipt_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pin(monkeypatch, CANONICAL_IDENTITY_RECEIPT)
    parsed = _verify(_assertion())
    assert parsed.governing_coordinates["global_identity_authority_revision"] == (
        "d0d292721046cc5e6e5083ee798aa652728d9af1"
    )


def test_explicit_receipt_argument_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(IDENTITY_AUTHORITY_RECEIPT_ENV, raising=False)
    bound = IdentityAuthorityReceipt.from_receipt(CANONICAL_IDENTITY_RECEIPT)
    assert _verify(_assertion(), authority_receipt=bound).result == "resolved"


@pytest.mark.parametrize("revision", SUPERSEDED_REVISIONS)
def test_superseded_revision_is_refused(monkeypatch: pytest.MonkeyPatch, revision: str) -> None:
    _pin(monkeypatch, CANONICAL_IDENTITY_RECEIPT)
    with pytest.raises(
        AuthenticationError,
        match="global_identity_authority_revision is not d0d292721046cc5e6e5083ee798aa652728d9af1",
    ):
        _verify(_assertion(global_identity_authority_revision=revision))


@pytest.mark.parametrize("coordinate", BOUND_COORDINATES)
def test_coordinate_differing_from_the_receipt_is_refused(
    monkeypatch: pytest.MonkeyPatch, coordinate: str
) -> None:
    _pin(monkeypatch, CANONICAL_IDENTITY_RECEIPT)
    other = "c" * 40 if coordinate == "global_identity_authority_revision" else "sha256:" + "c" * 64
    with pytest.raises(AuthenticationError, match=f"governing coordinate {coordinate} is not"):
        _verify(_assertion(**{coordinate: other}))


def test_a_different_pinned_receipt_refuses_the_same_assertion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The operator's receipt decides: re-pinning moves the accepted revision."""

    receipt = _receipt()
    receipt["projection"]["source_revision"] = "e" * 40
    _pin(monkeypatch, receipt)
    with pytest.raises(AuthenticationError, match="global_identity_authority_revision is not"):
        _verify(_assertion())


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


def test_receipt_smuggled_into_the_assertion_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request cannot supply the receipt: assertion members never reach the binding."""

    monkeypatch.delenv(IDENTITY_AUTHORITY_RECEIPT_ENV, raising=False)
    body = _assertion()
    body["identity_authority_receipt"] = CANONICAL_IDENTITY_RECEIPT
    body["governing_coordinates"]["identity_authority_receipt"] = json.dumps(
        CANONICAL_IDENTITY_RECEIPT
    )
    with pytest.raises(AuthenticationError, match=f"{IDENTITY_AUTHORITY_RECEIPT_ENV} is not"):
        _verify(body)
