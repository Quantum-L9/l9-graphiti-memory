# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_authz_witnesses_269.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""Authorization witnesses for issue #269 at the Memory service's realization (MEM-I6).

Every principal here is produced by the real door: an access token signed by an
in-process issuer, validated by ``OAuthResourceServer`` (grants and actor
bindings as the operator configures them, derived tokens expanded from the
packaged registry projection), then driven through ``MCPToolApplication.call``
into ``MemoryService`` admission over the in-process store. Nothing touches
Graphiti or PostgreSQL, and no request switches principal.

(a) legitimate operations succeed under ``@l9-repositories``;
(b) the #269 refusal, reproduced with the hand-typed 9-namespace grant;
(c) cross-namespace denial, dry runs included;
(d) cross-principal denial.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("jwt", reason="OAuth validation requires the [server] extra")
pytest.importorskip("cryptography", reason="OAuth validation requires the [server] extra")

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.derived_grants import L9_REPOSITORIES_TOKEN
from l9_graphite_memory.authz.hook_principal import HookPrincipalRegistry
from l9_graphite_memory.authz.oauth import OAuthResourceServer
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal, MemoryState, OperationStatus, WriteStatus
from l9_graphite_memory.contracts.generated_data import MemoryReuseStatus
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.repository_corpus import load_repository_corpus
from l9_graphite_memory.services import MemoryService
from tests.oauth_fakes import CLIENT_ID, ISSUER, SUBJECT, FakeIssuer

CEG = "cognitive-engine-graphs"
#: The hand-typed grant the hosted claude-code subject held on 3.4.5 (#269).
HAND_TYPED_NINE = (
    "cursor-governance",
    "l9-graphiti-memory",
    "l9-deploy",
    "l9-ci-core",
    "l9-constellation-topology",
    "constellation-gate",
    "quantum-l9-github",
    "l9-meta-injector",
    "l9-semantic-compiler-engine",
)
NOT_GRANTED_REASON = "namespace did not match any write grant"

OTHER_SUBJECT = "user|other-0002"
X = "repo-x"
Y = "repo-y"
BINDING = {
    "actor_ref": "l9.actor-registry/global@1#claude-code",
    "surface_ref": "l9.surface-registry/global@1#claude-code-web",
}
TENANT = "l9"
REPOSITORY = "Quantum-L9/l9-graphiti-memory"


def _settings() -> MemorySettings:
    return MemorySettings(
        http_auth_mode="oauth",
        http_oauth_issuer=ISSUER,
        local_tenant_id=TENANT,
        local_organization_id="quantum-l9",
        local_workspace_id="l9-workspace",
    )


def _grant(*namespaces: str) -> dict[str, list[str]]:
    return {"read_namespaces": list(namespaces), "write_namespaces": list(namespaces)}


@pytest.fixture
def issuer() -> FakeIssuer:
    return FakeIssuer()


@pytest.fixture
def service() -> MemoryService:
    memory = MemoryService(InMemoryRecordStore(), NullProjection())
    memory.initialize()
    return memory


def _principal(
    issuer: FakeIssuer, grants: dict[str, dict[str, list[str]]], subject: str = SUBJECT
) -> MemoryPrincipal:
    server = OAuthResourceServer(
        _settings(),
        grants=grants,
        actors={name: {CLIENT_ID: BINDING} for name in grants},
        fetch=issuer.fetch,
    )
    principal = server.authenticate(f"Bearer {issuer.access_token(sub=subject)}")
    assert principal.principal_id == subject
    return principal


def _call(service: MemoryService, principal: MemoryPrincipal, tool: str, **arguments: Any) -> Any:
    return MCPToolApplication(service).call(principal, tool, arguments)


def _write(service: MemoryService, principal: MemoryPrincipal, namespace: str, **extra: Any) -> Any:
    return _call(
        service,
        principal,
        "memory.write_agent",
        namespace=namespace,
        repository=REPOSITORY,
        content=extra.pop("content", f"the {namespace} release decision was recorded"),
        **extra,
    )


def _refused_for_namespace(receipt: Any) -> None:
    assert receipt.status is WriteStatus.REJECTED
    assert receipt.record_id is None
    assert receipt.authorization is not None and receipt.authorization.allowed is False
    assert any(reason.startswith(NOT_GRANTED_REASON) for reason in receipt.authorization.reasons)


# -- (a) legitimate operations succeed ----------------------------------------


def test_a_cognitive_engine_graphs_is_a_current_member_of_the_packaged_registry() -> None:
    corpus = load_repository_corpus()
    assert CEG in corpus.namespaces(current_only=True)


def test_a_derived_grant_writes_searches_and_hydrates_cognitive_engine_graphs(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(L9_REPOSITORIES_TOKEN)})
    # The token is expanded at load, never held unexpanded.
    assert CEG in principal.write_namespaces and CEG in principal.read_namespaces
    assert L9_REPOSITORIES_TOKEN not in principal.write_namespaces

    dry = _write(service, principal, CEG, dry_run=True)
    assert dry.status is WriteStatus.ADMITTED
    # A dry run commits nothing: the planned record is not in the store.
    assert dry.record_id is None or service.store.get_record(dry.record_id) is None

    receipt = _write(service, principal, CEG)
    assert receipt.status is WriteStatus.ADMITTED
    record = service.store.get_record(receipt.record_id)
    assert record is not None and record.namespace == CEG
    assert record.provenance.source_agent_id == "claude-code"

    found = _call(service, principal, "memory.search", query="release decision", namespaces=[CEG])
    assert found.status is OperationStatus.COMPLETE
    assert receipt.record_id in {hit.record.record_id for hit in found.hits}

    hydrated = _call(service, principal, "memory.hydrate", task="release", namespaces=[CEG])
    assert hydrated.status is OperationStatus.COMPLETE


# -- (b) the #269 refusal, reproduced -------------------------------------------


def test_b_the_hand_typed_nine_namespace_grant_refuses_cognitive_engine_graphs(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(*HAND_TYPED_NINE)})
    assert CEG not in principal.write_namespaces

    _refused_for_namespace(_write(service, principal, CEG))
    _refused_for_namespace(_write(service, principal, CEG, dry_run=True))

    admitted = _write(service, principal, "cursor-governance")
    assert admitted.status is WriteStatus.ADMITTED


# -- (c) cross-namespace denial ------------------------------------------------


def test_c_a_write_to_an_ungranted_namespace_is_refused(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    _refused_for_namespace(_write(service, principal, Y))
    assert _write(service, principal, X).status is WriteStatus.ADMITTED


def test_c_a_dry_run_never_reports_admitted_for_an_ungranted_namespace(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    receipt = _write(service, principal, Y, dry_run=True)
    assert receipt.status is not WriteStatus.ADMITTED
    _refused_for_namespace(receipt)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("memory.search", {"query": "release", "namespaces": [Y]}),
        ("memory.hydrate", {"task": "release", "namespaces": [Y]}),
    ],
    ids=["search-y", "hydrate-y"],
)
def test_c_a_read_naming_an_ungranted_namespace_is_denied(
    issuer: FakeIssuer, service: MemoryService, tool: str, arguments: dict[str, Any]
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    with pytest.raises(AuthorizationError, match=f"not authorized to read '{Y}'"):
        _call(service, principal, tool, **arguments)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("memory.search", {"query": "release", "namespaces": [X, Y]}),
        ("memory.hydrate", {"task": "release", "namespaces": [X, Y]}),
    ],
    ids=["search-fan-in", "hydrate-fan-in"],
)
def test_c_a_fan_in_reads_only_the_granted_namespace_and_reports_the_other(
    issuer: FakeIssuer, service: MemoryService, tool: str, arguments: dict[str, Any]
) -> None:
    # ADR-111 decision e (filter-and-report) replaces the whole-request
    # refusal: the granted namespace is read, the ungranted one is named as
    # refused and never read.
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    receipt = _call(service, principal, tool, **arguments)
    assert X in receipt.namespaces_authorized
    assert Y not in receipt.namespaces_authorized
    assert receipt.namespaces_refused == (Y,)


# -- (d) cross-principal denial --------------------------------------------------


@pytest.mark.parametrize(
    "key", ["actor", "actor_identity", "surface", "surface_identity", "client_id"]
)
def test_d_no_caller_supplied_identity_is_honoured(
    issuer: FakeIssuer, service: MemoryService, key: str
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    with pytest.raises(AuthorizationError, match=f"cannot set {key}"):
        _call(
            service,
            principal,
            "memory.write_agent",
            namespace=X,
            repository=REPOSITORY,
            content="a",
            **{key: "b"},
        )


@pytest.mark.parametrize("key", ["principal_id", "agent_id", "actor_ref", "subject"])
def test_d_an_identity_shaped_argument_is_refused_not_ignored(
    issuer: FakeIssuer, service: MemoryService, key: str
) -> None:
    principal = _principal(issuer, {SUBJECT: _grant(X)})
    with pytest.raises(ValueError, match=f"unknown argument\\(s\\) {key}"):
        _call(
            service, principal, "memory.search", query="a", namespaces=[X], **{key: OTHER_SUBJECT}
        )


def _two_writers(
    issuer: FakeIssuer, service: MemoryService
) -> tuple[MemoryPrincipal, MemoryPrincipal, Any]:
    grants = {SUBJECT: _grant(X), OTHER_SUBJECT: _grant(X)}
    principal_a = _principal(issuer, grants)
    principal_b = _principal(issuer, grants, subject=OTHER_SUBJECT)
    owned_by_b = _write(service, principal_b, X, content="the x release is frozen")
    assert owned_by_b.status is WriteStatus.ADMITTED
    return principal_a, principal_b, owned_by_b


def test_d_a_principal_without_maintain_cannot_supersede_another_principals_record(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    principal_a, _, owned_by_b = _two_writers(issuer, service)
    receipt = _write(
        service,
        principal_a,
        X,
        content="the x release is open",
        supersedes=[str(owned_by_b.record_id)],
    )
    assert receipt.status is WriteStatus.REJECTED
    assert receipt.authorization is not None
    assert any("maintain grant" in reason for reason in receipt.authorization.reasons)
    record = service.store.get_record(owned_by_b.record_id)
    assert record is not None and record.state is MemoryState.ACTIVE


@pytest.mark.parametrize("dry_run", [False, True])
def test_d_a_principal_without_maintain_cannot_delete_another_principals_record(
    issuer: FakeIssuer, service: MemoryService, dry_run: bool
) -> None:
    principal_a, _, owned_by_b = _two_writers(issuer, service)
    with pytest.raises(AuthorizationError, match=f"not authorized to admin '{X}'"):
        _call(
            service,
            principal_a,
            "memory.delete",
            record_id=str(owned_by_b.record_id),
            reason="cleanup",
            verification_reference="witness-269",
            dry_run=dry_run,
        )
    record = service.store.get_record(owned_by_b.record_id)
    assert record is not None and record.state is MemoryState.ACTIVE


def test_d_a_reuse_against_another_principals_record_is_attributed_to_the_caller(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    """Policy does not reserve reuse to the record's author: a reader records its
    own reuse event. The witness is that the event is the caller's, never B's,
    and B's record is untouched."""

    principal_a, _, owned_by_b = _two_writers(issuer, service)
    receipt = _call(
        service,
        principal_a,
        "memory.record_reuse",
        event={
            "event_id": "witness-269-reuse",
            "record_id": str(owned_by_b.record_id),
            "outcome": "accelerated_execution",
            "body": {},
        },
    )
    assert receipt.status is MemoryReuseStatus.RECORDED
    events = [
        record
        for record in service.store.list_records(TENANT, X)
        if record.metadata.get("reuse_event_id") == "witness-269-reuse"
    ]
    assert len(events) == 1
    assert events[0].created_by == f"{TENANT}:{SUBJECT}"
    assert OTHER_SUBJECT not in events[0].created_by
    original = service.store.get_record(owned_by_b.record_id)
    assert original is not None and original.state is MemoryState.ACTIVE
    assert original.created_by == f"{TENANT}:{OTHER_SUBJECT}"


def test_d_a_reuse_against_a_record_in_an_ungranted_namespace_is_denied(
    issuer: FakeIssuer, service: MemoryService
) -> None:
    grants = {SUBJECT: _grant(X), OTHER_SUBJECT: _grant(Y)}
    principal_a = _principal(issuer, grants)
    principal_y = _principal(issuer, grants, subject=OTHER_SUBJECT)
    owned_in_y = _write(service, principal_y, Y)
    with pytest.raises(AuthorizationError, match=f"not authorized to read '{Y}'"):
        _call(
            service,
            principal_a,
            "memory.record_reuse",
            event={
                "event_id": "witness-269-cross",
                "record_id": str(owned_in_y.record_id),
                "outcome": "accelerated_execution",
                "body": {},
            },
        )


@pytest.mark.parametrize("tool", ["memory.record_reuse", "memory.write_agent", "memory.delete"])
def test_d_a_hook_principal_cannot_perform_agent_only_operations(
    service: MemoryService, tool: str
) -> None:
    registry = HookPrincipalRegistry(
        MemorySettings(
            local_tenant_id=TENANT,
            local_organization_id="quantum-l9",
            local_workspace_id="l9-workspace",
        ),
        {
            "hook-m2m-client": {
                "surface": "claude-code",
                "operations": ["write", "ingest_candidate", "close", "search"],
                "record_classes": ["observation"],
                "max_records": 1,
                "max_bytes": 4096,
                "provenance_required": True,
                "read_namespaces": [X],
                "write_namespaces": [X],
            }
        },
    )
    hook = registry.principal_for("hook-m2m-client")
    with pytest.raises(AuthorizationError, match=f"not bound to call {tool}"):
        _call(service, hook, tool, record_id="00000000-0000-0000-0000-000000000000")
