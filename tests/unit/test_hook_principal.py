"""Envelope-bound hook principals (ADR-108).

A client-credentials token has no end user. Its client becomes a principal
only when the operator bound that client id in
``L9_MEMORY_HOOK_PRINCIPALS_JSON``; the principal is then neither a person nor
an agent, and every call it makes is held to the operator envelope.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.hook_principal import (
    HOOK_PRINCIPALS_ENV,
    HookPrincipalRegistry,
    enforce_hook_envelope,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import EvidenceKind, MemoryPrincipal, WriteStatus
from l9_graphite_memory.contracts.identity import (
    HOOK_AUTH_METHOD,
    HOOK_PRINCIPAL_TYPE,
    HookEnvelope,
)
from l9_graphite_memory.errors import AuthenticationError, AuthorizationError, ConfigurationError
from l9_graphite_memory.mcp_tools import (
    SURFACE_CLAIM_WARNING,
    MCPToolApplication,
    tool_definitions,
    tool_definitions_for,
)
from l9_graphite_memory.repository_corpus import RepositoryCorpusError
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.memory_service import HOOK_TRUST_CAP, TRUST_CLAMPED_WARNING
from tests.unit.test_derived_grants import MIXED

CLIENT_ID = "hook-m2m-client"
NAMESPACE = "repo-a"
REPOSITORY = "Quantum-L9/l9-graphiti-memory"


def _binding(**overrides: Any) -> dict[str, Any]:
    binding: dict[str, Any] = {
        "surface": "claude-code",
        "operations": ["write", "ingest_candidate", "close", "search"],
        "record_classes": ["observation", "decision", "meta", "semantic"],
        "max_records": 1,
        "max_bytes": 4096,
        "provenance_required": True,
        "read_namespaces": [NAMESPACE],
        "write_namespaces": [NAMESPACE],
    }
    binding.update(overrides)
    return binding


def _settings() -> MemorySettings:
    return MemorySettings(
        local_tenant_id="l9",
        local_organization_id="quantum-l9",
        local_workspace_id="l9-workspace",
    )


def _registry(binding: dict[str, Any] | None = None, **kwargs: Any) -> HookPrincipalRegistry:
    return HookPrincipalRegistry(_settings(), {CLIENT_ID: binding or _binding()}, **kwargs)


@pytest.fixture
def service() -> MemoryService:
    memory = MemoryService(InMemoryRecordStore(), NullProjection())
    memory.initialize()
    return memory


@pytest.fixture
def principal() -> MemoryPrincipal:
    return _registry().principal_for(CLIENT_ID)


def _write(service: MemoryService, principal: MemoryPrincipal, **overrides: Any) -> Any:
    arguments: dict[str, Any] = {
        "namespace": NAMESPACE,
        "repository": REPOSITORY,
        "content": "Session closed after the deploy rehearsal.",
        "memory_class": "observation",
    }
    arguments.update(overrides)
    return MCPToolApplication(service).call(principal, "memory.ingest", arguments)


# --- binding and principal -------------------------------------------------------


def test_a_bound_client_is_a_hook_principal_with_no_actor(principal) -> None:
    assert principal.principal_type == HOOK_PRINCIPAL_TYPE
    assert principal.auth_method == HOOK_AUTH_METHOD
    assert principal.agent_id is None
    assert principal.user_id is None
    assert principal.actor_evidence_refs == ()
    assert principal.surface_ref is None
    assert principal.oauth_client_id == CLIENT_ID
    assert principal.principal_id.startswith("hook-surface:claude-code:client:")
    assert CLIENT_ID not in principal.principal_id
    assert principal.hook_envelope is not None
    assert principal.hook_envelope.provenance == "hook-surface:claude-code"


def test_an_unbound_client_is_refused_as_user_less() -> None:
    registry = _registry()
    with pytest.raises(AuthenticationError, match="not a bound hook principal"):
        registry.principal_for("some-other-client")
    with pytest.raises(AuthenticationError):
        registry.principal_for(None)


def test_no_binding_variable_binds_nobody(monkeypatch) -> None:
    monkeypatch.delenv(HOOK_PRINCIPALS_ENV, raising=False)
    registry = HookPrincipalRegistry.from_environment(_settings())
    assert len(registry) == 0
    with pytest.raises(AuthenticationError):
        registry.principal_for(CLIENT_ID)


def test_the_binding_variable_is_read_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv(HOOK_PRINCIPALS_ENV, json.dumps({CLIENT_ID: _binding()}))
    registry = HookPrincipalRegistry.from_environment(_settings())
    assert registry.principal_for(CLIENT_ID).principal_type == HOOK_PRINCIPAL_TYPE


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"provenance_required": False}, "provenance is mandatory"),
        ({"operations": ["write", "distill"]}, "may never perform"),
        ({"operations": ["promote"]}, "may never perform"),
        ({"operations": ["write_agent"]}, "may never perform"),
        ({"operations": ["teleport"]}, "unknown operation"),
        ({"record_classes": ["identity"]}, "'identity'"),
        ({"record_classes": ["vibes"]}, "unknown record class"),
        ({"record_classes": []}, "without record classes"),
        ({"max_records": 0}, "without record classes"),
        ({"write_namespaces": ["*"]}, "may not hold"),
        ({"write_namespaces": ["main"]}, "may not hold"),
        ({"is_admin": True}, "malformed"),
        ({"surface": "Claude Code"}, "malformed"),
        ({"max_bytes": 10_000_000}, "malformed"),
    ],
)
def test_a_malformed_or_overbroad_binding_stops_startup(overrides, message) -> None:
    with pytest.raises(ConfigurationError, match=message) as caught:
        _registry(_binding(**overrides))
    assert CLIENT_ID not in str(caught.value)


def test_the_repository_token_expands_through_the_adr_107_function() -> None:
    registry = _registry(
        _binding(
            read_namespaces=["@l9-repositories"],
            write_namespaces=["@l9-repositories", "alpha"],
        ),
        corpus_loader=MIXED,
    )
    principal = registry.principal_for(CLIENT_ID)
    # Write reaches only current repositories; read reaches all of them.
    assert principal.write_namespaces == ("alpha", "pr-repair")
    assert principal.read_namespaces == ("alpha", "golden-repo", "pr-repair")


def test_an_unknown_token_stops_startup() -> None:
    with pytest.raises(ConfigurationError, match="unknown derived namespace token"):
        _registry(_binding(write_namespaces=["@everything"]), corpus_loader=MIXED)


def test_an_unusable_projection_stops_startup() -> None:
    def broken() -> Any:
        raise RepositoryCorpusError("projection missing")

    with pytest.raises(ConfigurationError, match="cannot expand write_namespaces"):
        _registry(_binding(write_namespaces=["@l9-repositories"]), corpus_loader=broken)


def test_a_hook_principal_cannot_carry_an_actor(principal) -> None:
    with pytest.raises(ValueError, match="no actor"):
        MemoryPrincipal.model_validate({**principal.model_dump(), "agent_id": "claude-code"})


def test_only_a_hook_principal_uses_the_hook_door() -> None:
    envelope = HookEnvelope(
        surface="claude-code", operations=("search",), max_records=0, max_bytes=0
    )
    with pytest.raises(ValueError, match="hook envelope"):
        MemoryPrincipal(principal_id="p", tenant_id="t", hook_envelope=envelope)
    with pytest.raises(ValueError, match="hook principal's alone"):
        MemoryPrincipal(principal_id="p", tenant_id="t", auth_method=HOOK_AUTH_METHOD)


# --- envelope enforcement through the MCP layer ----------------------------------


def test_a_write_inside_the_envelope_is_admitted_with_hook_provenance(service, principal) -> None:
    receipt = _write(service, principal)
    assert receipt.status is WriteStatus.ADMITTED, receipt.admission.reasons
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert "hook-surface:claude-code" in record.tags
    hook_evidence = [
        item
        for item in record.evidence
        if item.kind is EvidenceKind.OBSERVATION and item.source_id == "hook-surface:claude-code"
    ]
    assert len(hook_evidence) == 1
    assert record.provenance.source_agent_id is None


def test_close_inside_the_envelope_is_served(service, principal) -> None:
    result = MCPToolApplication(service).call(
        principal,
        "memory.close",
        {"namespace": NAMESPACE, "repository": REPOSITORY, "summary": "closed", "dry_run": True},
    )
    assert result is not None


def test_a_read_the_binding_lists_is_served(service, principal) -> None:
    found = MCPToolApplication(service).call(
        principal, "memory.search", {"namespaces": [NAMESPACE], "query": "deploy"}
    )
    assert found is not None


@pytest.mark.parametrize(
    "tool",
    [
        "memory.write_agent",
        "write_agent",
        "memory.write_governed",
        "memory.promote",
        "memory.delete",
        "memory.distill",
        "memory.phase_lock",
        "memory.bootstrap",
        "memory.hydrate",
        "memory.graph.capabilities",
    ],
)
def test_a_tool_outside_the_envelope_is_refused(service, principal, tool) -> None:
    with pytest.raises(AuthorizationError, match="not bound to call"):
        MCPToolApplication(service).call(
            principal, tool, {"namespace": NAMESPACE, "repository": REPOSITORY}
        )


def test_a_record_class_outside_the_envelope_is_refused(service, principal) -> None:
    with pytest.raises(AuthorizationError, match="record class 'procedural'"):
        _write(service, principal, memory_class="lesson")


def test_a_request_over_the_byte_bound_is_refused(service, principal) -> None:
    with pytest.raises(AuthorizationError, match="4096 bytes"):
        _write(service, principal, content="x" * 5000)


def test_a_mismatched_hook_surface_tag_cannot_become_hook_provenance(service, principal) -> None:
    """D25: a hook's caller hook-surface: tag other than its envelope stamp is
    stored as claimed-hook-surface:, with a warning, never as provenance."""

    receipt = _write(service, principal, tags=["hook-surface:cursor"])
    assert receipt.status is WriteStatus.ADMITTED, receipt.admission.reasons
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert "claimed-hook-surface:cursor" in record.tags
    assert "hook-surface:cursor" not in record.tags
    assert [tag for tag in record.tags if tag.startswith("hook-surface:")] == [
        "hook-surface:claude-code"
    ]
    assert any(w.startswith(SURFACE_CLAIM_WARNING) for w in receipt.warnings)


def test_the_governance_carrier_tag_shape_is_accepted_with_one_stamp(service, principal) -> None:
    """D25: Cursor-Governance's hosted carrier sends memory.ingest as the hook
    principal with its own envelope stamp; that tag is the server stamp, stored
    once, with no claim warning."""

    receipt = _write(
        service, principal, tags=["decision", "carrier:hosted", "hook-surface:claude-code"]
    )
    assert receipt.status is WriteStatus.ADMITTED, receipt.admission.reasons
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert {"decision", "carrier:hosted"} <= set(record.tags)
    assert [tag for tag in record.tags if "hook-surface:" in tag] == ["hook-surface:claude-code"]
    assert not any(w.startswith(SURFACE_CLAIM_WARNING) for w in receipt.warnings)


def test_a_close_class_outside_the_envelope_is_refused(service) -> None:
    principal = _registry(_binding(record_classes=["observation"])).principal_for(CLIENT_ID)
    with pytest.raises(AuthorizationError, match="record class 'meta'"):
        MCPToolApplication(service).call(
            principal,
            "memory.close",
            {"namespace": NAMESPACE, "repository": REPOSITORY, "summary": "closed"},
        )


def test_a_zero_record_envelope_refuses_every_write() -> None:
    envelope = HookEnvelope(
        surface="claude-code",
        operations=("write",),
        record_classes=("observation",),
        max_records=0,
        max_bytes=4096,
    )
    principal = MemoryPrincipal(
        principal_id="hook-surface:claude-code:client:x",
        tenant_id="l9",
        auth_method=HOOK_AUTH_METHOD,
        principal_type=HOOK_PRINCIPAL_TYPE,
        hook_envelope=envelope,
    )
    with pytest.raises(AuthorizationError, match="no records"):
        enforce_hook_envelope(principal, "memory.ingest", {"memory_class": "observation"})


# --- governed candidates: the envelope checks the resolved class (M-H1, D21) ------


def _candidate(primary_class: Any) -> dict[str, Any]:
    sha = "0123456789abcdef0123456789abcdef01234567"
    return {
        "schema_version": "1.0.0",
        "kind": "MemoryCandidate",
        "candidate_id": f"hook-mh1:{primary_class}",
        "source": {
            "repository": "Quantum-L9/l9-graphiti-memory",
            "sha": sha,
            "visibility": "namespace_local",
            "namespace": NAMESPACE,
        },
        "knowledge": {
            "primary_class": primary_class,
            "statement": f"candidate of type {primary_class}",
            "confidence": 0.9,
            "invalidation_conditions": [
                {"condition_type": "repository_state_changed", "selector": sha}
            ],
        },
        "governance": {
            "authority_class": "advisory",
            "route": "memory",
            "promotion_decision": "promote",
            "may_override_repository_state": False,
            "may_override_canonical_authority": False,
        },
    }


def _semantic_only_principal() -> MemoryPrincipal:
    return _registry(_binding(record_classes=["semantic"], max_bytes=65536)).principal_for(
        CLIENT_ID
    )


@pytest.mark.parametrize(
    ("primary_class", "stored"),
    [
        ("rejected_approach", "decision"),
        ("context_requirement", "constraint"),
        ("dependency_finding", "observation"),
    ],
)
def test_a_candidate_mapped_outside_the_envelope_is_refused(service, primary_class, stored) -> None:
    principal = _semantic_only_principal()
    with pytest.raises(AuthorizationError, match=f"record class '{stored}'"):
        MCPToolApplication(service).call(
            principal,
            "memory.ingest_governed_candidate",
            {"candidate": _candidate(primary_class)},
        )


def test_a_session_continuation_candidate_is_still_allowed_as_semantic(service) -> None:
    principal = _semantic_only_principal()
    result = MCPToolApplication(service).call(
        principal,
        "memory.ingest_governed_candidate",
        {"candidate": _candidate("session_continuation")},
    )
    assert result.status.value == "admitted", result.reason


@pytest.mark.parametrize("primary_class", ["session_daydream", "semantic", None])
def test_a_candidate_of_unknown_type_is_refused(primary_class) -> None:
    principal = _semantic_only_principal()
    with pytest.raises(AuthorizationError, match="unsupported generated-data class"):
        enforce_hook_envelope(
            principal,
            "memory.ingest_governed_candidate",
            {"candidate": _candidate(primary_class)},
        )


def test_a_candidate_without_knowledge_is_refused() -> None:
    principal = _semantic_only_principal()
    with pytest.raises(AuthorizationError, match="unsupported generated-data class"):
        enforce_hook_envelope(principal, "memory.ingest_governed_candidate", {"candidate": {}})


def test_the_namespace_is_still_decided_by_memory_service(service, principal) -> None:
    receipt = _write(service, principal, namespace="repo-z")
    assert receipt.status is not WriteStatus.ADMITTED


# --- tool listing ----------------------------------------------------------------


def test_a_hook_principal_is_offered_only_its_bound_tools(principal) -> None:
    names = {item["name"] for item in tool_definitions_for(principal)}
    assert names == {
        "memory.ingest",
        "memory.ingest_governed_candidate",
        "memory.close",
        "memory.search",
    }


def test_other_principals_see_the_full_tool_list() -> None:
    person = MemoryPrincipal(principal_id="p", tenant_id="t")
    assert tool_definitions_for(person) == tool_definitions()


# --- trust cap and reserved tags (ADR-044 amendment 2026-12-01) ---------------


def test_a_hook_write_is_capped_at_the_hook_trust(service, principal) -> None:
    receipt = _write(service, principal, source_trust=1.0)
    assert receipt.status is WriteStatus.ADMITTED, receipt.admission.reasons
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert record.provenance.source_trust == HOOK_TRUST_CAP == 0.6
    assert any(warning.startswith(TRUST_CLAMPED_WARNING) for warning in receipt.warnings)


def test_an_omitted_hook_trust_is_the_hook_cap(service, principal) -> None:
    receipt = _write(service, principal)
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert record.provenance.source_trust == HOOK_TRUST_CAP
    assert not any(warning.startswith(TRUST_CLAMPED_WARNING) for warning in receipt.warnings)


def test_a_hook_close_carries_the_hook_cap(service, principal) -> None:
    MCPToolApplication(service).call(
        principal,
        "memory.close",
        {"namespace": NAMESPACE, "repository": REPOSITORY, "summary": "closed"},
    )
    records = service.store.list_records(principal.tenant_id, NAMESPACE)
    assert records and all(record.provenance.source_trust == HOOK_TRUST_CAP for record in records)


def test_a_hook_stamp_is_not_an_oauth_surface_stamp(service, principal) -> None:
    receipt = _write(service, principal)
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert not any(tag.startswith("surface:") for tag in record.tags)


def test_a_hook_surface_tag_has_no_server_value_and_is_claimed(service, principal) -> None:
    receipt = _write(service, principal, tags=["surface:claude-code-web"])
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert "claimed-surface:claude-code-web" in record.tags
    assert "hook-surface:claude-code" in record.tags
    assert any(w.startswith(SURFACE_CLAIM_WARNING) for w in receipt.warnings)


@pytest.mark.parametrize("tag", ["actor:claude-code", "claimed-hook-surface:claude-code"])
def test_a_hook_cannot_send_actor_or_claimed_tags(service, principal, tag) -> None:
    with pytest.raises(AuthorizationError, match="the server stamps it"):
        _write(service, principal, tags=[tag])


def test_an_agent_tag_is_not_reserved_for_a_hook(service, principal) -> None:
    receipt = _write(service, principal, tags=["agent:claude-code"])
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    assert "agent:claude-code" in record.tags
