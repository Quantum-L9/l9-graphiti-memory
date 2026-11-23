"""F14: a namespace is a literal; only a grant is a pattern."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from l9_graphite_memory.authz import NamespacePolicy
from l9_graphite_memory.contracts import (
    AuthorizationAction,
    CloseRequest,
    HydrationRequest,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    PhaseLockRequest,
    Provenance,
)

#: Real namespace forms: registry slugs, derived repository namespaces, the
#: workspace namespace and the path-like namespaces callers already use.
ACCEPTED = (
    "cursor-governance",
    "ib-odoo-19",
    "l9-graphiti-memory",
    "l9-workspace",
    "quantum-l9-github",
    "repo-a",
    "shared-ns",
    "project-group/l9",
    "l9.constellation/other-repo",
    "team-a/secret",
    "team-a:other",
)
REJECTED = ("team-*", "team-?", "team-[x]", "team-a]", "*", "?", "[ab]", " ", "")


def _builders(namespace: str) -> dict[str, object]:
    return {
        "write": lambda: MemoryWriteRequest(
            namespace=namespace, content="c", provenance=Provenance(source="test")
        ),
        "search": lambda: MemorySearchRequest(query="q", namespaces=(namespace,)),
        "hydrate": lambda: HydrationRequest(task="t", namespaces=(namespace,)),
        "phase_lock": lambda: PhaseLockRequest(namespace=namespace, task_signature="task-sig-1"),
        "close": lambda: CloseRequest(namespace=namespace, summary="s"),
    }


KINDS = sorted(_builders("x"))


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("namespace", ACCEPTED)
def test_real_namespace_forms_are_accepted(kind: str, namespace: str) -> None:
    _builders(namespace)[kind]()  # type: ignore[operator]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("namespace", REJECTED)
def test_glob_metacharacters_and_blanks_are_rejected(kind: str, namespace: str) -> None:
    with pytest.raises(ValidationError):
        _builders(namespace)[kind]()  # type: ignore[operator]


def _team_star() -> MemoryPrincipal:
    return MemoryPrincipal(principal_id="p", tenant_id="t", write_namespaces=("team-*",))


@pytest.mark.parametrize(
    ("namespace", "allowed"),
    [
        ("team-a", True),
        # Documented reach (ADR-006 amendment 2026-11-22): ``*`` crosses
        # every separator.
        ("team-a/secret", True),
        ("team-a:other", True),
        ("team-", True),
        ("team", False),
        ("other-team-a", False),
    ],
)
def test_team_star_grant_reach_is_pinned(namespace: str, allowed: bool) -> None:
    receipt = NamespacePolicy().evaluate(_team_star(), AuthorizationAction.WRITE, namespace)
    assert receipt.allowed is allowed


def test_team_star_cannot_be_reached_through_a_pattern_namespace(memory_service) -> None:
    # The policy alone would allow ``team-[x]`` under ``team-*``; the request
    # contract stops it before the policy ever sees it.
    assert NamespacePolicy().evaluate(_team_star(), AuthorizationAction.WRITE, "team-[x]").allowed
    with pytest.raises(ValidationError, match="glob metacharacter"):
        memory_service.write(
            _team_star(),
            MemoryWriteRequest(
                namespace="team-[x]", content="c", provenance=Provenance(source="test")
            ),
        )
