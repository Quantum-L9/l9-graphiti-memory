"""The pinned identity authority revision tracks the consumer's canonical receipt.

``GLOBAL_IDENTITY_AUTHORITY_REVISION`` must equal the ``Quantum-L9/.github``
revision the consumer's identity projection was generated from. When the
consumer re-projects and the pin is not moved, every resolved assertion is
refused at the agent door. These tests make that drift fail here, at the pin,
instead of in the consumer's exact-head lifecycle proof.

The receipt fields below are a committed copy, not a network read. Provenance:
Quantum-L9/Cursor-Governance#1270 (head ``35f4bc38``),
``generated/governance/canonical_identity.receipt.yaml``, projected at
``Quantum-L9/.github`` ``d0d29272``. When the consumer re-projects again, copy
the new receipt fields here and move the pin in the same change.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.authz.signed_assertion import (
    identity_assertion_hmac,
    local_assertion_digest,
    verify_canonical_identity_assertion,
)
from l9_graphite_memory.contracts.identity import (
    AGENT_BINDINGS_REF,
    GLOBAL_IDENTITY_AUTHORITY_REVISION,
    IDENTITY_BINDING_REF,
    IDENTITY_PROJECTION_REF,
    IDENTITY_RESOLVER_REF,
    MEMORY_PRODUCT_REF,
)
from l9_graphite_memory.errors import AuthenticationError

#: Committed copy of the consumer's ``l9.projection-receipt/v1`` fields the
#: assertion's governing coordinates are built from.
CANONICAL_IDENTITY_RECEIPT = {
    "schema": "l9.projection-receipt/v1",
    "projection": {
        "artifact_ref": "l9.projection/cursor-governance-identity@1",
        "source_repository": "Quantum-L9/.github",
        "source_revision": "d0d292721046cc5e6e5083ee798aa652728d9af1",
        "sources": {
            "actor_registry": {
                "digest": (
                    "sha256:942f9274770c44a28083645782715b5dd5b81cd2b4dfd0c4abc8cf0421ec5ddf"
                ),
            },
            "surface_registry": {
                "digest": (
                    "sha256:761b6cb77396e98a4b1d0420d7e6cd24af21f5fdd7cd273ffae3903d85af2245"
                ),
            },
        },
    },
    "output": {
        "digest": "sha256:39e727f9a734d452e7bdf97728046470142f9dc7d9bad0ca69a09eb8d0984f29",
    },
}

#: Revisions earlier releases pinned. Each must now be refused.
SUPERSEDED_REVISIONS = (
    "08b2d072651083011a708c1ffd07497fc0d0e6b3",
    "9b27869dd893fcd28f76f99c9184a90435542c76",
)

_KEY = "identity-authority-revision-test-key"
_AGENT = "claude-code"
_ACTOR = f"l9.actor-registry/global@1#{_AGENT}"


def _receipt_assertion(revision: str) -> dict:
    """An assertion built the way the consumer builds it from the receipt."""

    projection = CANONICAL_IDENTITY_RECEIPT["projection"]
    sources = projection["sources"]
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
        "governing_coordinates": {
            "global_identity_authority_revision": revision,
            "identity_projection_ref": IDENTITY_PROJECTION_REF,
            "identity_projection_digest": CANONICAL_IDENTITY_RECEIPT["output"]["digest"],
            "actor_registry_digest": sources["actor_registry"]["digest"],
            "surface_registry_digest": sources["surface_registry"]["digest"],
            "identity_binding_ref": IDENTITY_BINDING_REF,
            "agent_bindings_ref": AGENT_BINDINGS_REF,
        },
        "result": "resolved",
        "provenance": {"runtime_evidence_digest": "sha256:" + "b" * 64},
    }


def _verify(body: dict):
    digest = local_assertion_digest(body)
    sealed = {**body, "assertion_digest": digest}
    return verify_canonical_identity_assertion(
        sealed,
        supplied_hmac=identity_assertion_hmac(digest, _KEY),
        agent_id=_AGENT,
        signing_key=_KEY,
    )


def test_pin_equals_the_canonical_receipt_source_revision() -> None:
    assert (
        GLOBAL_IDENTITY_AUTHORITY_REVISION
        == (CANONICAL_IDENTITY_RECEIPT["projection"]["source_revision"])
    )


def test_assertion_built_from_the_canonical_receipt_is_accepted() -> None:
    revision = CANONICAL_IDENTITY_RECEIPT["projection"]["source_revision"]
    parsed = _verify(_receipt_assertion(revision))
    assert parsed.governing_coordinates["global_identity_authority_revision"] == revision


@pytest.mark.parametrize("revision", SUPERSEDED_REVISIONS)
def test_superseded_revision_is_refused(revision: str) -> None:
    assert revision != GLOBAL_IDENTITY_AUTHORITY_REVISION
    with pytest.raises(
        AuthenticationError,
        match="governing coordinate global_identity_authority_revision is not "
        + GLOBAL_IDENTITY_AUTHORITY_REVISION,
    ):
        _verify(_receipt_assertion(revision))


def test_missing_revision_is_refused() -> None:
    body = _receipt_assertion(GLOBAL_IDENTITY_AUTHORITY_REVISION)
    del body["governing_coordinates"]["global_identity_authority_revision"]
    with pytest.raises(
        AuthenticationError,
        match="governing coordinate global_identity_authority_revision is missing",
    ):
        _verify(body)
