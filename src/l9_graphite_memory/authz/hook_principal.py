"""Envelope-bound hook principals for the hosted service (ADR-108).

A hook principal is the identity of an automatic caller: a Cursor-Governance
lifecycle hook that writes a session close or a governed candidate without an
agent or a person at the keyboard. It authenticates with an access token the
configured issuer issued under the client-credentials grant. Such a token has
no end user, so ADR-103 refuses it, and still does, unless the token's client
id is bound here by the operator in ``L9_MEMORY_HOOK_PRINCIPALS_JSON``::

    {"<client id>": {"surface": "claude-code",
                     "operations": ["write", "ingest_candidate", "close"],
                     "record_classes": ["meta", "semantic", "episodic"],
                     "max_records": 1, "max_bytes": 65536,
                     "provenance_required": true,
                     "read_namespaces": [], "write_namespaces": ["@l9-repositories"]}}

A bound client becomes a principal whose ``principal_type`` is ``hook``. It is
never a person and never an agent: it carries no ``agent_id``, no
``user_id``, no actor evidence and no surface coordinate. Its records carry
``hook-surface:<surface>`` provenance. Every call it makes is checked against
the envelope here before ``MemoryService`` sees it, and ``MemoryService``
remains the namespace decision.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from l9_graphite_memory.authz.derived_grants import (
    FIELD_SCOPES,
    CorpusLoader,
    expand_namespace_grants,
)
from l9_graphite_memory.contracts import MemoryClass, MemoryPrincipal
from l9_graphite_memory.contracts.class_vocabulary import resolve_memory_class
from l9_graphite_memory.contracts.generated_data import memory_class_for
from l9_graphite_memory.contracts.identity import (
    HOOK_AUTH_METHOD,
    HOOK_PRINCIPAL_TYPE,
    HOOK_SURFACE_PROVENANCE_PREFIX,
    HookEnvelope,
)
from l9_graphite_memory.errors import AuthenticationError, AuthorizationError, ConfigurationError

if TYPE_CHECKING:
    from l9_graphite_memory.config import MemorySettings

HOOK_PRINCIPALS_ENV = "L9_MEMORY_HOOK_PRINCIPALS_JSON"

#: Hook-lane operation (Cursor-Governance ``memory-hook-envelopes.json``
#: vocabulary) to the one hosted MCP tool that serves it. The hook ``write``
#: is the existing ``memory.ingest`` (the MCP alias ``write`` already resolves
#: there). ``resolve`` is client-local and never reaches the service.
HOOK_OPERATION_TOOLS: Mapping[str, str] = {
    "write": "memory.ingest",
    "ingest_candidate": "memory.ingest_governed_candidate",
    "close": "memory.close",
    "health": "memory.health",
    "capabilities": "memory.capabilities",
    "hydrate": "memory.hydrate",
    "search": "memory.search",
    "conflicts": "memory.conflicts",
    "verify_phase_lock": "memory.verify_phase_lock",
}
#: Operations that persist a record. Each call persists exactly one.
HOOK_WRITE_OPERATIONS = frozenset({"write", "ingest_candidate", "close"})
#: Named so a binding that lists one is refused by name at startup.
HOOK_FORBIDDEN_OPERATIONS = frozenset(
    {
        "distill",
        "phase_lock",
        "promote",
        "delete",
        "admin",
        "archive",
        "retention",
        "bootstrap",
        "write_agent",
        "write_governed",
        "invalidate_source",
        "record_reuse",
        "synthesize_procedures",
    }
)
#: The class each write operation persists when the caller does not name one.
#: ``close`` writes the session-close record as ``meta``. A governed candidate
#: is not fixed: it is stored as the class its type maps to (M-H1), so the
#: envelope is checked against that resolved class (``_candidate_class``).
_FIXED_OPERATION_CLASSES: Mapping[str, MemoryClass] = {
    "close": MemoryClass.META,
}
#: Ceiling on one request's bytes, whatever a binding says.
MAX_HOOK_REQUEST_BYTES = 1_048_576
MAX_CLIENT_ID_LENGTH = 200
#: Namespace patterns a hook may never hold: they reach every namespace or a
#: forbidden shared one.
_FORBIDDEN_NAMESPACES = frozenset({"", "*", "main", "default", "test"})
_TOOL_OPERATIONS = {tool: operation for operation, tool in HOOK_OPERATION_TOOLS.items()}


def fingerprint(value: str) -> str:
    """A short digest that names a client in a log or error without printing it."""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


class HookPrincipalBinding(BaseModel):
    """One operator-declared hook principal, keyed by client id."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    surface: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    operations: tuple[str, ...] = Field(min_length=1)
    record_classes: tuple[str, ...] = ()
    max_records: int = Field(ge=0)
    max_bytes: int = Field(ge=0, le=MAX_HOOK_REQUEST_BYTES)
    provenance_required: bool
    read_namespaces: tuple[str, ...] = ()
    write_namespaces: tuple[str, ...] = ()


def _refuse(name: str, reason: str) -> ConfigurationError:
    return ConfigurationError(f"{HOOK_PRINCIPALS_ENV} binding for {name} {reason}")


def _namespaces(
    patterns: tuple[str, ...],
    *,
    name: str,
    field: str,
    corpus_loader: CorpusLoader | None,
) -> tuple[str, ...]:
    """Expand derived tokens with ADR-107's one function, then refuse over-broad entries.

    ``@l9-repositories`` is expanded only by
    :func:`~l9_graphite_memory.authz.derived_grants.expand_namespace_grants`,
    with the field's scope (read reaches every projected repository, write only
    ``current`` ones); this module never expands a token itself.
    """

    try:
        if corpus_loader is None:
            resolved = expand_namespace_grants(patterns, scope=FIELD_SCOPES[field])
        else:
            resolved = expand_namespace_grants(
                patterns, scope=FIELD_SCOPES[field], corpus_loader=corpus_loader
            )
    except ConfigurationError as exc:
        raise _refuse(name, f"cannot expand {field}: {exc}") from exc
    for namespace in resolved:
        if namespace in _FORBIDDEN_NAMESPACES or namespace.strip("*?") == "":
            raise _refuse(name, f"grants {field} {namespace!r}, which a hook may not hold")
    return resolved


def _envelope(binding: HookPrincipalBinding, *, name: str) -> HookEnvelope:
    if not binding.provenance_required:
        raise _refuse(name, "sets provenance_required false; hook provenance is mandatory")
    operations: list[str] = []
    for operation in binding.operations:
        if operation in HOOK_FORBIDDEN_OPERATIONS:
            raise _refuse(name, f"lists {operation!r}, which a hook principal may never perform")
        if operation not in HOOK_OPERATION_TOOLS:
            raise _refuse(name, f"lists unknown operation {operation!r}")
        if operation not in operations:
            operations.append(operation)
    classes: list[str] = []
    for spelling in binding.record_classes:
        try:
            resolved = resolve_memory_class(spelling)
        except ValueError as exc:
            raise _refuse(name, f"lists unknown record class {spelling!r}") from exc
        if resolved is MemoryClass.IDENTITY:
            raise _refuse(name, "lists record class 'identity', which a hook may never write")
        if resolved.value not in classes:
            classes.append(resolved.value)
    if HOOK_WRITE_OPERATIONS.intersection(operations) and (
        not classes or binding.max_records < 1 or binding.max_bytes < 1
    ):
        raise _refuse(
            name,
            "binds a write operation without record classes, a record count and a byte bound",
        )
    return HookEnvelope(
        surface=binding.surface,
        operations=tuple(operations),
        record_classes=tuple(classes),
        max_records=binding.max_records,
        max_bytes=binding.max_bytes,
        provenance_required=True,
    )


class HookPrincipalRegistry:
    """Operator-bound hook principals, validated once at startup."""

    def __init__(
        self,
        settings: MemorySettings,
        raw: Mapping[str, Any],
        *,
        corpus_loader: CorpusLoader | None = None,
    ) -> None:
        self._settings = settings
        self._principals: dict[str, MemoryPrincipal] = {}
        for client_id, value in raw.items():
            if (
                not isinstance(client_id, str)
                or not client_id
                or len(client_id) > MAX_CLIENT_ID_LENGTH
                or not client_id.isascii()
                or any(character.isspace() for character in client_id)
            ):
                raise ConfigurationError(f"{HOOK_PRINCIPALS_ENV} keys must be client ids")
            name = f"client fingerprint={fingerprint(client_id)}"
            if not isinstance(value, dict):
                raise _refuse(name, "must be a JSON object")
            try:
                binding = HookPrincipalBinding.model_validate(value)
            except ValidationError as exc:
                details = "; ".join(
                    f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
                    for error in exc.errors()
                )
                raise _refuse(name, f"is malformed: {details}") from exc
            envelope = _envelope(binding, name=name)
            self._principals[client_id] = MemoryPrincipal(
                principal_id=(
                    f"{HOOK_SURFACE_PROVENANCE_PREFIX}{binding.surface}"
                    f":client:{fingerprint(client_id)}"
                ),
                tenant_id=settings.local_tenant_id,
                organization_id=settings.local_organization_id,
                workspace_id=settings.local_workspace_id,
                read_namespaces=_namespaces(
                    binding.read_namespaces,
                    name=name,
                    field="read_namespaces",
                    corpus_loader=corpus_loader,
                ),
                write_namespaces=_namespaces(
                    binding.write_namespaces,
                    name=name,
                    field="write_namespaces",
                    corpus_loader=corpus_loader,
                ),
                auth_method=HOOK_AUTH_METHOD,
                oauth_client_id=client_id,
                principal_type=HOOK_PRINCIPAL_TYPE,
                hook_envelope=envelope,
            )

    @classmethod
    def from_environment(
        cls, settings: MemorySettings, *, corpus_loader: CorpusLoader | None = None
    ) -> HookPrincipalRegistry:
        """Read ``L9_MEMORY_HOOK_PRINCIPALS_JSON``; absent binds no client."""

        raw = os.environ.get(HOOK_PRINCIPALS_ENV, "").strip()
        if not raw:
            return cls(settings, {}, corpus_loader=corpus_loader)
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigurationError(f"{HOOK_PRINCIPALS_ENV} is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ConfigurationError(f"{HOOK_PRINCIPALS_ENV} must be a JSON object")
        return cls(settings, decoded, corpus_loader=corpus_loader)

    def __len__(self) -> int:
        return len(self._principals)

    @property
    def client_ids(self) -> frozenset[str]:
        """Client ids whose user-less tokens the resource server may admit."""

        return frozenset(self._principals)

    def principal_for(self, client_id: str | None) -> MemoryPrincipal:
        """The hook principal bound to a verified client id, or refuse.

        Called only for an access token the resource server already validated
        and found to have no end user. An unbound client is refused exactly as
        ADR-103 refuses every user-less token.
        """

        principal = self._principals.get(client_id) if client_id else None
        if principal is None:
            raise AuthenticationError(
                "access token was issued without an end user (client credentials) "
                "and its client is not a bound hook principal"
            )
        return principal


def _request_bytes(arguments: Mapping[str, Any]) -> int:
    return len(
        json.dumps(
            arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
        ).encode("utf-8")
    )


def hook_operation(tool: str) -> str | None:
    """The hook-lane operation a canonical tool serves, or ``None``."""

    return _TOOL_OPERATIONS.get(tool)


def hook_tool_names(envelope: HookEnvelope) -> frozenset[str]:
    """Canonical tools a principal with this envelope may call."""

    return frozenset(HOOK_OPERATION_TOOLS[operation] for operation in envelope.operations)


def _candidate_class(arguments: Mapping[str, Any]) -> MemoryClass:
    """The class a governed candidate will be stored as (MEM-STATE-01 M-H1, D21).

    Reads the candidate the way the tool does (``candidate`` or the arguments
    themselves) and resolves ``knowledge.primary_class`` through the same map
    ingest uses. Anything unresolvable is refused, never defaulted.
    """

    payload = arguments.get("candidate") if "candidate" in arguments else arguments
    knowledge = payload.get("knowledge") if isinstance(payload, Mapping) else None
    primary_class = knowledge.get("primary_class") if isinstance(knowledge, Mapping) else None
    try:
        return memory_class_for(primary_class)
    except ValueError as exc:
        raise AuthorizationError(str(exc)) from exc


def enforce_hook_envelope(
    principal: MemoryPrincipal, tool: str, arguments: Mapping[str, Any]
) -> None:
    """Refuse a call outside the principal's envelope.

    ``tool`` is the canonical tool name. Operation, record class, record count
    and byte size are checked. Caller tags, including hook provenance, are
    judged by ``mcp_tools._write_tags``, never here.
    """

    envelope = principal.hook_envelope
    if principal.principal_type != HOOK_PRINCIPAL_TYPE or envelope is None:
        raise AuthorizationError("not a hook principal")
    operation = hook_operation(tool)
    if operation is None or operation not in envelope.operations:
        raise AuthorizationError(
            f"hook principal (surface={envelope.surface}) is not bound to call {tool}"
        )
    if operation not in HOOK_WRITE_OPERATIONS:
        return
    if envelope.max_records < 1:
        raise AuthorizationError(
            f"hook envelope (surface={envelope.surface}) allows no records per request"
        )
    fixed = _FIXED_OPERATION_CLASSES.get(operation)
    if operation == "ingest_candidate":
        memory_class = _candidate_class(arguments)
    elif fixed is None:
        try:
            memory_class = resolve_memory_class(str(arguments.get("memory_class", "observation")))
        except ValueError as exc:
            raise AuthorizationError(str(exc)) from exc
    else:
        memory_class = fixed
    if memory_class.value not in envelope.record_classes:
        raise AuthorizationError(
            f"hook envelope (surface={envelope.surface}) does not allow record class "
            f"{memory_class.value!r} for {operation}"
        )
    size = _request_bytes(arguments)
    if size > envelope.max_bytes:
        raise AuthorizationError(
            f"hook envelope (surface={envelope.surface}) allows {envelope.max_bytes} bytes "
            f"per request; this request is {size}"
        )
    # Caller tags are not judged here. The one place that judges them is
    # mcp_tools._write_tags (ADR-044 amendment 2026-12-01, decision D25), on
    # every door: a hook-surface: tag equal to this envelope's stamp is that
    # stamp, any other surface claim is stored as claimed-*, and actor: or
    # claimed-* tags are refused. ingest_candidate and close take no caller
    # tags (their tags are server-built).


__all__ = [
    "HOOK_FORBIDDEN_OPERATIONS",
    "HOOK_OPERATION_TOOLS",
    "HOOK_PRINCIPALS_ENV",
    "HOOK_WRITE_OPERATIONS",
    "MAX_HOOK_REQUEST_BYTES",
    "HookPrincipalBinding",
    "HookPrincipalRegistry",
    "enforce_hook_envelope",
    "hook_operation",
    "hook_tool_names",
]
