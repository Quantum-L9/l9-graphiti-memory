"""ADR-111: one organization namespace for agent and hook memory.

Covers the lane MEM-ORG-NS acceptance criteria:

* a write through the agent lane or the hook lane without ``repository`` is
  refused with a clear error; with it, the record lands in ``quantum-l9`` and
  carries ``provenance.repository``;
* a search or hydrate that names no namespace covers ``quantum-l9`` plus the
  legacy per-repository namespaces the caller may read;
* a request naming one authorized and one unauthorized namespace is served for
  the authorized one and reports the refused one (filter-and-report);
* the hook principal reads ``quantum-l9`` with the proposed grant values;
* the migration tool's dry run reports per-namespace counts and writes nothing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.hook_principal import HookPrincipalRegistry
from l9_graphite_memory.authz.oauth import subject_grants_from_config
from l9_graphite_memory.authz.org_namespace import (
    LEGACY_ALIAS_UNAVAILABLE,
    ORG_NAMESPACE,
    OrgNamespaceScope,
)
from l9_graphite_memory.authz.policy import NamespacePolicy
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    AuthorizationAction,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryState,
    WriteStatus,
)
from l9_graphite_memory.contracts.requests import (
    CloseRequest,
    HydrationRequest,
    require_repository,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.mcp_tools import MCPToolApplication, tool_definitions
from l9_graphite_memory.repository_corpus import RepositoryCorpusError
from l9_graphite_memory.services import MemoryService

REPOSITORY = "Quantum-L9/l9-graphiti-memory"
LEGACY = ("legacy-a", "legacy-b")
MIGRATION_TOOL = Path(__file__).resolve().parents[2] / "tools" / "migrate_org_namespace.py"

#: The values the lane proposes for the operator (ADR-111 "Grants"). The test
#: proves them against the code; the PR body carries the same JSON.
PROPOSED_HOOK_BINDING: dict[str, Any] = {
    "surface": "claude-code",
    "operations": ["write", "ingest_candidate", "close", "hydrate", "search"],
    "record_classes": ["meta", "semantic", "episodic"],
    "max_records": 1,
    "max_bytes": 65536,
    "provenance_required": True,
    "read_namespaces": [ORG_NAMESPACE],
    "write_namespaces": [ORG_NAMESPACE],
}
PROPOSED_SUBJECT_NAMESPACES: dict[str, Any] = {
    "read_namespaces": [ORG_NAMESPACE, "l9.constellation/*", "@l9-repositories"],
    "write_namespaces": [ORG_NAMESPACE],
    "promote_namespaces": [ORG_NAMESPACE],
}


def _service(legacy: tuple[str, ...] = LEGACY) -> MemoryService:
    service = MemoryService(
        InMemoryRecordStore(), NullProjection(), legacy_namespace_loader=lambda: legacy
    )
    service.initialize()
    return service


def _principal(
    read: tuple[str, ...] = (ORG_NAMESPACE, "legacy-a"),
    write: tuple[str, ...] = (ORG_NAMESPACE, "legacy-a"),
    maintain: tuple[str, ...] = (),
) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="agent-1",
        tenant_id="quantum-l9",
        agent_id="claude-code",
        read_namespaces=read,
        write_namespaces=write,
        promote_namespaces=(),
        maintain_namespaces=maintain,
    )


def _write(app: MCPToolApplication, principal: MemoryPrincipal, **overrides: Any) -> Any:
    arguments: dict[str, Any] = {
        "namespace": ORG_NAMESPACE,
        "content": "the organization namespace replaces per-repository namespaces",
        "memory_class": "decision",
        "repository": REPOSITORY,
    }
    arguments.update(overrides)
    return app.call(principal, "memory.write_agent", arguments)


# --- repository is required on the agent and hook lanes --------------------------


@pytest.mark.parametrize("tool", ["memory.write_agent", "memory.ingest", "memory.write_governed"])
def test_a_write_without_repository_is_refused_with_a_clear_error(tool: str) -> None:
    app = MCPToolApplication(_service())
    arguments: dict[str, Any] = {"namespace": ORG_NAMESPACE, "content": "no repository named"}
    if tool == "memory.write_governed":
        arguments["task_signature"] = "task-signature-1"
    with pytest.raises(ValueError, match=r"requires repository \(owner/name"):
        app.call(_principal(), tool, arguments)


def test_a_blank_repository_is_refused() -> None:
    with pytest.raises(ValueError, match="requires repository"):
        _write(MCPToolApplication(_service()), _principal(), repository="  ")


def test_a_malformed_repository_is_refused() -> None:
    with pytest.raises(ValueError, match="is not owner/name"):
        _write(MCPToolApplication(_service()), _principal(), repository="just-a-name")


def test_a_write_with_repository_lands_in_the_org_namespace_with_provenance() -> None:
    service = _service()
    principal = _principal()
    receipt = _write(MCPToolApplication(service), principal)
    assert receipt.status is WriteStatus.ADMITTED
    assert receipt.namespace == ORG_NAMESPACE
    record = service.get(principal, receipt.record_id)
    assert record is not None
    assert record.namespace == ORG_NAMESPACE
    assert record.provenance.repository == REPOSITORY


def test_a_github_url_is_stored_as_owner_name() -> None:
    service = _service()
    principal = _principal()
    receipt = _write(
        MCPToolApplication(service),
        principal,
        repository="https://github.com/Quantum-L9/l9-graphiti-memory.git",
    )
    record = service.get(principal, receipt.record_id)
    assert record is not None
    assert record.provenance.repository == REPOSITORY


def test_the_write_tool_schemas_require_repository() -> None:
    schemas = {tool["name"]: tool["inputSchema"] for tool in tool_definitions()}
    for name in ("memory.write_agent", "memory.ingest", "memory.write_governed", "memory.close"):
        assert "repository" in schemas[name]["required"], name
        assert "repository" in schemas[name]["properties"], name


def test_close_requires_repository_and_stamps_it() -> None:
    service = _service()
    principal = _principal()
    app = MCPToolApplication(service)
    with pytest.raises(ValueError, match="memory.close requires repository"):
        app.call(principal, "memory.close", {"namespace": ORG_NAMESPACE, "summary": "done"})
    receipt = app.call(
        principal,
        "memory.close",
        {"namespace": ORG_NAMESPACE, "summary": "done", "repository": REPOSITORY},
    )
    assert receipt.record_id is not None
    record = service.get(principal, receipt.record_id)
    assert record is not None
    assert record.provenance.repository == REPOSITORY


def test_the_operator_service_path_does_not_require_repository() -> None:
    service = _service()
    principal = _principal()
    receipt = service.close(principal, CloseRequest(namespace=ORG_NAMESPACE, summary="done"))
    assert receipt.record_id is not None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Quantum-L9/Cursor-Governance", "Quantum-L9/Cursor-Governance"),
        ("git@github.com:Quantum-L9/Cursor-Governance.git", "Quantum-L9/Cursor-Governance"),
        ("ssh://git@github.com/Quantum-L9/.github", "Quantum-L9/.github"),
    ],
)
def test_require_repository_normalizes(value: str, expected: str) -> None:
    assert require_repository(value) == expected


@pytest.mark.parametrize("value", ["", "owner", "a/b/c", "-owner/name", "owner/..", "owner/."])
def test_require_repository_refuses(value: str) -> None:
    with pytest.raises(ValueError):
        require_repository(value)


# --- default scope, legacy alias, filter-and-report -------------------------------


def _seed(service: MemoryService, namespace: str, content: str) -> None:
    admin = MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        is_admin=True,
    )
    receipt = MCPToolApplication(service).call(
        admin,
        "memory.ingest",
        {"namespace": namespace, "content": content, "repository": REPOSITORY},
    )
    assert receipt.status is WriteStatus.ADMITTED, receipt


def _seeded_service() -> MemoryService:
    service = _service()
    _seed(service, ORG_NAMESPACE, "rollout plan for the namespace collapse")
    _seed(service, "legacy-a", "rollout plan written before the migration")
    _seed(service, "legacy-b", "rollout plan in a namespace the caller cannot read")
    _seed(service, "other-team", "rollout plan of another team")
    return service


def test_a_search_naming_no_namespace_covers_org_and_readable_legacy() -> None:
    service = _seeded_service()
    receipt = service.search(_principal(), MemorySearchRequest(query="rollout plan"))
    assert receipt.namespaces_authorized[0] == ORG_NAMESPACE
    assert set(receipt.namespaces_authorized) == {ORG_NAMESPACE, "legacy-a"}
    assert {hit.record.namespace for hit in receipt.hits} == {ORG_NAMESPACE, "legacy-a"}
    # legacy-b exists but is not readable: it is not searched, and since the
    # caller never named it, it is not reported as refused either.
    assert receipt.namespaces_refused == ()


def test_a_search_naming_the_org_namespace_also_reads_legacy() -> None:
    service = _seeded_service()
    receipt = service.search(
        _principal(), MemorySearchRequest(query="rollout plan", namespaces=(ORG_NAMESPACE,))
    )
    assert set(receipt.namespaces_authorized) == {ORG_NAMESPACE, "legacy-a"}


def test_a_search_naming_a_legacy_namespace_reads_only_it() -> None:
    service = _seeded_service()
    receipt = service.search(
        _principal(), MemorySearchRequest(query="rollout plan", namespaces=("legacy-a",))
    )
    assert receipt.namespaces_authorized == ("legacy-a",)


def test_one_authorized_and_one_unauthorized_namespace_filter_and_report() -> None:
    service = _seeded_service()
    receipt = service.search(
        _principal(),
        MemorySearchRequest(query="rollout plan", namespaces=("legacy-a", "other-team")),
    )
    assert receipt.namespaces_authorized == ("legacy-a",)
    assert receipt.namespaces_refused == ("other-team",)
    assert {hit.record.namespace for hit in receipt.hits} == {"legacy-a"}


def test_hydrate_filters_and_reports() -> None:
    service = _seeded_service()
    result = service.hydrate(
        _principal(),
        HydrationRequest(task="rollout plan", namespaces=(ORG_NAMESPACE, "other-team")),
    )
    assert set(result.namespaces_authorized) == {ORG_NAMESPACE, "legacy-a"}
    assert result.namespaces_refused == ("other-team",)
    served = {record_id for section in result.sections for record_id in section.record_ids}
    assert served


def test_hydrate_naming_no_namespace_covers_the_org_namespace() -> None:
    service = _seeded_service()
    result = service.hydrate(_principal(), HydrationRequest(task="rollout plan"))
    assert ORG_NAMESPACE in result.namespaces_authorized


def test_mcp_search_and_hydrate_accept_no_namespace() -> None:
    service = _seeded_service()
    app = MCPToolApplication(service)
    receipt = app.call(_principal(), "memory.search", {"query": "rollout plan"})
    assert ORG_NAMESPACE in receipt.namespaces_authorized
    result = app.call(_principal(), "memory.hydrate", {"task": "rollout plan"})
    assert ORG_NAMESPACE in result.namespaces_authorized
    schemas = {tool["name"]: tool["inputSchema"] for tool in tool_definitions()}
    assert "namespaces" not in schemas["memory.search"]["required"]
    assert "namespaces" not in schemas["memory.hydrate"]["required"]


def test_a_read_with_no_authorized_namespace_is_still_refused() -> None:
    service = _seeded_service()
    with pytest.raises(AuthorizationError, match="not authorized to read 'other-team'"):
        service.search(
            _principal(), MemorySearchRequest(query="rollout plan", namespaces=("other-team",))
        )


def test_a_default_read_without_an_org_grant_reports_the_org_namespace() -> None:
    service = _seeded_service()
    receipt = service.search(
        _principal(read=("legacy-a",)), MemorySearchRequest(query="rollout plan")
    )
    assert receipt.namespaces_authorized == ("legacy-a",)
    assert receipt.namespaces_refused == (ORG_NAMESPACE,)


def test_an_unusable_legacy_projection_is_reported_not_hidden() -> None:
    def broken() -> tuple[str, ...]:
        raise RepositoryCorpusError("projection receipt digest mismatch")

    service = MemoryService(InMemoryRecordStore(), NullProjection(), legacy_namespace_loader=broken)
    service.initialize()
    receipt = service.search(
        _principal(read=(ORG_NAMESPACE,)), MemorySearchRequest(query="anything")
    )
    assert receipt.namespaces_authorized == (ORG_NAMESPACE,)
    assert any(item.startswith(LEGACY_ALIAS_UNAVAILABLE) for item in receipt.warnings)


def test_scope_never_returns_a_namespace_the_policy_refuses() -> None:
    scope = OrgNamespaceScope(NamespacePolicy(), legacy_loader=lambda: ("legacy-a", "legacy-b"))
    resolved = scope.resolve(_principal(), ())
    policy = NamespacePolicy()
    for namespace in resolved.authorized:
        assert policy.evaluate(_principal(), AuthorizationAction.READ, namespace).allowed
    assert "legacy-b" not in resolved.authorized


# --- hook principal with the proposed grant values --------------------------------


def _hook_principal() -> MemoryPrincipal:
    registry = HookPrincipalRegistry(
        MemorySettings(local_tenant_id="quantum-l9", local_organization_id="quantum-l9"),
        {"l9-memory-hooks-client": PROPOSED_HOOK_BINDING},
    )
    return registry.principal_for("l9-memory-hooks-client")


def test_the_hook_principal_hydrates_and_searches_the_org_namespace() -> None:
    service = _seeded_service()
    hook = _hook_principal()
    app = MCPToolApplication(service)
    receipt = app.call(hook, "memory.search", {"query": "rollout plan"})
    assert receipt.namespaces_authorized == (ORG_NAMESPACE,)
    result = app.call(
        hook, "memory.hydrate", {"task": "rollout plan", "namespaces": [ORG_NAMESPACE]}
    )
    assert result.namespaces_authorized == (ORG_NAMESPACE,)
    assert result.namespaces_refused == ()


def test_the_hook_principal_is_no_longer_refused_whole_for_the_workspace_namespace() -> None:
    # The 3.4.8 failure: a hook search naming the shared fan-in namespace was
    # refused as a whole (-32010). It is now served for the org namespace.
    service = _seeded_service()
    receipt = MCPToolApplication(service).call(
        _hook_principal(),
        "memory.search",
        {"query": "rollout plan", "namespaces": [ORG_NAMESPACE, "l9-workspace"]},
    )
    assert receipt.namespaces_authorized == (ORG_NAMESPACE,)
    assert receipt.namespaces_refused == ("l9-workspace",)


def test_the_hook_principal_writes_and_closes_in_the_org_namespace() -> None:
    service = _seeded_service()
    hook = _hook_principal()
    app = MCPToolApplication(service)
    written = app.call(
        hook,
        "memory.ingest",
        {
            "namespace": ORG_NAMESPACE,
            "content": "hook observation",
            "memory_class": "episodic",
            "repository": REPOSITORY,
        },
    )
    assert written.status is WriteStatus.ADMITTED
    closed = app.call(
        hook,
        "memory.close",
        {"namespace": ORG_NAMESPACE, "summary": "session closed", "repository": REPOSITORY},
    )
    assert closed.record_id is not None
    record = service.store.get_record_for_tenant(hook.tenant_id, closed.record_id)
    assert record is not None
    assert record.provenance.repository == REPOSITORY


def test_the_proposed_subject_namespaces_load() -> None:
    # Round-trip through JSON: the operator pastes exactly this text.
    grants = subject_grants_from_config(
        json.loads(json.dumps({"google-oauth2|109720409360060239454": PROPOSED_SUBJECT_NAMESPACES}))
    )
    grant = grants["google-oauth2|109720409360060239454"]
    assert ORG_NAMESPACE in grant.read_namespaces
    assert "l9.constellation/*" in grant.read_namespaces
    assert grant.write_namespaces == (ORG_NAMESPACE,)


# --- migration tool ---------------------------------------------------------------


def _migration_tool() -> Any:
    spec = importlib.util.spec_from_file_location("migrate_org_namespace", MIGRATION_TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve their annotations through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _operator() -> MemoryPrincipal:
    return _principal(
        read=(ORG_NAMESPACE, "legacy-a", "legacy-b", "unmapped"),
        write=(),
        maintain=(ORG_NAMESPACE,),
    )


def _migration_service() -> MemoryService:
    service = _service()
    _seed(service, "legacy-a", "first legacy record")
    _seed(service, "legacy-a", "second legacy record")
    _seed(service, "legacy-b", "third legacy record")
    _seed(service, "unmapped", "record of a namespace the corpus does not map")
    return service


REPOSITORIES = {"legacy-a": "Quantum-L9/legacy-a", "legacy-b": "Quantum-L9/legacy-b"}


def _org_records(service: MemoryService) -> list[Any]:
    return list(
        service.store.list_records(
            "quantum-l9", ORG_NAMESPACE, states=(MemoryState.ACTIVE,), limit=None
        )
    )


def test_the_migration_dry_run_counts_and_writes_nothing() -> None:
    tool = _migration_tool()
    service = _migration_service()
    report = tool.migrate(
        service,
        _operator(),
        ("legacy-a", "legacy-b", "unmapped"),
        resolve_repository=REPOSITORIES.get,
    )
    counts = {
        item.namespace: (item.records, item.counts()["migrated"], item.counts()["excluded"])
        for item in report.namespaces
    }
    assert counts == {"legacy-a": (2, 2, 0), "legacy-b": (1, 1, 0), "unmapped": (1, 0, 1)}
    assert not report.applied
    assert _org_records(service) == []
    unmapped = next(item for item in report.namespaces if item.namespace == "unmapped")
    assert unmapped.reason is not None and "no repository" in unmapped.reason


def test_the_migration_apply_copies_with_repository_and_is_idempotent() -> None:
    tool = _migration_tool()
    service = _migration_service()
    report = tool.migrate(
        service,
        _operator(),
        ("legacy-a", "legacy-b"),
        resolve_repository=REPOSITORIES.get,
        apply=True,
    )
    assert report.totals["migrated"] == 3
    assert report.complete and report.exit_code == 0
    copies = _org_records(service)
    assert len(copies) == 3
    assert {record.metadata["migrated_from"]["namespace"] for record in copies} == {
        "legacy-a",
        "legacy-b",
    }
    # A record that already named its repository keeps it.
    assert {record.provenance.repository for record in copies} == {REPOSITORY}
    again = tool.migrate(
        service,
        _operator(),
        ("legacy-a", "legacy-b"),
        resolve_repository=REPOSITORIES.get,
        apply=True,
    )
    assert again.totals["migrated"] == 0
    assert again.totals["already_migrated"] == 3
    assert again.exit_code == 0
    assert len(_org_records(service)) == 3


def test_the_migration_stamps_the_derived_repository_when_absent() -> None:
    tool = _migration_tool()
    service = _service()
    admin = MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        is_admin=True,
    )
    from l9_graphite_memory.contracts import MemoryWriteRequest, Provenance

    service.write(
        admin,
        MemoryWriteRequest(
            namespace="legacy-a",
            content="written by the operator CLI without a repository",
            provenance=Provenance(source="cli"),
        ),
    )
    tool.migrate(
        service, _operator(), ("legacy-a",), resolve_repository=REPOSITORIES.get, apply=True
    )
    (copy,) = _org_records(service)
    assert copy.provenance.repository == "Quantum-L9/legacy-a"


def test_the_migration_needs_maintain_on_the_org_namespace() -> None:
    tool = _migration_tool()
    service = _migration_service()
    report = tool.migrate(
        service,
        _principal(read=("legacy-a",), write=(), maintain=()),
        ("legacy-a",),
        resolve_repository=REPOSITORIES.get,
        apply=True,
    )
    (item,) = report.namespaces
    assert item.counts()["migrated"] == 0
    assert item.counts()["refused"] == item.records == 2
    assert item.reason is not None and "MAINTAIN" in item.reason
    assert report.exit_code == 2
    assert _org_records(service) == []


# --- repository selector and ranking factor ---------------------------------------


def _repo_seeded_service() -> MemoryService:
    service = _service()
    admin = MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        is_admin=True,
    )
    app = MCPToolApplication(service)
    for repository in ("Quantum-L9/repo-one", "Quantum-L9/repo-two"):
        app.call(
            admin,
            "memory.ingest",
            {
                "namespace": ORG_NAMESPACE,
                "content": "deploy checklist for the release train",
                "repository": repository,
            },
        )
    return service


def test_a_repository_selector_returns_only_that_repository() -> None:
    service = _repo_seeded_service()
    receipt = MCPToolApplication(service).call(
        _principal(),
        "memory.search",
        {"query": "deploy checklist", "repository": "Quantum-L9/repo-two"},
    )
    assert receipt.hits
    assert {hit.record.provenance.repository for hit in receipt.hits} == {"Quantum-L9/repo-two"}
    assert all("repository" in hit.matched_by for hit in receipt.hits)
    assert receipt.selector_canonicalization == "memory.search-selectors/v4"


def test_a_repository_selector_matches_records_that_share_no_query_token() -> None:
    service = _repo_seeded_service()
    receipt = service.search(
        _principal(),
        MemorySearchRequest(query="unrelated words", repository="Quantum-L9/repo-one"),
    )
    assert {hit.record.provenance.repository for hit in receipt.hits} == {"Quantum-L9/repo-one"}


def test_hydrate_accepts_a_repository_selector() -> None:
    service = _repo_seeded_service()
    result = MCPToolApplication(service).call(
        _principal(),
        "memory.hydrate",
        {"task": "deploy checklist", "repository": "Quantum-L9/repo-one"},
    )
    served = [record_id for section in result.sections for record_id in section.record_ids]
    assert len(served) == 1
    record = service.get(_principal(), served[0])
    assert record is not None
    assert record.provenance.repository == "Quantum-L9/repo-one"


@pytest.mark.parametrize("preferred", ["Quantum-L9/repo-one", "Quantum-L9/repo-two"])
def test_prefer_repository_ranks_that_repository_first_without_filtering(preferred: str) -> None:
    service = _repo_seeded_service()
    receipt = service.search(
        _principal(),
        MemorySearchRequest(query="deploy checklist", prefer_repository=preferred),
    )
    assert len(receipt.hits) == 2
    first, second = receipt.hits
    assert first.record.provenance.repository == preferred
    assert first.factors.repository == 1.0
    assert second.factors.repository == 0.0
    assert "preferred-repository" in first.matched_by
    assert first.score - second.score == pytest.approx(0.05, abs=1e-6)


def test_the_boost_is_bounded_and_versioned() -> None:
    from l9_graphite_memory.retrieval.ranking import RankingPolicy
    from l9_graphite_memory.version import RANKING_POLICY_VERSION

    assert RANKING_POLICY_VERSION == "memory-ranking/v3"
    assert RankingPolicy().repository_boost == 0.05
    with pytest.raises(ValueError, match="repository_boost"):
        RankingPolicy(repository_boost=0.5)


def test_a_malformed_repository_selector_is_refused() -> None:
    with pytest.raises(ValueError, match="owner/name"):
        MemorySearchRequest(query="x", repository="not-a-repository")


def test_a_selector_free_request_keeps_its_earlier_canonicalization() -> None:
    assert MemorySearchRequest(query="x").selector_canonicalization == "memory.search-selectors/v1"


# --- governed candidates and the remote CLI ---------------------------------------


def test_a_governed_candidate_stamps_its_source_repository_into_provenance() -> None:
    from tests.unit.test_hook_principal import _candidate, _semantic_only_principal

    service = _service()
    principal = _semantic_only_principal()
    result = MCPToolApplication(service).call(
        principal,
        "memory.ingest_governed_candidate",
        {"candidate": _candidate("session_continuation")},
    )
    assert result.status.value == "admitted", result.reason
    record = service.store.get_record_for_tenant(principal.tenant_id, result.record_id)
    assert record is not None
    assert record.provenance.repository == "Quantum-L9/l9-graphiti-memory"


def _cli_args(**values: Any) -> Any:
    import argparse

    return argparse.Namespace(**values)


def test_the_remote_cli_prefers_an_explicit_repository() -> None:
    from l9_graphite_memory import cli

    args = _cli_args(repository="https://github.com/Quantum-L9/Cursor-Governance.git")
    assert cli._remote_repository(args, "anything") == "Quantum-L9/Cursor-Governance"


def test_the_remote_cli_derives_the_repository_of_a_corpus_namespace() -> None:
    from l9_graphite_memory import cli
    from l9_graphite_memory.repository_corpus import load_repository_corpus

    member = load_repository_corpus().members[0]
    derived = cli._remote_repository(_cli_args(repository=None), member.namespace)
    assert derived == member.coordinate.canonical


def test_the_remote_cli_refuses_when_no_repository_resolves() -> None:
    from l9_graphite_memory import cli
    from l9_graphite_memory.errors import L9MemoryError

    with pytest.raises(L9MemoryError, match="pass --repository"):
        cli._remote_repository(_cli_args(repository=None), "not-a-corpus-namespace")
    with pytest.raises(L9MemoryError, match="is not owner/name"):
        cli._remote_repository(_cli_args(repository="nope"), "repo-a")


def test_the_remote_close_request_serialises_its_repository() -> None:
    request = CloseRequest(namespace=ORG_NAMESPACE, summary="s", repository=REPOSITORY)
    dumped = {k: v for k, v in request.model_dump(mode="json").items() if v is not None}
    assert dumped["repository"] == REPOSITORY


# --- l9.constellation/* stays separate (ADR-111 decision d) -----------------------

CONSTELLATION = "l9.constellation/l9-constellation-topology"


class _CorpusWithConstellation:
    """A corpus projection whose read set also names a constellation namespace."""

    @staticmethod
    def namespaces(*, current_only: bool) -> tuple[str, ...]:
        del current_only
        return ("legacy-a", CONSTELLATION, ORG_NAMESPACE)


def test_a_default_read_never_reaches_the_constellation_namespaces(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from l9_graphite_memory.authz import org_namespace

    monkeypatch.setattr(org_namespace, "load_repository_corpus", _CorpusWithConstellation)
    # The legacy alias set excludes the constellation family and the org itself.
    assert org_namespace.corpus_legacy_namespaces() == ("legacy-a",)

    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    _seed(service, ORG_NAMESPACE, "topology publication summary in the org namespace")
    _seed(service, "legacy-a", "topology publication summary in a legacy namespace")
    _seed(service, CONSTELLATION, "topology publication summary in the constellation")
    # The principal holds the constellation grant pattern, so only scope keeps it out.
    principal = _principal(read=(ORG_NAMESPACE, "legacy-a", "l9.constellation/*"))

    receipt = service.search(principal, MemorySearchRequest(query="topology publication"))
    assert CONSTELLATION not in receipt.namespaces_authorized
    assert set(receipt.namespaces_authorized) == {ORG_NAMESPACE, "legacy-a"}
    assert all(hit.record.namespace != CONSTELLATION for hit in receipt.hits)

    result = service.hydrate(principal, HydrationRequest(task="topology publication"))
    assert CONSTELLATION not in result.namespaces_authorized
    served = {record_id for section in result.sections for record_id in section.record_ids}
    assert served
    for record_id in served:
        record = service.get(principal, record_id)
        assert record is not None and record.namespace != CONSTELLATION

    # Named explicitly, the constellation namespace is read through its grant pattern.
    named = service.search(
        principal, MemorySearchRequest(query="topology publication", namespaces=(CONSTELLATION,))
    )
    assert named.namespaces_authorized == (CONSTELLATION,)
    assert {hit.record.namespace for hit in named.hits} == {CONSTELLATION}
