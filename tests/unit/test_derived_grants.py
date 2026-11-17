"""`@l9-repositories` expands from the verified corpus projection at grant load (ADR-107)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from l9_graphite_memory import repository_corpus
from l9_graphite_memory.authz.derived_grants import (
    L9_REPOSITORIES_TOKEN,
    expand_namespace_grants,
)
from l9_graphite_memory.authz.oauth import OAuthSubjectGrant, subject_grants_from_config
from l9_graphite_memory.authz.policy import NamespacePolicy
from l9_graphite_memory.authz.remote_agent import SignedAgentAuthenticator
from l9_graphite_memory.authz.signed_assertion import AgentDoorGrant, agent_grant_from_config
from l9_graphite_memory.config import MemorySettings, TokenPrincipalConfig
from l9_graphite_memory.contracts import AuthorizationAction, MemoryPrincipal
from l9_graphite_memory.errors import AuthenticationError, ConfigurationError
from l9_graphite_memory.repository_corpus import RepositoryCorpus, load_repository_corpus

TOKEN = L9_REPOSITORIES_TOKEN


def _corpus(*members: tuple[str, str]) -> Callable[[], RepositoryCorpus]:
    """A loader returning a corpus of (id, lifecycle) members with the real binding rules."""

    document = {
        "schema": "l9.projection.memory-repository-corpus/v1",
        "artifact_id": "l9.projection/memory-repository-corpus@1",
        "canonical": False,
        "authority": {"authority_class": "derived"},
        "projection": {
            "view_ref": "l9.repository-view/memory-namespace-l9@1",
            "source_repository": "Quantum-L9/.github",
            "source_revision": "c" * 40,
        },
        "namespace": {"logical": "l9"},
        "repositories": [
            {
                "id": member_id,
                "coordinate": {
                    "provider": "github",
                    "organization": "Quantum-L9",
                    "repository": member_id,
                },
                "lifecycle": lifecycle,
                "class_ref": "l9.repository-class/l9@1",
            }
            for member_id, lifecycle in members
        ],
    }
    binding = {
        "schema": "l9.memory.repository-corpus-binding/v1",
        "upstream": {
            "owner": "Quantum-L9/.github",
            "repository_view": {"ref": "l9.repository-view/memory-namespace-l9@1"},
        },
        "repository_class": {"required_ref": "l9.repository-class/l9@1"},
        "namespace_binding": {
            "logical": {"expected": "l9"},
            "runtime": {"namespace": "project-group/l9"},
            "repository_aliases": {"l9-pr-repair": "pr-repair"},
        },
    }
    corpus = RepositoryCorpus.from_documents(document, binding)
    return lambda: corpus


MIXED = _corpus(("alpha", "current"), ("l9-pr-repair", "current"), ("golden-repo", "retired"))


# --- the shared expansion ----------------------------------------------------


def test_write_scope_excludes_non_current_members() -> None:
    assert expand_namespace_grants((TOKEN,), scope="write", corpus_loader=MIXED) == (
        "alpha",
        "pr-repair",
    )


def test_read_scope_includes_every_lifecycle() -> None:
    assert expand_namespace_grants((TOKEN,), scope="read", corpus_loader=MIXED) == (
        "alpha",
        "golden-repo",
        "pr-repair",
    )


def test_alias_namespace_is_granted_not_the_registry_id() -> None:
    expanded = expand_namespace_grants((TOKEN,), scope="write", corpus_loader=MIXED)
    assert "pr-repair" in expanded
    assert "l9-pr-repair" not in expanded


def test_explicit_entries_are_preserved_in_place_and_deduplicated() -> None:
    expanded = expand_namespace_grants(
        ("extra-ns", TOKEN, "alpha", "tenant-*"), scope="write", corpus_loader=MIXED
    )
    assert expanded == ("extra-ns", "alpha", "pr-repair", "tenant-*")


def test_a_grant_without_the_token_never_loads_the_projection() -> None:
    def broken() -> RepositoryCorpus:
        raise AssertionError("projection must not be read")

    assert expand_namespace_grants(("a", "b"), scope="write", corpus_loader=broken) == ("a", "b")


def test_unknown_token_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="unknown derived namespace token"):
        expand_namespace_grants(("@l9-everything",), scope="read", corpus_loader=MIXED)


def test_unusable_projection_fails_closed() -> None:
    def broken() -> RepositoryCorpus:
        raise repository_corpus.RepositoryCorpusError("repository corpus digest mismatch")

    with pytest.raises(ConfigurationError, match="cannot be expanded"):
        expand_namespace_grants((TOKEN,), scope="write", corpus_loader=broken)


def test_an_empty_expansion_is_refused_never_an_empty_grant() -> None:
    retired_only = _corpus(("golden-repo", "retired"))
    with pytest.raises(ConfigurationError, match="never loads as an empty set"):
        expand_namespace_grants((TOKEN,), scope="write", corpus_loader=retired_only)


# --- the packaged projection ---------------------------------------------------


def _packaged_resource_bytes(
    monkeypatch: pytest.MonkeyPatch, transform: Callable[[str, bytes], bytes | None]
) -> None:
    original = repository_corpus._resource_bytes

    def patched(name: str) -> bytes:
        replaced = transform(name, original(name))
        if replaced is None:
            raise repository_corpus.RepositoryCorpusError(
                f"required repository corpus resource is missing: {name}"
            )
        return replaced

    monkeypatch.setattr(repository_corpus, "_resource_bytes", patched)


def test_tampered_packaged_projection_stops_grant_load(monkeypatch: pytest.MonkeyPatch) -> None:
    _packaged_resource_bytes(
        monkeypatch,
        lambda name, raw: (
            raw.replace(b"id: seo-bot", b"id: seo-bot-x") if name.endswith("corpus.yaml") else raw
        ),
    )
    with pytest.raises(ValidationError, match="digest mismatch"):
        OAuthSubjectGrant(write_namespaces=(TOKEN,))


def test_missing_packaged_receipt_stops_grant_load(monkeypatch: pytest.MonkeyPatch) -> None:
    _packaged_resource_bytes(
        monkeypatch, lambda name, raw: None if name.endswith("receipt.yaml") else raw
    )
    with pytest.raises(ValidationError, match="missing"):
        OAuthSubjectGrant(write_namespaces=(TOKEN,))


def test_stale_receipt_stops_grant_load(monkeypatch: pytest.MonkeyPatch) -> None:
    current = load_repository_corpus().source_revision
    _packaged_resource_bytes(
        monkeypatch,
        lambda name, raw: (
            raw.replace(current.encode(), b"d" * 40) if name.endswith("receipt.yaml") else raw
        ),
    )
    with pytest.raises(ValidationError, match="source revision"):
        OAuthSubjectGrant(read_namespaces=(TOKEN,))


# --- every principal type ------------------------------------------------------

POLICY = NamespacePolicy()


def _allowed(principal: MemoryPrincipal, action: AuthorizationAction, namespace: str) -> bool:
    return POLICY.evaluate(principal, action, namespace).allowed


def test_oauth_subject_holding_the_token_is_admitted_to_seo_bot() -> None:
    grants = subject_grants_from_config(
        {"user|writer": {"read_namespaces": [TOKEN], "write_namespaces": [TOKEN, "extra-ns"]}}
    )
    grant = grants["user|writer"]
    principal = MemoryPrincipal(
        principal_id="user|writer",
        tenant_id="l9",
        read_namespaces=grant.read_namespaces,
        write_namespaces=grant.write_namespaces,
        auth_method="oauth",
    )
    assert _allowed(principal, AuthorizationAction.WRITE, "seo-bot")
    assert _allowed(principal, AuthorizationAction.WRITE, "pr-repair")
    assert _allowed(principal, AuthorizationAction.WRITE, "extra-ns")
    # Not an org-registry member in this projection: still refused.
    assert not _allowed(principal, AuthorizationAction.WRITE, "ib-odoo-19")
    assert not _allowed(principal, AuthorizationAction.WRITE, TOKEN)


def test_oauth_unknown_token_stops_startup() -> None:
    with pytest.raises(ConfigurationError, match="unknown derived namespace token"):
        subject_grants_from_config({"user|writer": {"write_namespaces": ["@everything"]}})


def test_signed_agent_grant_expands() -> None:
    grant = agent_grant_from_config("claude-code", {"write_namespaces": [TOKEN]})
    assert "seo-bot" in grant.write_namespaces
    assert TOKEN not in grant.write_namespaces


def test_signed_agent_unknown_token_is_refused() -> None:
    with pytest.raises(AuthenticationError, match="unknown derived namespace token"):
        agent_grant_from_config("claude-code", {"write_namespaces": ["@nope"]})


def test_remote_signed_agent_door_expands_at_startup() -> None:
    door = SignedAgentAuthenticator(
        MemorySettings(),
        signing_keys={"claude-code": "k" * 32},
        grants={"claude-code": {"write_namespaces": [TOKEN]}},
    )
    assert "seo-bot" in door._grants["claude-code"].write_namespaces


def test_bearer_token_principal_expands_including_maintain() -> None:
    config = TokenPrincipalConfig(
        principal_id="ci",
        tenant_id="l9",
        write_namespaces=(TOKEN,),
        maintain_namespaces=(TOKEN,),
    )
    assert "seo-bot" in config.write_namespaces
    assert "seo-bot" in config.maintain_namespaces


def test_local_operator_settings_expand() -> None:
    settings = MemorySettings(local_write_namespaces=(TOKEN, "scratch"))
    assert "seo-bot" in settings.local_write_namespaces
    assert settings.local_write_namespaces[-1] == "scratch"


def test_existing_grants_without_the_token_are_unchanged() -> None:
    grant = AgentDoorGrant(write_namespaces=("repo-a", "repo-*"))
    assert grant.write_namespaces == ("repo-a", "repo-*")


def test_packaged_write_expansion_holds_only_current_members() -> None:
    corpus = load_repository_corpus()
    expanded = set(OAuthSubjectGrant(write_namespaces=(TOKEN,)).write_namespaces)
    assert expanded == {member.namespace for member in corpus.current_members()}
