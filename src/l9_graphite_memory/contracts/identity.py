# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/contracts/identity.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Authenticated principal and namespace ownership contracts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Shared contract bounds and the namespace grammar (ADR-006 amendment
# 2026-11-22). One constant per bound, so a producer and its consumers cannot
# drift: every contract that carries a namespace bounds it with
# NAMESPACE_MAX_LENGTH, MemoryPrincipal bounds its tenant and principal ids with
# PRINCIPAL_COMPONENT_MAX_LENGTH, and every field that stores
# MemoryPrincipal.audit_subject accepts AUDIT_SUBJECT_MAX_LENGTH. Grants are
# fnmatchcase patterns (authz/policy.py); a namespace is a literal.

#: Every namespace a record already carries satisfies this bound: canonical
#: records and every request have allowed 300 since the first contract, and the
#: stores persist namespaces as ``TEXT``.
NAMESPACE_MAX_LENGTH = 300

#: Bound on ``MemoryPrincipal.tenant_id`` and ``MemoryPrincipal.principal_id``.
PRINCIPAL_COMPONENT_MAX_LENGTH = 200

#: ``audit_subject`` is ``f"{tenant_id}:{principal_id}"``.
AUDIT_SUBJECT_MAX_LENGTH = 2 * PRINCIPAL_COMPONENT_MAX_LENGTH + 1

#: Characters ``fnmatch`` gives a meaning. A grant may use them; a namespace
#: may not, or the namespace itself would read as a pattern.
NAMESPACE_GLOB_METACHARACTERS = frozenset("*?[]")


def require_namespace(value: str) -> str:
    """Return *value* when it is a literal namespace, else raise ``ValueError``.

    The grammar is deliberately the narrowest one every real namespace
    satisfies: registry slugs (``cursor-governance``, ``ib-odoo-19``), derived
    repository namespaces, and the path-like namespaces callers already use
    (``project-group/l9``, ``l9.constellation/other-repo``). It refuses only the
    fnmatch metacharacters and blank values.
    """

    if not value.strip():
        raise ValueError("namespace cannot be blank")
    found = sorted(NAMESPACE_GLOB_METACHARACTERS.intersection(value))
    if found:
        raise ValueError(
            f"namespace {value!r} contains glob metacharacter(s) {''.join(found)!r}; "
            "a namespace is a literal, only a grant is a pattern"
        )
    return value


def require_namespaces(values: tuple[str, ...]) -> tuple[str, ...]:
    """Apply :func:`require_namespace` and the length bound to every entry."""

    for value in values:
        if len(value) > NAMESPACE_MAX_LENGTH:
            raise ValueError(f"namespace exceeds {NAMESPACE_MAX_LENGTH} characters")
        require_namespace(value)
    return values


#: Local realization of the global ``l9.identity-assertion/v1`` schema.
#: This is evidence of ActorIdentity resolution. It grants no role or namespace.
IDENTITY_ASSERTION_SCHEMA = "l9.identity-assertion/v1"
MEMORY_PRODUCT_REF = "l9-graphiti-memory:product/l9-graphite-memory"
ACTOR_REGISTRY_PREFIX = "l9.actor-registry/global@1#"
SURFACE_REGISTRY_PREFIX = "l9.surface-registry/global@1#"
IdentityAssertionResult = Literal["resolved", "unknown", "ambiguous", "invalid"]

#: Provenance a resolved assertion must carry (global contract
#: ``l9.contract/provenance-and-coordinate@1``). Memory consumes the assertion;
#: it never re-derives ActorIdentity, fetches ``.github``, or reads the
#: Cursor-Governance registry. These coordinates pin which producer and which
#: authority revision the consumed evidence must come from.
IDENTITY_RESOLVER_REF = "l9.cursor-governance/resolver/runtime-agent-identity@1"
IDENTITY_PROJECTION_REF = "l9.projection/cursor-governance-identity@1"
IDENTITY_BINDING_REF = "l9.cursor-governance/identity-binding@1"
AGENT_BINDINGS_REF = "l9.cursor-governance/agent-bindings@2"
#: Repository whose main revision the consumed identity projection is
#: generated from.
GLOBAL_IDENTITY_AUTHORITY_REPOSITORY = "Quantum-L9/.github"
#: Server-side operator configuration holding the identity projection receipt
#: (``l9.projection-receipt/v1``) every resolved assertion is bound to. The
#: operator pins it; a request never supplies it (ADR-083, 2026-12-01).
IDENTITY_AUTHORITY_RECEIPT_ENV = "L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON"
IDENTITY_PROJECTION_RECEIPT_SCHEMA = "l9.projection-receipt/v1"
ACTOR_REGISTRY_REF = "l9.actor-registry/global@1"
SURFACE_REGISTRY_REF = "l9.surface-registry/global@1"
#: ``governing_coordinates`` keys a resolved assertion must carry.
REQUIRED_GOVERNING_COORDINATES: tuple[str, ...] = (
    "global_identity_authority_revision",
    "identity_projection_ref",
    "identity_projection_digest",
    "actor_registry_digest",
    "surface_registry_digest",
    "identity_binding_ref",
    "agent_bindings_ref",
)
#: Governing coordinates that must carry a ``sha256:<64 lowercase hex>`` digest.
SEMANTIC_DIGEST_COORDINATES: tuple[str, ...] = (
    "identity_projection_digest",
    "actor_registry_digest",
    "surface_registry_digest",
)


#: ``auth_method`` of a hook principal (ADR-108): a client-credentials access
#: token whose client id the operator bound in ``L9_MEMORY_HOOK_PRINCIPALS_JSON``.
HOOK_AUTH_METHOD = "oauth_client_credentials"
#: ``principal_type`` of a hook principal. It is neither a person nor an agent.
HOOK_PRINCIPAL_TYPE = "hook"
#: Provenance prefix every record written by a hook principal carries.
HOOK_SURFACE_PROVENANCE_PREFIX = "hook-surface:"


class HookEnvelope(BaseModel):
    """What one hook principal may do per request (ADR-108).

    Built only by the server from operator data; a request cannot widen it.
    ``record_classes`` holds canonical ``MemoryClass`` values. Provenance is
    always required, so the field admits only ``True``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    surface: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    operations: tuple[str, ...] = Field(min_length=1)
    record_classes: tuple[str, ...] = ()
    max_records: int = Field(ge=0)
    max_bytes: int = Field(ge=0)
    provenance_required: Literal[True] = True

    @property
    def provenance(self) -> str:
        """The ``hook-surface:<surface>`` provenance this principal's records carry."""

        return f"{HOOK_SURFACE_PROVENANCE_PREFIX}{self.surface}"


class MemoryPrincipal(BaseModel):
    """Server-derived identity used for every authorization decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # ``audit_subject`` joins these two; every field that stores it accepts
    # ``AUDIT_SUBJECT_MAX_LENGTH`` (L1-03).
    principal_id: str = Field(min_length=1, max_length=PRINCIPAL_COMPONENT_MAX_LENGTH)
    tenant_id: str = Field(min_length=1, max_length=PRINCIPAL_COMPONENT_MAX_LENGTH)
    organization_id: str = Field(default="default", min_length=1, max_length=200)
    workspace_id: str = Field(default="default", min_length=1, max_length=200)
    user_id: str | None = Field(default=None, max_length=200)
    agent_id: str | None = Field(default=None, max_length=200)
    roles: tuple[str, ...] = ()
    read_namespaces: tuple[str, ...] = ()
    write_namespaces: tuple[str, ...] = ()
    promote_namespaces: tuple[str, ...] = ()
    maintain_namespaces: tuple[str, ...] = ()
    is_admin: bool = False
    is_global_admin: bool = False
    auth_method: str = "local"
    #: OAuth door only (ADR-103). The client id the validated access token
    #: names in its authorized-party claim. It identifies the client
    #: application, never an actor; ``principal_id`` is the token subject.
    oauth_client_id: str | None = Field(default=None, max_length=200)
    #: OAuth door only (ADR-103). Server-built references to the operator
    #: binding that admitted ``agent_id`` for this (subject, client) pair.
    #: Empty whenever no binding matched; a caller can never supply one.
    actor_evidence_refs: tuple[str, ...] = ()
    #: OAuth door only (ADR-103). Surface coordinate from the same binding,
    #: or ``None`` when the operator did not bind one (unknown stays null).
    surface_ref: str | None = Field(default=None, max_length=300)
    #: Hook door only (ADR-108). ``"hook"`` for a principal built from an
    #: operator-bound client-credentials token; ``None`` for every other door.
    principal_type: Literal["hook"] | None = None
    #: Hook door only (ADR-108). The operator-declared envelope the MCP layer
    #: enforces on every call. Present exactly when ``principal_type`` is hook.
    hook_envelope: HookEnvelope | None = None

    @model_validator(mode="after")
    def _hook_principal_is_bounded(self) -> MemoryPrincipal:
        is_hook = self.principal_type == HOOK_PRINCIPAL_TYPE
        if is_hook != (self.hook_envelope is not None):
            raise ValueError("a hook principal carries a hook envelope, and only it does")
        if is_hook != (self.auth_method == HOOK_AUTH_METHOD):
            raise ValueError(f"auth_method {HOOK_AUTH_METHOD} is the hook principal's alone")
        if is_hook and (
            self.agent_id is not None
            or self.user_id is not None
            or self.actor_evidence_refs
            or self.surface_ref is not None
            or self.is_admin
            or self.is_global_admin
            or self.promote_namespaces
            or self.maintain_namespaces
        ):
            raise ValueError(
                "a hook principal has no actor, no user, no surface coordinate, "
                "no promote or maintain grant and no administrator authority"
            )
        return self

    @property
    def can_cross_tenant(self) -> bool:
        """Whether this principal may act on records outside its own tenant.

        Tenant isolation (ADR-006, ADR-024) applies to every access. ``is_admin``
        grants elevated authority *within* the principal's tenant only; crossing
        the tenant boundary requires the distinct, explicitly modelled
        ``is_global_admin`` claim so tenant-admin and global-superadmin
        semantics are never collapsed into a single boolean.
        """

        return self.is_global_admin

    @property
    def audit_subject(self) -> str:
        """Stable subject string for receipts and logs."""

        return f"{self.tenant_id}:{self.principal_id}"


class IdentityResolvedDimensions(BaseModel):
    """Identity dimensions carried by ``l9.identity-assertion/v1``.

    The global schema names these members and does not mark each one required.
    Consequential Tier-2 checks live with the signed-agent door, not here.
    """

    model_config = ConfigDict(extra="allow")

    release_identity: str | None = None
    runtime_identity: str | None = None
    constellation_identity: str | None = None
    actor_identity: str | None = None
    surface_identity: str | None = None


class IdentityAssertion(BaseModel):
    """Typed ``l9.identity-assertion/v1`` evidence. Not an authorization grant.

    Required members are the global schema's required fields. Optional global
    members stay optional. Unknown keys are ignored so a smuggled role or
    namespace cannot become a claim this model exposes.
    """

    model_config = ConfigDict(extra="ignore")

    schema_name: str = Field(min_length=1)
    subject_ref: str = Field(min_length=1)
    product_ref: str = Field(min_length=1)
    resolved_dimensions: IdentityResolvedDimensions
    evidence_refs: list[str]
    resolver_ref: str = Field(min_length=1)
    governing_coordinates: dict[str, Any]
    result: IdentityAssertionResult
    assertion_digest: str = Field(min_length=1)
    bindings: list[str] | None = None
    governance_profile_ref: str | None = None
    unknowns: list[Any] | None = None
    provenance: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _lift_schema_coordinate(cls, data: Any) -> Any:
        """Accept the global wire key ``schema`` as ``schema_name``.

        Pydantic reserves ``schema`` on BaseModel, and this repository forbids
        field aliases, so the coordinate is renamed before validation. The
        wire object itself is unchanged.
        """

        if not isinstance(data, dict) or "schema" not in data:
            return data
        lifted = dict(data)
        lifted["schema_name"] = lifted.pop("schema")
        return lifted


_REVISION_PATTERN = r"\A[0-9a-f]{40}\Z"
_SEMANTIC_DIGEST_PATTERN = r"\Asha256:[0-9a-f]{64}\Z"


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
        expect(
            projection, "source_repository", "projection.", GLOBAL_IDENTITY_AUTHORITY_REPOSITORY
        )
        sources = mapping(projection, "sources", "projection.")
        actor = mapping(sources, "actor_registry", "projection.sources.")
        expect(actor, "artifact_ref", "projection.sources.actor_registry.", ACTOR_REGISTRY_REF)
        surface = mapping(sources, "surface_registry", "projection.sources.")
        expect(
            surface, "artifact_ref", "projection.sources.surface_registry.", SURFACE_REGISTRY_REF
        )
        output = mapping(receipt, "output", "")
        return cls(
            global_identity_authority_revision=member(
                projection, "source_revision", "projection."
            ),
            identity_projection_digest=member(output, "digest", "output."),
            actor_registry_digest=member(actor, "digest", "projection.sources.actor_registry."),
            surface_registry_digest=member(
                surface, "digest", "projection.sources.surface_registry."
            ),
        )


#: Tool arguments a caller must not use to name an actor or a surface.
#: The server derives those coordinates. A public OAuth client id is not one
#: of them.
CALLER_IDENTITY_ARGUMENT_KEYS = frozenset(
    {
        "actor",
        "actor_identity",
        "surface",
        "surface_identity",
        "client_id",
    }
)
#: The one spelling of the OAuth door. It is the ``auth_method`` of a principal
#: built from a validated access token and the ``http_auth_mode`` value that
#: selects the resource server (ADR-102). Every comparison reads this name.
OAUTH_AUTH_METHOD = "oauth"
_CONSEQUENTIAL_OAUTH_METHODS = frozenset({OAUTH_AUTH_METHOD, HOOK_AUTH_METHOD})


class HostedIdentityCoordinates(BaseModel):
    """Six hosted coordinates. Unknown is null. Constellation does not apply.

    An OAuth principal is not an actor and not a surface. ``actor_ref`` is set
    only from server-verified evidence that is not the client id.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    product_ref: str = Field(min_length=1)
    release_digest: str | None = None
    runtime_id: str | None = None
    actor_ref: str | None = None
    surface_ref: str | None = None
    constellation: Literal["not_applicable"] = "not_applicable"


def caller_identity_argument(arguments: Mapping[str, Any]) -> str | None:
    """Return a tool argument that tries to supply actor or surface identity."""

    for key in CALLER_IDENTITY_ARGUMENT_KEYS:
        value = arguments.get(key)
        if value not in (None, ""):
            return key
    return None


def oauth_actor_ref(
    *,
    verified_actor_ref: str | None,
    evidence_refs: tuple[str, ...],
    oauth_client_id: str | None,
) -> str | None:
    """Actor coordinate for an OAuth caller. Client id alone does not resolve."""

    if not verified_actor_ref or not evidence_refs:
        return None
    if oauth_client_id and oauth_client_id in (
        verified_actor_ref,
        verified_actor_ref.removeprefix(ACTOR_REGISTRY_PREFIX),
    ):
        return None
    if oauth_client_id and oauth_client_id in evidence_refs:
        return None
    return verified_actor_ref


def hosted_coordinates_from_oauth(
    *,
    product_ref: str,
    release_digest: str | None,
    runtime_id: str | None,
    verified_actor_ref: str | None,
    evidence_refs: tuple[str, ...],
    oauth_client_id: str | None,
    surface_evidence_ref: str | None,
) -> HostedIdentityCoordinates:
    """Build hosted coordinates. Surface stays unknown without its own evidence."""

    surface = surface_evidence_ref
    if not surface or surface == oauth_client_id:
        surface = None
    return HostedIdentityCoordinates(
        product_ref=product_ref,
        release_digest=release_digest,
        runtime_id=runtime_id,
        actor_ref=oauth_actor_ref(
            verified_actor_ref=verified_actor_ref,
            evidence_refs=evidence_refs,
            oauth_client_id=oauth_client_id,
        ),
        surface_ref=surface,
    )


def oauth_grant_claims_operator(auth_method: str, *, is_admin: bool, is_global_admin: bool) -> bool:
    """An ordinary OAuth grant must not arrive already marked as an operator."""

    return auth_method in _CONSEQUENTIAL_OAUTH_METHODS and (is_admin or is_global_admin)
