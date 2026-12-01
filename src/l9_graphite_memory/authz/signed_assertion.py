# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/authz/signed_assertion.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.4.0
#   updated: 2026-09-13

"""HMAC-SHA256 agent assertion tokens for stdio MCP trust-model-2.

Format: ``<agent_id>.<exp_unix>.<nonce>.<hex_signature>``

The payload signed is the ASCII string ``<agent_id>|<exp_unix>|<nonce>``.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import re
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator

from l9_graphite_memory.authz.derived_grants import expand_grant_field
from l9_graphite_memory.contracts.identity import (
    ACTOR_REGISTRY_PREFIX,
    AGENT_BINDINGS_REF,
    IDENTITY_ASSERTION_SCHEMA,
    IDENTITY_AUTHORITY_RECEIPT_ENV,
    IDENTITY_BINDING_REF,
    IDENTITY_PROJECTION_REF,
    IDENTITY_RESOLVER_REF,
    MEMORY_PRODUCT_REF,
    REQUIRED_GOVERNING_COORDINATES,
    SEMANTIC_DIGEST_COORDINATES,
    SURFACE_REGISTRY_PREFIX,
    IdentityAssertion,
    MemoryPrincipal,
)
from l9_graphite_memory.errors import AuthenticationError

if TYPE_CHECKING:
    from l9_graphite_memory.config import MemorySettings

_SEP = "."
_PAYLOAD_SEP = "|"
# ASCII: a bare \d also matches non-ASCII digits, which int() would accept.
_EXP_RE = re.compile(r"\A\d{1,12}\Z", re.ASCII)
_SIGNATURE_RE = re.compile(r"\A[0-9a-f]{64}\Z")


class AgentDoorGrant(BaseModel):
    """Typed principal claims for one agent id in ``L9_MEMORY_AGENT_GRANTS_JSON``.

    The bearer door has validated its claims at the trust boundary since
    :class:`~l9_graphite_memory.config.TokenPrincipalConfig`; this is the same
    kind of boundary and now resolves the same way. Hand-coercing the decoded
    JSON instead is how ``is_admin`` became reachable from a string: Python's
    ``bool("false")`` is ``True``, so a quoted flag in trusted configuration
    silently produced a tenant administrator. Pydantic parses ``"false"`` as
    ``False`` and refuses anything that is not a boolean at all.

    ``extra="forbid"`` matches the precedent and is deliberate rather than
    incidental: an unrecognised key in this blob is malformed trusted
    configuration, and the door has no way to honour it. ``maintain_namespaces``
    is one such key — the door has never granted maintain authority, so a
    config carrying it was silently having it dropped. It is now an error that
    says so, which is fail-closed and grants nothing new.
    """

    model_config = ConfigDict(extra="forbid")

    principal_id: str | None = Field(default=None, min_length=1, max_length=200)
    user_id: str | None = Field(default=None, max_length=200)
    roles: tuple[str, ...] = ()
    read_namespaces: tuple[str, ...] = ()
    write_namespaces: tuple[str, ...] = ()
    promote_namespaces: tuple[str, ...] = ()
    is_admin: bool = False

    @field_validator("read_namespaces", "write_namespaces", "promote_namespaces", mode="after")
    @classmethod
    def _expand_derived_grants(
        cls, value: tuple[str, ...], info: ValidationInfo
    ) -> tuple[str, ...]:
        # ADR-107: `@l9-repositories` expands here, once, at grant load.
        return expand_grant_field(str(info.field_name), value)


def signing_keys_from_config(raw: Mapping[str, Any]) -> dict[str, str]:
    """Validate decoded ``L9_MEMORY_AGENT_SIGNING_KEYS_JSON`` key material.

    :func:`verify_assertion` passes whatever it is given to ``hmac.new``, which
    raises ``TypeError`` for a non-string, non-bytes key. That is not an
    authentication outcome and escapes the door as an unhandled error, so key
    material is typed here instead — before any assertion is checked against it.
    """

    validated: dict[str, str] = {}
    for agent_id, key_material in raw.items():
        if not isinstance(agent_id, str) or not agent_id:
            raise AuthenticationError(
                "L9_MEMORY_AGENT_SIGNING_KEYS_JSON keys must be non-empty agent ids"
            )
        if not isinstance(key_material, str) or not key_material:
            raise AuthenticationError(
                "L9_MEMORY_AGENT_SIGNING_KEYS_JSON key material for "
                f"agent_id={agent_id!r} must be a non-empty string"
            )
        validated[agent_id] = key_material
    return validated


def agent_grant_from_config(agent_id: str, raw: Any) -> AgentDoorGrant:
    """Validate one agent's decoded grant object, or fail closed.

    An absent, empty, or non-object grant keeps the door's existing message;
    a present but malformed one is reported per offending field rather than
    coerced into a principal.
    """

    if not raw or not isinstance(raw, dict):
        raise AuthenticationError(
            f"no grants configured for agent_id={agent_id!r} in L9_MEMORY_AGENT_GRANTS_JSON"
        )
    try:
        return AgentDoorGrant.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
            for error in exc.errors()
        )
        raise AuthenticationError(
            f"malformed signed-agent grant for agent_id={agent_id!r} in "
            f"L9_MEMORY_AGENT_GRANTS_JSON: {details}"
        ) from exc


def decode_json_object(raw: str, name: str) -> dict[str, Any]:
    """Decode a JSON object from trusted configuration or a credential carrier, or refuse."""

    try:
        decoded = json.loads(raw)
    except (ValueError, RecursionError) as exc:  # JSONDecodeError is a ValueError
        raise AuthenticationError(f"{name} is not valid JSON: {type(exc).__name__}") from exc
    if not isinstance(decoded, dict):
        raise AuthenticationError(f"{name} must be a JSON object")
    return decoded


def agent_principal(
    settings: MemorySettings,
    agent_id: str,
    grant: AgentDoorGrant,
    *,
    auth_method: str,
) -> MemoryPrincipal:
    """The principal a verified signed agent is served under, on any transport.

    Every claim comes from the server: the tenant coordinates from settings and
    the roles and namespaces from the agent's validated grant. The stdio door
    and the HTTP door both build their principal here, so a remote agent can
    never hold a claim the same agent would not hold locally.
    """

    return MemoryPrincipal(
        principal_id=grant.principal_id or agent_id,
        tenant_id=settings.local_tenant_id,
        organization_id=settings.local_organization_id,
        workspace_id=settings.local_workspace_id,
        user_id=grant.user_id or None,
        agent_id=agent_id,
        roles=grant.roles,
        read_namespaces=grant.read_namespaces,
        write_namespaces=grant.write_namespaces,
        promote_namespaces=grant.promote_namespaces,
        is_admin=grant.is_admin,
        auth_method=auth_method,
    )


def mint_assertion(
    agent_id: str,
    signing_key: str | bytes,
    *,
    ttl_seconds: int = 3600,
) -> str:
    """Mint a signed assertion token for *agent_id*.

    Returns a dot-separated string ``agent_id.exp_unix.nonce.hex_sig``.
    The ``signing_key`` may be a str (UTF-8 encoded) or raw bytes.
    """
    if not agent_id or _SEP in agent_id:
        raise ValueError(f"agent_id must be non-empty and must not contain '.': {agent_id!r}")
    exp = int(time.time()) + ttl_seconds
    nonce = os.urandom(16).hex()
    payload = f"{agent_id}{_PAYLOAD_SEP}{exp}{_PAYLOAD_SEP}{nonce}"
    key = signing_key.encode("utf-8") if isinstance(signing_key, str) else signing_key
    sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{agent_id}{_SEP}{exp}{_SEP}{nonce}{_SEP}{sig}"


def verify_assertion(
    assertion: str,
    keys_by_agent_id: Mapping[str, str | bytes],
) -> str:
    """Verify *assertion* and return the verified ``agent_id``.

    Raises :class:`~l9_graphite_memory.errors.AuthenticationError` on any
    failure (malformed token, unknown agent, bad signature, expiry).
    """
    parts = assertion.split(_SEP, 3)
    if len(parts) != 4:
        raise AuthenticationError("malformed agent assertion: expected 4 dot-separated parts")
    agent_id, raw_exp, nonce, supplied_sig = parts

    # Shape before arithmetic or comparison: an unbounded exp overflows float
    # arithmetic downstream, and hmac.compare_digest raises TypeError on a
    # non-ASCII str, so neither may reach those operations.
    if _EXP_RE.fullmatch(raw_exp) is None:
        raise AuthenticationError("malformed agent assertion: exp is not an integer")
    if _SIGNATURE_RE.fullmatch(supplied_sig) is None:
        raise AuthenticationError(f"invalid assertion signature for agent_id={agent_id!r}")
    exp = int(raw_exp)

    if time.time() > exp:
        raise AuthenticationError(f"agent assertion expired for agent_id={agent_id!r}")

    key_material = keys_by_agent_id.get(agent_id)
    if key_material is None:
        raise AuthenticationError(f"unknown agent_id in assertion: {agent_id!r}")

    key = key_material.encode("utf-8") if isinstance(key_material, str) else key_material
    payload = f"{agent_id}{_PAYLOAD_SEP}{exp}{_PAYLOAD_SEP}{nonce}"
    expected_sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_sig, supplied_sig):
        raise AuthenticationError(f"invalid assertion signature for agent_id={agent_id!r}")

    return agent_id


def local_assertion_digest(assertion: Mapping[str, Any]) -> str:
    """Local interop digest for ``l9.identity-assertion/v1``.

    This is not global L9 semantic law. ``.github`` requires ``assertion_digest``
    and does not define a canonicalization algorithm, so both sides of this
    door share one implementation rule: copy the object, drop
    ``assertion_digest``, and hash UTF-8 JSON with sorted keys and compact
    separators. The result is prefixed ``sha256:``.
    """

    body = {key: value for key, value in assertion.items() if key != "assertion_digest"}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def identity_assertion_hmac(assertion_digest: str, signing_key: str | bytes) -> str:
    """HMAC-SHA256 of the ASCII assertion digest under the agent's signing key.

    Transport integrity for the identity assertion. It grants no role or
    namespace. The key is the same per-agent secret the signed-agent token uses.
    """

    if not isinstance(assertion_digest, str) or not assertion_digest.isascii():
        raise AuthenticationError("identity assertion digest is not ASCII")
    key = signing_key.encode("utf-8") if isinstance(signing_key, str) else signing_key
    return hmac.new(key, assertion_digest.encode("ascii"), hashlib.sha256).hexdigest()


def _same_secret(expected: str, supplied: object) -> bool:
    if not isinstance(supplied, str):
        return False
    candidate = supplied.strip().lower()
    if not candidate.isascii() or len(candidate) != len(expected):
        return False
    return hmac.compare_digest(expected, candidate)


def _coordinate_fragment(value: object, prefix: str) -> str | None:
    if not isinstance(value, str) or not value.startswith(prefix):
        return None
    fragment = value[len(prefix) :]
    if not fragment or "#" in fragment:
        return None
    return fragment


#: Repository whose main revision the consumed identity projection is
#: generated from.
GLOBAL_IDENTITY_AUTHORITY_REPOSITORY = "Quantum-L9/.github"
IDENTITY_PROJECTION_RECEIPT_SCHEMA = "l9.projection-receipt/v1"
ACTOR_REGISTRY_REF = "l9.actor-registry/global@1"
SURFACE_REGISTRY_REF = "l9.surface-registry/global@1"

_REVISION_PATTERN = r"^[0-9a-f]{40}$"
_SEMANTIC_DIGEST_PATTERN = r"^sha256:[0-9a-f]{64}$"


class IdentityAuthorityReceipt(BaseModel):
    """The four coordinates the operator-pinned projection receipt binds.

    Built only by :meth:`from_receipt` from server-side configuration
    (``IDENTITY_AUTHORITY_RECEIPT_ENV``). A resolved identity assertion must
    carry exactly these values as ``global_identity_authority_revision``,
    ``identity_projection_digest``, ``actor_registry_digest`` and
    ``surface_registry_digest`` (ADR-083, 2026-12-01). It grants nothing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    global_identity_authority_revision: str = Field(pattern=_REVISION_PATTERN)
    identity_projection_digest: str = Field(pattern=_SEMANTIC_DIGEST_PATTERN)
    actor_registry_digest: str = Field(pattern=_SEMANTIC_DIGEST_PATTERN)
    surface_registry_digest: str = Field(pattern=_SEMANTIC_DIGEST_PATTERN)

    @classmethod
    def from_receipt(cls, receipt: Mapping[str, Any]) -> IdentityAuthorityReceipt:
        """Read the bound coordinates from an ``l9.projection-receipt/v1`` mapping.

        Raises ``ValueError`` (``TypeError`` for a non-object) naming the first
        member that is missing or wrong.
        Nothing is defaulted: a receipt for another projection, another
        authority repository or another registry is refused.
        """

        def member(parent: Mapping[str, Any], key: str, where: str) -> Any:
            value = parent.get(key)
            if value is None:
                raise ValueError(f"identity authority receipt lacks {where}{key}")
            return value

        def mapping(parent: Mapping[str, Any], key: str, where: str) -> Mapping[str, Any]:
            value = member(parent, key, where)
            if not isinstance(value, Mapping):
                raise TypeError(f"identity authority receipt {where}{key} is not an object")
            return value

        def expect(parent: Mapping[str, Any], key: str, where: str, expected: str) -> None:
            if member(parent, key, where) != expected:
                raise ValueError(f"identity authority receipt {where}{key} is not {expected}")

        if not isinstance(receipt, Mapping):
            raise TypeError("identity authority receipt is not an object")
        expect(receipt, "schema", "", IDENTITY_PROJECTION_RECEIPT_SCHEMA)
        projection = mapping(receipt, "projection", "")
        expect(projection, "artifact_ref", "projection.", IDENTITY_PROJECTION_REF)
        expect(projection, "source_repository", "projection.", GLOBAL_IDENTITY_AUTHORITY_REPOSITORY)
        sources = mapping(projection, "sources", "projection.")
        actor = mapping(sources, "actor_registry", "projection.sources.")
        expect(actor, "artifact_ref", "projection.sources.actor_registry.", ACTOR_REGISTRY_REF)
        surface = mapping(sources, "surface_registry", "projection.sources.")
        expect(
            surface, "artifact_ref", "projection.sources.surface_registry.", SURFACE_REGISTRY_REF
        )
        output = mapping(receipt, "output", "")
        return cls(
            global_identity_authority_revision=member(projection, "source_revision", "projection."),
            identity_projection_digest=member(output, "digest", "output."),
            actor_registry_digest=member(actor, "digest", "projection.sources.actor_registry."),
            surface_registry_digest=member(
                surface, "digest", "projection.sources.surface_registry."
            ),
        )


@functools.lru_cache(maxsize=4)
def _parse_identity_authority_receipt(text: str) -> IdentityAuthorityReceipt:
    try:
        data = json.loads(text)
        return IdentityAuthorityReceipt.from_receipt(data)
    except (ValueError, TypeError) as exc:
        raise AuthenticationError(
            f"{IDENTITY_AUTHORITY_RECEIPT_ENV} is not a valid identity authority receipt: {exc}"
        ) from exc


def load_identity_authority_receipt(
    environ: Mapping[str, str] | None = None,
) -> IdentityAuthorityReceipt:
    """Read the operator-pinned identity projection receipt.

    The receipt is server-side configuration (``IDENTITY_AUTHORITY_RECEIPT_ENV``),
    never request data. Unset, empty or malformed configuration refuses every
    canonical identity assertion: there is no built-in revision to fall back to
    (ADR-083, 2026-12-01).
    """

    source = os.environ if environ is None else environ
    text = source.get(IDENTITY_AUTHORITY_RECEIPT_ENV, "").strip()
    if not text:
        raise AuthenticationError(
            f"{IDENTITY_AUTHORITY_RECEIPT_ENV} is not configured; "
            "canonical identity assertions are refused"
        )
    return _parse_identity_authority_receipt(text)


def verify_canonical_identity_assertion(
    raw: Mapping[str, Any],
    *,
    supplied_hmac: str,
    agent_id: str,
    signing_key: str | bytes,
    authority_receipt: IdentityAuthorityReceipt | None = None,
) -> IdentityAssertion:
    """Verify canonical identity evidence against the already-authenticated agent.

    Authentication of the signed-agent token has already proved key possession
    for ``agent_id``. This checks that the supplied identity assertion was
    resolved, was not altered in transport, names that same actor, and was
    produced from the identity projection the operator pinned. It does not read
    roles or namespaces from the assertion.

    ``authority_receipt`` defaults to the operator-pinned receipt
    (:func:`load_identity_authority_receipt`); it is never taken from the
    assertion.
    """

    if not isinstance(raw, Mapping):
        raise AuthenticationError("malformed identity assertion JSON")
    if raw.get("schema") != IDENTITY_ASSERTION_SCHEMA:
        raise AuthenticationError("invalid global schema value")
    try:
        parsed = IdentityAssertion.model_validate(dict(raw))
    except ValidationError as exc:
        raise AuthenticationError(f"malformed identity assertion: {exc}") from exc

    expected_digest = local_assertion_digest(raw)
    if not _same_secret(expected_digest, raw.get("assertion_digest")):
        raise AuthenticationError("identity assertion digest mismatch")
    expected_hmac = identity_assertion_hmac(expected_digest, signing_key)
    if not _same_secret(expected_hmac, supplied_hmac):
        raise AuthenticationError("identity assertion HMAC mismatch")

    if parsed.result != "resolved":
        raise AuthenticationError(f"identity assertion result is {parsed.result}")
    if parsed.product_ref != MEMORY_PRODUCT_REF:
        raise AuthenticationError(
            "identity assertion product_ref is not l9-graphiti-memory:product/l9-graphite-memory"
        )
    actor = _coordinate_fragment(parsed.resolved_dimensions.actor_identity, ACTOR_REGISTRY_PREFIX)
    if actor is None:
        raise AuthenticationError("actor identity has the wrong coordinate prefix")
    if actor != agent_id:
        raise AuthenticationError("actor identity does not match the authenticated agent_id")
    if parsed.subject_ref != parsed.resolved_dimensions.actor_identity:
        raise AuthenticationError("subject_ref differs from actor identity")
    surface = parsed.resolved_dimensions.surface_identity
    surface_ok = surface in (None, "unknown") or _coordinate_fragment(
        surface, SURFACE_REGISTRY_PREFIX
    )
    if not surface_ok:
        raise AuthenticationError("malformed surface coordinate")
    receipt = (
        authority_receipt if authority_receipt is not None else (load_identity_authority_receipt())
    )
    _verify_assertion_provenance(parsed, agent_id=agent_id, authority_receipt=receipt)
    return parsed


_SEMANTIC_DIGEST_RE = re.compile(r"\Asha256:[0-9a-f]{64}\Z")


def _verify_assertion_provenance(
    parsed: IdentityAssertion,
    *,
    agent_id: str,
    authority_receipt: IdentityAuthorityReceipt,
) -> None:
    """Require the provenance the global contract makes mandatory on a resolved assertion.

    An assertion that resolves an actor without saying which resolver produced
    it, which identity projection it consulted, which ``.github`` revision that
    projection was generated from, and which bindings tied the runtime to the
    actor is not evidence memory may consume. This is assertion consumption,
    not identity re-derivation: memory compares coordinates to pinned
    constants and to the operator-pinned projection receipt, and never fetches
    the authority it names.
    """

    if not parsed.evidence_refs:
        raise AuthenticationError("identity assertion evidence_refs is empty")
    if parsed.resolver_ref != IDENTITY_RESOLVER_REF:
        raise AuthenticationError(f"identity assertion resolver_ref is not {IDENTITY_RESOLVER_REF}")
    coordinates = parsed.governing_coordinates
    if not coordinates:
        raise AuthenticationError("identity assertion governing_coordinates is empty")
    for key in REQUIRED_GOVERNING_COORDINATES:
        value = coordinates.get(key)
        if not isinstance(value, str) or not value:
            raise AuthenticationError(f"identity assertion governing coordinate {key} is missing")
    for key in SEMANTIC_DIGEST_COORDINATES:
        if _SEMANTIC_DIGEST_RE.fullmatch(coordinates[key]) is None:
            raise AuthenticationError(
                f"identity assertion governing coordinate {key} is not a semantic digest"
            )
    expected = {
        **authority_receipt.model_dump(),
        "identity_projection_ref": IDENTITY_PROJECTION_REF,
        "identity_binding_ref": IDENTITY_BINDING_REF,
        "agent_bindings_ref": AGENT_BINDINGS_REF,
    }
    for key, expected_value in expected.items():
        if coordinates[key] != expected_value:
            raise AuthenticationError(
                f"identity assertion governing coordinate {key} is not {expected_value}"
            )
    required_evidence = (
        IDENTITY_PROJECTION_REF,
        IDENTITY_BINDING_REF,
        f"{AGENT_BINDINGS_REF}#{agent_id}",
    )
    for ref in required_evidence:
        if ref not in parsed.evidence_refs:
            raise AuthenticationError(f"identity assertion evidence_refs lacks {ref}")
