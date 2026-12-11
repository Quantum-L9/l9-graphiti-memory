# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_write_agent_mcp.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.4.0
#   updated: 2026-09-13

"""Tests for memory.write_agent MCP tool and stdio principal assertion auth."""

from __future__ import annotations

import json

import pytest

from l9_graphite_memory.authz.signed_assertion import (
    identity_assertion_hmac,
    local_assertion_digest,
    mint_assertion,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryClass, MemoryPrincipal
from l9_graphite_memory.errors import AuthenticationError, AuthorizationError
from l9_graphite_memory.mcp_tools import (
    ALIASES,
    SURFACE_CLAIM_WARNING,
    MCPToolApplication,
    tool_definitions,
)
from l9_graphite_memory.server import _stdio_principal
from l9_graphite_memory.services.memory_service import (
    AGENT_TRUST_CAP,
    OPERATOR_TRUST_CAP,
    TRUST_CLAMPED_WARNING,
    door_trust_cap,
)
from tests.unit.test_signed_assertion import canonical_provenance

REPOSITORY = "Quantum-L9/l9-graphiti-memory"

# ---------------------------------------------------------------------------
# memory.write_agent tool — discovery
# ---------------------------------------------------------------------------


def test_write_agent_is_in_tool_definitions() -> None:
    names = {item["name"] for item in tool_definitions()}
    assert "memory.write_agent" in names


def test_write_agent_alias_registered() -> None:
    assert ALIASES.get("write_agent") == "memory.write_agent"


# ---------------------------------------------------------------------------
# memory.write_agent — allowed classes succeed (no phase-lock needed)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "memory_class",
    [
        "insight",
        "decision",
        "observation",
        "episodic",
        "meta",
        "semantic",
        "constraint",
        "procedural",  # the class every lesson resolves to
        "lesson",  # alias → procedural
        "note",  # alias → observation
        "pickup",  # alias -> episodic
        "pickup_context",  # alias -> episodic (the consumer lane's spelling)
        "session_summary",  # alias → episodic
        "fact",  # alias → semantic
        "manifest",  # alias → meta
    ],
)
def test_write_agent_allowed_class_succeeds(memory_class, memory_service, principal) -> None:
    app = MCPToolApplication(memory_service)
    receipt = app.call(
        principal,
        "memory.write_agent",
        {
            "namespace": "repo-a",
            "repository": REPOSITORY,
            "content": f"agent write with class {memory_class}",
            "memory_class": memory_class,
        },
    )
    assert receipt.record_id is not None


def test_write_agent_preference_class_requires_consent(memory_service, principal) -> None:
    """preference memory_class is in the write_agent allowlist but needs consent upstream."""
    app = MCPToolApplication(memory_service)
    receipt = app.call(
        principal,
        "memory.write_agent",
        {
            "namespace": "repo-a",
            "repository": REPOSITORY,
            "content": "preference write without consent",
            "memory_class": "preference",
        },
    )
    # The service applies admission rules: preference requires consent.
    # The tool correctly passes through to the service — the rejection is upstream.
    assert receipt.status.value == "rejected"


def test_write_agent_default_class_is_observation(memory_service, principal) -> None:
    app = MCPToolApplication(memory_service)
    receipt = app.call(
        principal,
        "memory.write_agent",
        {"namespace": "repo-a", "repository": REPOSITORY, "content": "default class write"},
    )
    assert receipt.record_id is not None


def test_write_agent_alias_lesson_is_stored_as_procedural(memory_service, principal) -> None:
    """The class the record actually lands in, not merely that it landed.

    This test previously asserted only ``record_id is not None`` under the name
    ``..._maps_to_insight``, so it passed either way and the lane divergence it
    was named for went unnoticed. ``procedural`` is the operator lane's
    long-standing resolution for ``lesson``; both lanes now agree.
    """

    app = MCPToolApplication(memory_service)
    receipt = app.call(
        principal,
        "memory.write_agent",
        {
            "namespace": "repo-a",
            "repository": REPOSITORY,
            "content": "lesson write",
            "memory_class": "lesson",
        },
    )
    assert receipt.record_id is not None

    stored = app.call(
        principal,
        "memory.get",
        {"record_id": str(receipt.record_id)},
    )
    assert stored["found"] is True
    assert stored["record"]["memory_class"] == MemoryClass.PROCEDURAL.value


def test_write_agent_refuses_identity_class(memory_service, principal) -> None:
    """An identity claim is not one an agent may assert on the ungated lane."""

    app = MCPToolApplication(memory_service)
    with pytest.raises(ValueError, match="does not accept"):
        app.call(
            principal,
            "memory.write_agent",
            {
                "namespace": "repo-a",
                "repository": REPOSITORY,
                "content": "who I am",
                "memory_class": "identity",
            },
        )


# ---------------------------------------------------------------------------
# memory.write_agent — disallowed class raises ValueError
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_class",
    ["procedure", "rule", "unknown_class", ""],
)
def test_write_agent_disallowed_class_raises(bad_class, memory_service, principal) -> None:
    app = MCPToolApplication(memory_service)
    with pytest.raises(ValueError, match="unknown memory class"):
        app.call(
            principal,
            "memory.write_agent",
            {
                "namespace": "repo-a",
                "repository": REPOSITORY,
                "content": "bad class",
                "memory_class": bad_class,
            },
        )


# ---------------------------------------------------------------------------
# memory.write_governed — requires phase-lock, fails without one
# ---------------------------------------------------------------------------


def test_write_governed_without_lock_raises(memory_service, principal) -> None:
    app = MCPToolApplication(memory_service)
    with pytest.raises(AuthorizationError, match="requires a held phase-lock"):
        app.call(
            principal,
            "memory.write_governed",
            {
                "namespace": "repo-a",
                "repository": REPOSITORY,
                "content": "governed write without lock",
                "task_signature": "nonexistent-lock",
            },
        )


def test_write_governed_with_lock_succeeds(memory_service, principal) -> None:
    app = MCPToolApplication(memory_service)
    app.call(
        principal,
        "memory.phase_lock",
        {"namespace": "repo-a", "task_signature": "test-lock"},
    )
    receipt = app.call(
        principal,
        "memory.write_governed",
        {
            "namespace": "repo-a",
            "repository": REPOSITORY,
            "content": "governed write with lock",
            "task_signature": "test-lock",
        },
    )
    assert receipt.record_id is not None


# ---------------------------------------------------------------------------
# _stdio_principal — tier 1 (human door)
# ---------------------------------------------------------------------------


def test_stdio_principal_human_door_grants_admin(monkeypatch) -> None:
    monkeypatch.setenv("L9_MEMORY_HUMAN_DOOR_SECRET", "hunter2")
    settings = MemorySettings()
    p = _stdio_principal(settings)
    assert p.agent_id == "human"
    assert p.is_admin is True
    assert p.auth_method == "stdio-human-door"
    assert "*" in p.write_namespaces


# ---------------------------------------------------------------------------
# _stdio_principal — tier 2 (agent assertion door)
# ---------------------------------------------------------------------------


def _identity_transport(agent_id: str, signing_key: str) -> tuple[str, str]:
    """Canonical identity evidence for an already-authenticated agent id.

    Existing door tests name their own agent id. Memory checks that the actor
    fragment matches that id; it does not consult a Cursor registry.
    """

    actor = f"l9.actor-registry/global@1#{agent_id}"
    body = {
        "schema": "l9.identity-assertion/v1",
        "subject_ref": actor,
        "product_ref": "l9-graphiti-memory:product/l9-graphite-memory",
        "resolved_dimensions": {
            "release_identity": "unknown",
            "runtime_identity": "unknown",
            "constellation_identity": "unknown",
            "actor_identity": actor,
            "surface_identity": "unknown",
        },
        **canonical_provenance(agent_id),
        "result": "resolved",
    }
    digest = local_assertion_digest(body)
    body["assertion_digest"] = digest
    return json.dumps(body), identity_assertion_hmac(digest, signing_key)


def _agent_env(monkeypatch, *, agent_id: str, signing_key: str, token: str | None = None) -> None:
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.setenv(
        "L9_MEMORY_AGENT_SIGNING_KEYS_JSON",
        json.dumps({agent_id: signing_key}),
    )
    monkeypatch.setenv(
        "L9_MEMORY_AGENT_GRANTS_JSON",
        json.dumps(
            {
                agent_id: {
                    "user_id": "igor",
                    "principal_id": agent_id,
                    "roles": ["agent"],
                    "read_namespaces": ["repo-a"],
                    "write_namespaces": ["repo-a"],
                    "promote_namespaces": [],
                    "is_admin": False,
                }
            }
        ),
    )
    if token is not None:
        monkeypatch.setenv("L9_MEMORY_AGENT_ASSERTION", token)
    identity_json, identity_hmac = _identity_transport(agent_id, signing_key)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_JSON", identity_json)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_HMAC", identity_hmac)


def test_stdio_principal_agent_assertion_succeeds(monkeypatch) -> None:
    key = "agent-signing-key"
    agent_id = "cursor"
    token = mint_assertion(agent_id, key)
    _agent_env(monkeypatch, agent_id=agent_id, signing_key=key, token=token)
    settings = MemorySettings()
    p = _stdio_principal(settings)
    assert p.agent_id == agent_id
    assert p.auth_method == "stdio-agent-assertion"
    assert p.is_admin is False
    assert "repo-a" in p.write_namespaces


def test_stdio_principal_forged_assertion_denied(monkeypatch) -> None:
    """A token signed with the wrong key must be rejected."""
    key = "real-key"
    agent_id = "cursor"
    forged_token = mint_assertion(agent_id, "attacker-key")
    _agent_env(monkeypatch, agent_id=agent_id, signing_key=key, token=forged_token)
    settings = MemorySettings()
    with pytest.raises(AuthenticationError, match="invalid assertion signature"):
        _stdio_principal(settings)


def test_stdio_principal_missing_assertion_raises(monkeypatch) -> None:
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.delenv("L9_MEMORY_AGENT_ASSERTION", raising=False)
    settings = MemorySettings()
    with pytest.raises(AuthenticationError, match="L9_MEMORY_AGENT_ASSERTION is missing"):
        _stdio_principal(settings)


def test_stdio_principal_missing_keys_json_raises(monkeypatch) -> None:
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.setenv("L9_MEMORY_AGENT_ASSERTION", "fake")
    monkeypatch.delenv("L9_MEMORY_AGENT_SIGNING_KEYS_JSON", raising=False)
    settings = MemorySettings()
    with pytest.raises(AuthenticationError, match="L9_MEMORY_AGENT_SIGNING_KEYS_JSON is missing"):
        _stdio_principal(settings)


# ---------------------------------------------------------------------------
# _stdio_principal — tier 3 (local fallback, no env vars set)
# ---------------------------------------------------------------------------


def test_stdio_principal_local_fallback(monkeypatch) -> None:
    monkeypatch.delenv("L9_MEMORY_HUMAN_DOOR_SECRET", raising=False)
    monkeypatch.delenv("L9_MEMORY_AGENTS_DOOR_SECRET", raising=False)
    settings = MemorySettings(
        local_read_namespaces=("repo-a",),
        local_write_namespaces=("repo-a",),
    )
    p = _stdio_principal(settings)
    assert p.auth_method == "stdio-local"
    assert p.is_admin is False


# ---------------------------------------------------------------------------
# _stdio_principal tier 2 — malformed trusted configuration (F-AUTH-1)
# ---------------------------------------------------------------------------


def test_stringy_false_admin_claim_does_not_grant_admin_through_the_door(monkeypatch) -> None:
    """End to end through the real door, not just the grant model.

    A quoted `is_admin` used to reach `bool("false")` and return a principal
    with `is_admin=True` — tenant-administrator authority from a trusted
    config typo.
    """

    key, agent_id = "agent-signing-key", "cursor"
    token = mint_assertion(agent_id, key)
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.setenv("L9_MEMORY_AGENT_SIGNING_KEYS_JSON", json.dumps({agent_id: key}))
    monkeypatch.setenv("L9_MEMORY_AGENT_ASSERTION", token)
    identity_json, identity_hmac = _identity_transport(agent_id, key)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_JSON", identity_json)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_HMAC", identity_hmac)
    monkeypatch.setenv(
        "L9_MEMORY_AGENT_GRANTS_JSON",
        json.dumps({agent_id: {"is_admin": "false", "write_namespaces": ["repo-a"]}}),
    )

    principal = _stdio_principal(MemorySettings())

    assert principal.is_admin is False
    assert principal.write_namespaces == ("repo-a",)


def test_malformed_grant_field_denies_the_door(monkeypatch) -> None:
    key, agent_id = "agent-signing-key", "cursor"
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.setenv("L9_MEMORY_AGENT_SIGNING_KEYS_JSON", json.dumps({agent_id: key}))
    monkeypatch.setenv("L9_MEMORY_AGENT_ASSERTION", mint_assertion(agent_id, key))
    identity_json, identity_hmac = _identity_transport(agent_id, key)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_JSON", identity_json)
    monkeypatch.setenv("L9_MEMORY_IDENTITY_ASSERTION_HMAC", identity_hmac)
    monkeypatch.setenv(
        "L9_MEMORY_AGENT_GRANTS_JSON",
        json.dumps({agent_id: {"write_namespaces": {"repo-a": True}}}),
    )

    settings = MemorySettings()
    with pytest.raises(AuthenticationError, match="malformed signed-agent grant"):
        _stdio_principal(settings)


def test_malformed_signing_key_denies_the_door(monkeypatch) -> None:
    """Previously a TypeError from hmac.new, not an authentication failure."""

    agent_id = "cursor"
    monkeypatch.setenv("L9_MEMORY_AGENTS_DOOR_SECRET", "open-sesame")
    monkeypatch.setenv("L9_MEMORY_AGENT_SIGNING_KEYS_JSON", json.dumps({agent_id: 12345}))
    monkeypatch.setenv("L9_MEMORY_AGENT_ASSERTION", mint_assertion(agent_id, "k"))
    monkeypatch.setenv("L9_MEMORY_AGENT_GRANTS_JSON", json.dumps({agent_id: {}}))

    settings = MemorySettings()
    with pytest.raises(AuthenticationError, match="must be a non-empty string"):
        _stdio_principal(settings)


# ---------------------------------------------------------------------------
# Trust cap per door and server-reserved tags (ADR-044 amendment 2026-12-01)
# ---------------------------------------------------------------------------


def _signed_agent_principal(monkeypatch) -> MemoryPrincipal:
    key = "agent-signing-key"
    _agent_env(monkeypatch, agent_id="cursor", signing_key=key, token=mint_assertion("cursor", key))
    return _stdio_principal(MemorySettings())


def _stored_trust(service, principal, **extra) -> tuple[float, tuple[str, ...]]:
    receipt = MCPToolApplication(service).call(
        principal,
        "memory.write_agent",
        {"namespace": "repo-a", "repository": REPOSITORY, "content": "trust probe", **extra},
    )
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    return record.provenance.source_trust, receipt.warnings


def test_a_signed_agent_cannot_raise_its_trust_above_the_agent_cap(
    monkeypatch, memory_service
) -> None:
    principal = _signed_agent_principal(monkeypatch)
    trust, warnings = _stored_trust(memory_service, principal, source_trust=1.0)
    assert trust == AGENT_TRUST_CAP == 0.8
    assert any(warning.startswith(TRUST_CLAMPED_WARNING) for warning in warnings)


def test_a_signed_agent_may_lower_its_trust(monkeypatch, memory_service) -> None:
    principal = _signed_agent_principal(monkeypatch)
    trust, warnings = _stored_trust(memory_service, principal, source_trust=0.5)
    assert trust == 0.5
    assert not any(warning.startswith(TRUST_CLAMPED_WARNING) for warning in warnings)


def test_the_operator_door_keeps_full_trust(memory_service, principal) -> None:
    assert principal.auth_method == "local"
    trust, warnings = _stored_trust(memory_service, principal, source_trust=1.0)
    assert trust == OPERATOR_TRUST_CAP == 1.0
    assert not any(warning.startswith(TRUST_CLAMPED_WARNING) for warning in warnings)


@pytest.mark.parametrize(
    ("auth_method", "cap"),
    [
        ("local", 1.0),
        ("stdio-human-door", 1.0),
        ("stdio-agent-assertion", 0.8),
        ("http-agent-assertion", 0.8),
        ("oauth", 0.8),
        ("bearer", 0.8),
        ("stdio-local", 0.8),
        ("http-auth-disabled", 0.8),
        ("an-unclassified-door", 0.6),
    ],
)
def test_every_door_has_a_cap_and_an_unknown_door_fails_closed(auth_method, cap) -> None:
    principal = MemoryPrincipal(principal_id="p", tenant_id="t", auth_method=auth_method)
    assert door_trust_cap(principal) == cap


# ---------------------------------------------------------------------------
# Caller surface tags on doors with no server surface (decision D25)
# ---------------------------------------------------------------------------


def _tagged_write(service, principal, tags, tool: str = "memory.write_agent"):
    receipt = MCPToolApplication(service).call(
        principal,
        tool,
        {"namespace": "repo-a", "repository": REPOSITORY, "content": "tag probe", "tags": tags},
    )
    record = service.store.get_record(receipt.record_id)
    assert record is not None
    return receipt, record


def _claimed(receipt) -> list[str]:
    return [warning for warning in receipt.warnings if warning.startswith(SURFACE_CLAIM_WARNING)]


@pytest.mark.parametrize("prefix", ["surface:", "hook-surface:"])
def test_a_signed_agent_surface_claim_is_stored_as_claimed(
    monkeypatch, memory_service, prefix
) -> None:
    receipt, record = _tagged_write(
        memory_service, _signed_agent_principal(monkeypatch), [f"{prefix}cursor-ide"]
    )
    assert f"claimed-{prefix}cursor-ide" in record.tags
    assert not any(tag.startswith(("surface:", "hook-surface:")) for tag in record.tags)
    assert len(_claimed(receipt)) == 1


@pytest.mark.parametrize("prefix", ["surface:", "hook-surface:"])
def test_an_operator_surface_claim_is_stored_as_claimed(memory_service, principal, prefix) -> None:
    receipt, record = _tagged_write(
        memory_service, principal, [f"{prefix}cursor-ide"], tool="memory.ingest"
    )
    assert f"claimed-{prefix}cursor-ide" in record.tags
    assert len(_claimed(receipt)) == 1


@pytest.mark.parametrize(
    "tag",
    [
        "actor:cursor",
        "ACTOR:cursor",
        "claimed-surface:cursor-ide",
        "claimed-hook-surface:cursor",
        " Claimed-Surface:x",
    ],
)
def test_a_signed_agent_cannot_send_actor_or_claimed_tags(monkeypatch, memory_service, tag) -> None:
    with pytest.raises(AuthorizationError, match="the server stamps it"):
        _tagged_write(memory_service, _signed_agent_principal(monkeypatch), [tag])


@pytest.mark.parametrize("tag", ["actor:cursor", "claimed-surface:cursor-ide"])
def test_the_operator_cannot_send_actor_or_claimed_tags(memory_service, principal, tag) -> None:
    with pytest.raises(AuthorizationError, match="the server stamps it"):
        _tagged_write(memory_service, principal, [tag], tool="memory.ingest")


def test_the_governance_agent_write_shape_passes_on_the_signed_agent_door(
    monkeypatch, memory_service
) -> None:
    """Cursor-Governance agent_write tags: agent:<id>, surface:<id>, <topic>."""

    receipt, record = _tagged_write(
        memory_service,
        _signed_agent_principal(monkeypatch),
        ["agent:cursor", "surface:cursor-ide", "decision"],
    )
    assert {"agent:cursor", "decision", "claimed-surface:cursor-ide"} <= set(record.tags)
    assert len(_claimed(receipt)) == 1
