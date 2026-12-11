"""The organization namespace and the read scope around it (ADR-111).

Agent and hook memory is written to one organization namespace,
:data:`ORG_NAMESPACE`, equal to the tenant id. Repository identity is a
record property, ``provenance.repository`` (``owner/name``), not a namespace.

A read that names no namespace covers the organization namespace, the
caller's concrete read grants (the pre-ADR-111 default) and the legacy
per-repository namespaces the caller may read. A read that names the
organization namespace also covers those legacy namespaces, so records
written before the migration stay reachable through the one namespace.

A read never fails whole for one namespace the caller may not read: the
authorized subset is searched and every requested namespace that was refused
is reported (filter-and-report). Only a read with no authorized namespace at
all is refused.

This module decides scope only. It never widens a grant: every namespace it
returns passed :class:`~l9_graphite_memory.authz.policy.NamespacePolicy` READ
for the principal (L9-AUTH-001).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from l9_graphite_memory.authz.policy import NamespacePolicy
from l9_graphite_memory.contracts import AuthorizationAction, MemoryPrincipal
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.repository_corpus import RepositoryCorpusError, load_repository_corpus

#: The one organization namespace (equal to the tenant id) for agent and hook
#: memory (ADR-111 decision a).
ORG_NAMESPACE: Final = "quantum-l9"

#: Topology publications stay in their own namespaces (ADR-111 decision d).
CONSTELLATION_PREFIX: Final = "l9.constellation/"

LEGACY_ALIAS_UNAVAILABLE: Final = "legacy_alias_unavailable"

LegacyNamespaceLoader = Callable[[], tuple[str, ...]]


def corpus_legacy_namespaces() -> tuple[str, ...]:
    """Every per-repository namespace the verified corpus projection names.

    The read set: current namespaces plus each member's earlier ones. Raises
    :class:`RepositoryCorpusError` when the projection is unusable.
    """

    corpus = load_repository_corpus()
    return tuple(
        namespace
        for namespace in corpus.namespaces(current_only=False)
        if namespace != ORG_NAMESPACE and not namespace.startswith(CONSTELLATION_PREFIX)
    )


def _concrete(patterns: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        pattern for pattern in patterns if not any(character in pattern for character in "*?[]")
    )


@dataclass(frozen=True)
class ReadScope:
    """The namespaces one read searches, and what it refused."""

    authorized: tuple[str, ...]
    refused: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass
class OrgNamespaceScope:
    """Resolve a read's namespaces under ADR-111.

    ``legacy_loader`` supplies the legacy per-repository namespaces; it is read
    once and cached. When it fails the legacy alias is unavailable: the read
    still serves what it can and says so in a warning, never silently
    (L9-UNKNOWN-001).
    """

    policy: NamespacePolicy
    org_namespace: str = ORG_NAMESPACE
    legacy_loader: LegacyNamespaceLoader = corpus_legacy_namespaces
    _legacy: tuple[str, ...] | None = field(default=None, init=False, repr=False)
    _legacy_error: str | None = field(default=None, init=False, repr=False)

    def legacy_namespaces(self) -> tuple[tuple[str, ...], str | None]:
        """The legacy namespaces and, when they could not be read, why."""

        if self._legacy is None and self._legacy_error is None:
            try:
                self._legacy = tuple(dict.fromkeys(self.legacy_loader()))
            except (RepositoryCorpusError, OSError, ValueError) as exc:
                self._legacy_error = f"{type(exc).__name__}: {exc}"
        return (self._legacy or (), self._legacy_error)

    def _readable(self, principal: MemoryPrincipal, namespace: str) -> bool:
        return self.policy.evaluate(principal, AuthorizationAction.READ, namespace).allowed

    def resolve(self, principal: MemoryPrincipal, requested: tuple[str, ...]) -> ReadScope:
        """Filter-and-report the namespaces of one read (ADR-111 decisions c, e, f).

        Raises :class:`AuthorizationError` only when no namespace is
        authorized; the message names every refused namespace.
        """

        explicit = tuple(dict.fromkeys(requested))
        candidates: list[str] = []
        if explicit:
            candidates.extend(explicit)
        else:
            candidates.append(self.org_namespace)
            candidates.extend(_concrete(principal.read_namespaces))
        warnings: list[str] = []
        if self.org_namespace in candidates:
            legacy, error = self.legacy_namespaces()
            if error is not None:
                warnings.append(
                    f"{LEGACY_ALIAS_UNAVAILABLE}: the legacy per-repository namespaces "
                    f"could not be resolved ({error}); only the named namespaces were read"
                )
            candidates.extend(legacy)
        authorized: list[str] = []
        refused: list[str] = []
        for namespace in dict.fromkeys(candidates):
            if self._readable(principal, namespace):
                authorized.append(namespace)
            elif namespace in explicit or namespace == self.org_namespace:
                # A namespace the caller named, or the organization namespace a
                # default read covers, is reported. A legacy or grant-derived
                # namespace the caller never asked for is simply not read.
                refused.append(namespace)
        if not authorized:
            names = ", ".join(repr(namespace) for namespace in refused) or "any namespace"
            raise AuthorizationError(
                f"principal {principal.principal_id!r} is not authorized to read {names}"
            )
        return ReadScope(
            authorized=tuple(authorized),
            refused=tuple(refused),
            warnings=tuple(warnings),
        )


__all__ = [
    "CONSTELLATION_PREFIX",
    "LEGACY_ALIAS_UNAVAILABLE",
    "ORG_NAMESPACE",
    "LegacyNamespaceLoader",
    "OrgNamespaceScope",
    "ReadScope",
    "corpus_legacy_namespaces",
]
