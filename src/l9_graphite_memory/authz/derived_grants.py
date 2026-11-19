"""Derived namespace grant tokens (ADR-107).

A principal grant may name the projected set of L9 repository namespaces with
one token instead of a hand-typed list. The token is expanded here, once, when
the grant is loaded. Every principal grant model (OAuth subject grants, the
signed agent grant, bearer-token principals and the local operator settings)
calls :func:`expand_namespace_grants` from a field validator, so a grant can
never hold an unexpanded token and no door expands it a second way.

The expansion reads only the receipt-verified package projection
(:func:`~l9_graphite_memory.repository_corpus.load_repository_corpus`). It
never reads request data or the network. A grant that names the token while
the projection is missing, stale, tampered or empty fails to load, and so the
server does not start. It never degrades to an empty grant.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Final, Literal

from l9_graphite_memory.errors import ConfigurationError
from l9_graphite_memory.repository_corpus import (
    RepositoryCorpus,
    RepositoryCorpusError,
    load_repository_corpus,
)

#: Every L9 repository the organization registry projects into this package.
L9_REPOSITORIES_TOKEN: Final = "@l9-repositories"
DERIVED_TOKENS: Final = frozenset({L9_REPOSITORIES_TOKEN})
TOKEN_PREFIX: Final = "@"

#: ``read`` reaches every projected member, so history stays readable;
#: ``write`` (write, promote, maintain) reaches only ``current`` members.
GrantScope = Literal["read", "write"]

#: Grant field name -> scope. A field missing here cannot hold a token.
FIELD_SCOPES: Final[dict[str, GrantScope]] = {
    "read_namespaces": "read",
    "write_namespaces": "write",
    "promote_namespaces": "write",
    "maintain_namespaces": "write",
    "local_read_namespaces": "read",
    "local_write_namespaces": "write",
    "local_promote_namespaces": "write",
    "local_maintain_namespaces": "write",
}

CorpusLoader = Callable[[], RepositoryCorpus]


def expand_namespace_grants(
    values: Iterable[str],
    *,
    scope: GrantScope,
    corpus_loader: CorpusLoader = load_repository_corpus,
) -> tuple[str, ...]:
    """Return *values* with each derived token replaced by its projected namespaces.

    Explicit entries, glob patterns included, are kept in their order, and the
    result is de-duplicated. The projection is loaded only when a token is
    present, so a grant without one never depends on it.

    Raises :class:`ConfigurationError` for an unknown ``@`` token or for a token
    that cannot be expanded from a verified, non-empty projection.
    """

    entries = tuple(values)
    tokens = [entry for entry in entries if entry.startswith(TOKEN_PREFIX)]
    if not tokens:
        return entries
    unknown = sorted({token for token in tokens if token not in DERIVED_TOKENS})
    if unknown:
        raise ConfigurationError(
            f"unknown derived namespace token(s) {unknown}; "
            f"the only derived token is {L9_REPOSITORIES_TOKEN}"
        )
    try:
        corpus = corpus_loader()
    except RepositoryCorpusError as exc:
        raise ConfigurationError(
            f"{L9_REPOSITORIES_TOKEN} cannot be expanded: the repository corpus "
            f"projection is unusable ({exc})"
        ) from exc
    projected = corpus.namespaces(current_only=scope == "write")
    if not projected:
        raise ConfigurationError(
            f"{L9_REPOSITORIES_TOKEN} expands to no {scope} namespace; a derived "
            "grant never loads as an empty set"
        )
    expanded: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        for namespace in projected if entry == L9_REPOSITORIES_TOKEN else (entry,):
            if namespace not in seen:
                seen.add(namespace)
                expanded.append(namespace)
    return tuple(expanded)


def expand_grant_field(field_name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    """Pydantic field-validator body shared by every principal grant model.

    The error is re-raised as :class:`ValueError` so pydantic reports it as a
    validation error naming the field, and each door's existing malformed-grant
    handling stops startup with that message.
    """

    scope = FIELD_SCOPES.get(field_name)
    if scope is None:
        raise ValueError(f"{field_name} cannot hold a derived namespace token")
    try:
        return expand_namespace_grants(values, scope=scope)
    except ConfigurationError as exc:
        raise ValueError(str(exc)) from exc


__all__ = [
    "DERIVED_TOKENS",
    "FIELD_SCOPES",
    "L9_REPOSITORIES_TOKEN",
    "GrantScope",
    "expand_grant_field",
    "expand_namespace_grants",
]
