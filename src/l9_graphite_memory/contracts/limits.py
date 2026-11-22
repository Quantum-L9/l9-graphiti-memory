# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/contracts/limits.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""Shared contract bounds and the namespace grammar.

Recorded in the ADR-006 amendment of 2026-11-22.

One constant per bound, so a producer and its consumers cannot drift apart:

* every contract that carries a namespace bounds it with
  :data:`NAMESPACE_MAX_LENGTH`;
* :class:`~l9_graphite_memory.contracts.identity.MemoryPrincipal` bounds its
  tenant and principal ids with :data:`PRINCIPAL_COMPONENT_MAX_LENGTH`, and
  every field that stores ``MemoryPrincipal.audit_subject`` accepts
  :data:`AUDIT_SUBJECT_MAX_LENGTH`, the longest subject those bounds produce.

Grants are ``fnmatchcase`` patterns (``authz/policy.py``); a namespace is a
literal. :func:`require_namespace` keeps the two apart by refusing fnmatch
metacharacters in a namespace a request names.
"""

from __future__ import annotations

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
