"""Namespace for every repository, and the dot-github legacy namespace (operator decisions 2026-11-20).

1. Memory works in every repository a session works in, registered or not.
2. Quantum-L9/.github writes under its registry id ``dot-github``; records already
   written under ``quantum-l9-github`` stay readable and are never rewritten.
3. An unregistered repository's namespace is derived from its origin remote
   ``owner/name`` (lowercased, every other run of characters one ``-``, trimmed),
   must fit ``^[a-z][a-z0-9-]{0,61}$`` and never shadows a registered or forbidden
   namespace. A repository without a remote stays unresolved.

The derivation mirrors Cursor-Governance ``ops/memory/namespace_context.py``.
"""

from __future__ import annotations

import copy
import functools
import hashlib
import importlib.util
import subprocess
from importlib import resources
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.derived_grants import (
    L9_REPOSITORIES_TOKEN,
    expand_namespace_grants,
)
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.group_resolver import (
    METHOD_DERIVED,
    derive_namespace,
    load_registry,
    remote_identity,
    resolve_group,
)
from l9_graphite_memory.repository_corpus import (
    RepositoryCorpus,
    RepositoryCorpusError,
    load_repository_corpus,
)
from l9_graphite_memory.runtime import local_principal_for_resolution, resolve_local_context
from l9_graphite_memory.services import MemoryService

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPO_ROOT / "tools" / "authority" / "generate_group_registry.py"


@pytest.fixture(autouse=True)
def _no_namespace_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("L9_MEMORY_NAMESPACE", raising=False)
    monkeypatch.delenv("GRAPHITI_GROUP_ID", raising=False)


def _checkout(path: Path, remote: str | None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    if remote is not None:
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
    return path


def _resource(name: str) -> bytes:
    return resources.files("l9_graphite_memory").joinpath("resources").joinpath(name).read_bytes()


# ---------------------------------------------------------------------------
# Derivation rule (decision 3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identity", "expected"),
    [
        ("acme/My_Repo", "acme-my-repo"),
        ("Quantum-L9/Cognitive.Engine.Graphs", "quantum-l9-cognitive-engine-graphs"),
        ("someone/.github", "someone-github"),
        ("a__b/--c..d--", "a-b-c-d"),
        ("Owner/Name", "owner-name"),
    ],
)
def test_derivation_lowercases_and_collapses_runs(identity: str, expected: str) -> None:
    assert derive_namespace(identity) == expected


@pytest.mark.parametrize(
    "identity",
    [
        None,
        "",
        "no-slash",
        "123/repo",  # must start with a letter
        "_/_",  # nothing left
        "a/" + "b" * 62,  # 64 characters: over the grammar's 62
    ],
)
def test_derivation_outside_the_store_grammar_is_none(identity: str | None) -> None:
    assert derive_namespace(identity) is None


@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/acme/My_Repo",
        "https://github.com/acme/My_Repo.git",
        "https://github.com/acme/My_Repo/",
        "git@github.com:acme/My_Repo.git",
        "ssh://git@github.com/acme/My_Repo.git",
        "http://local_proxy@127.0.0.1:8080/git/acme/My_Repo",
    ],
)
def test_remote_identity_reads_owner_and_name_from_every_remote_form(remote: str) -> None:
    assert remote_identity(remote) == "acme/My_Repo"


def test_unregistered_repository_with_a_remote_gets_its_derived_namespace(
    tmp_path: Path,
) -> None:
    settings = MemorySettings()
    checkout = _checkout(tmp_path / "work", "https://github.com/acme/My_Repo.git")
    result = resolve_group(checkout, settings=settings)
    assert result.group_id == "acme-my-repo"
    assert result.method == METHOD_DERIVED == "derived_from_remote"
    assert result.readonly is False
    assert result.legacy_group_ids == ()
    assert result.warning is not None and "acme/My_Repo" in result.warning

    # Memory works there: the unconfigured local principal may write it.
    principal = local_principal_for_resolution(settings, result)
    assert principal.write_namespaces == ("acme-my-repo",)
    assert principal.is_admin is False


def test_registered_repository_beats_derivation(tmp_path: Path) -> None:
    # Quantum-L9/l9-ci-core would derive "quantum-l9-l9-ci-core"; the registry wins.
    checkout = _checkout(tmp_path / "ci", "https://github.com/Quantum-L9/l9-ci-core.git")
    result = resolve_group(checkout, settings=MemorySettings())
    assert result.group_id == "l9-ci-core"
    assert result.method == "registry"


def _write(namespace: str, content: str) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=namespace, content=content, provenance=Provenance(source="test")
    )


def _without_registration(tmp_path: Path, slug: str) -> MemorySettings:
    """Settings whose registry is the packaged one before ``slug`` was registered."""

    registry = load_registry(MemorySettings())
    registry["repos"] = {key: value for key, value in registry["repos"].items() if key != slug}
    path = tmp_path / "registry-before.yaml"
    path.write_text(yaml.safe_dump(registry), encoding="utf-8")
    return MemorySettings(registry_path=path)


def test_registration_keeps_the_former_derived_namespace_readable(tmp_path: Path) -> None:
    """A checkout keeps reading what it wrote before its repository was registered."""

    checkout = _checkout(tmp_path / "work", "https://github.com/Quantum-L9/l9-ci-core.git")

    before_settings = _without_registration(tmp_path, "l9-ci-core")
    before = resolve_group(checkout, settings=before_settings)
    assert before.method == METHOD_DERIVED
    assert before.group_id == "quantum-l9-l9-ci-core"

    after = resolve_group(checkout, settings=MemorySettings())
    assert after.method == "registry"
    assert after.group_id == "l9-ci-core"
    assert after.legacy_group_ids == (before.group_id,)

    principal = local_principal_for_resolution(MemorySettings(), after)
    assert before.group_id in principal.read_namespaces
    assert principal.write_namespaces == ("l9-ci-core",)
    assert before.group_id not in principal.promote_namespaces
    assert before.group_id not in principal.maintain_namespaces


def test_a_search_after_registration_finds_the_record_written_before_it(tmp_path: Path) -> None:
    """The same checkout and store: write unregistered, register, search, then try to write back."""

    checkout = _checkout(tmp_path / "work", "https://github.com/Quantum-L9/l9-ci-core.git")
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()

    resolution, principal = resolve_local_context(
        _without_registration(tmp_path, "l9-ci-core"), cwd=checkout
    )
    former = resolution.group_id
    assert former == "quantum-l9-l9-ci-core"
    written = service.write(principal, _write(former, "widget alpha decision"))
    assert written.status == WriteStatus.ADMITTED

    resolution, principal = resolve_local_context(MemorySettings(), cwd=checkout)
    assert resolution.group_id == "l9-ci-core"
    # No namespace is named: the principal's own read scope decides, as in `l9-memory search`.
    found = service.search(principal, MemorySearchRequest(query="widget alpha"))
    assert [hit.record.record_id for hit in found.hits] == [written.record_id]

    refused = service.write(principal, _write(former, "a late write"))
    assert refused.status == WriteStatus.REJECTED
    assert refused.record_id is None


def test_a_registered_repository_lists_no_reserved_or_repeated_legacy_namespace(
    tmp_path: Path,
) -> None:
    # Quantum-L9/.github derives the legacy namespace dot-github already declares: listed once.
    dot_github = resolve_group(
        _checkout(tmp_path / ".github", "https://github.com/Quantum-L9/.github"),
        settings=MemorySettings(),
    )
    assert dot_github.legacy_group_ids == ("quantum-l9-github",)

    registry = load_registry(MemorySettings())
    registry["repos"]["squatter"] = {
        "github": "l9/state",
        "remote_patterns": ["*/l9/state.git"],
        "path_hints": [],
    }
    path = tmp_path / "registry.yaml"
    path.write_text(yaml.safe_dump(registry), encoding="utf-8")
    # "l9/state" derives "l9-state", another repository's registered namespace.
    squatter = resolve_group(
        _checkout(tmp_path / "work", "https://example.com/l9/state.git"),
        settings=MemorySettings(registry_path=path),
    )
    assert squatter.group_id == "squatter"
    assert squatter.legacy_group_ids == ()


def test_explicit_namespace_beats_derivation(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "work", "https://github.com/acme/My_Repo.git")
    result = resolve_group(checkout, explicit="repo-a", settings=MemorySettings())
    assert result.group_id == "repo-a"
    assert result.method == "explicit"


@pytest.mark.parametrize(
    ("remote", "shadowed"),
    [
        # Would derive a registered slug.
        ("https://example.com/l9/state.git", "l9-state"),
        # Would derive dot-github's legacy namespace.
        ("https://github.com/Quantum-L9/github.git", "quantum-l9-github"),
        # Would derive the shared workspace namespace.
        ("https://example.com/l9/workspace.git", "l9-workspace"),
        # Would derive a forbidden namespace.
        ("https://example.com/-/main.git", "main"),
        ("https://example.com/-/default", "default"),
    ],
)
def test_derivation_never_shadows_a_registered_or_forbidden_namespace(
    tmp_path: Path, remote: str, shadowed: str
) -> None:
    identity = remote_identity(remote)
    assert derive_namespace(identity) == shadowed
    result = resolve_group(_checkout(tmp_path / "work", remote), settings=MemorySettings())
    assert result.method != METHOD_DERIVED
    assert result.readonly is True
    principal = local_principal_for_resolution(MemorySettings(), result)
    assert shadowed not in principal.write_namespaces


def test_repository_without_a_remote_stays_unresolved(tmp_path: Path) -> None:
    settings = MemorySettings()
    result = resolve_group(_checkout(tmp_path / "acme-my-repo", None), settings=settings)
    assert result.method == "fallback_readonly"
    assert result.readonly is True
    assert result.group_id == settings.workspace_namespace
    assert local_principal_for_resolution(settings, result).write_namespaces == ()


def test_a_remote_without_owner_and_name_stays_unresolved(tmp_path: Path) -> None:
    result = resolve_group(
        _checkout(tmp_path / "work", "file:///srv/repo.git"), settings=MemorySettings()
    )
    # "srv/repo" is the trailing owner/name; it derives and is writable.
    assert result.group_id == "srv-repo"
    bare = resolve_group(_checkout(tmp_path / "bare", "repo"), settings=MemorySettings())
    assert bare.method == "fallback_readonly"
    assert bare.readonly is True


# ---------------------------------------------------------------------------
# dot-github and its legacy namespace (decision 2)
# ---------------------------------------------------------------------------


def test_dot_github_resolves_to_its_registry_id_with_the_legacy_namespace(
    tmp_path: Path,
) -> None:
    settings = MemorySettings()
    checkout = _checkout(tmp_path / ".github", "git@github.com:Quantum-L9/.github.git")
    result = resolve_group(checkout, settings=settings)
    assert result.group_id == "dot-github"
    assert result.method == "registry"
    assert result.legacy_group_ids == ("quantum-l9-github",)

    principal = local_principal_for_resolution(settings, result)
    assert "quantum-l9-github" in principal.read_namespaces
    assert principal.write_namespaces == ("dot-github",)
    assert "quantum-l9-github" not in principal.promote_namespaces
    assert "quantum-l9-github" not in principal.maintain_namespaces


def test_registry_carries_dot_github_and_no_quantum_l9_github_entry() -> None:
    repos = load_registry(MemorySettings())["repos"]
    assert repos["dot-github"]["github"] == "Quantum-L9/.github"
    assert repos["dot-github"]["legacy_namespaces"] == ["quantum-l9-github"]
    assert "quantum-l9-github" not in repos
    # Only dot-github carries a legacy namespace.
    carriers = sorted(slug for slug, entry in repos.items() if entry.get("legacy_namespaces"))
    assert carriers == ["dot-github"]


def test_corpus_reads_the_legacy_namespace_and_never_writes_it() -> None:
    corpus = load_repository_corpus()
    member = corpus.resolve("Quantum-L9/.github")
    assert member is not None
    assert member.id == "dot-github"
    assert member.namespace == "dot-github"
    assert member.legacy_namespaces == ("quantum-l9-github",)
    assert "quantum-l9-github" in corpus.namespaces(current_only=False)
    assert "quantum-l9-github" not in corpus.namespaces(current_only=True)
    assert "dot-github" in corpus.namespaces(current_only=True)


def test_l9_repositories_token_reads_the_legacy_namespace_and_never_writes_it() -> None:
    read = expand_namespace_grants((L9_REPOSITORIES_TOKEN,), scope="read")
    write = expand_namespace_grants((L9_REPOSITORIES_TOKEN,), scope="write")
    assert "dot-github" in read and "dot-github" in write
    assert "quantum-l9-github" in read
    assert "quantum-l9-github" not in write


def _binding() -> dict[str, Any]:
    loaded = yaml.safe_load(_resource("repository_corpus_binding.yaml"))
    assert isinstance(loaded, dict)
    return loaded


def _corpus_document() -> dict[str, Any]:
    loaded = yaml.safe_load(_resource("repository_corpus.yaml"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ({"dot-github": ["seo-bot"]}, "collides"),  # another member's namespace
        ({"dot-github": ["pr-repair"]}, "collides"),  # an aliased namespace
        ({"dot-github": ["l9-pr-repair"]}, "collides"),  # another member's registry id
        ({"no-such-repo": ["old-name"]}, "outside the corpus"),
        ({"dot-github": ["x"], "seo-bot": ["x"]}, "claimed twice"),
        ({"dot-github": ["main"]}, "unusable"),
        ({"dot-github": []}, "non-empty list"),
    ],
)
def test_loader_refuses_an_unsafe_legacy_namespace(table: dict[str, Any], message: str) -> None:
    binding = _binding()
    binding["namespace_binding"]["repository_legacy_namespaces"] = table
    with pytest.raises(RepositoryCorpusError, match=message):
        RepositoryCorpus.from_documents(_corpus_document(), binding)


@functools.cache
def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("group_registry_generator_d", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generator_refuses_a_legacy_namespace_that_is_registered() -> None:
    generator = _generator()
    extras = yaml.safe_load((REPO_ROOT / "config" / "group_registry_extras.yaml").read_text())
    clashing = copy.deepcopy(extras)
    # An unprojected extras entry that takes dot-github's legacy namespace.
    clashing["repos"]["quantum-l9-github"] = {
        "github": "Somebody/legacy-squatter",
        "remote_patterns": ["*/Somebody/legacy-squatter"],
    }
    with pytest.raises(generator.GenerationError, match="registered or forbidden"):
        generator.build(load_repository_corpus(), clashing)


# ---------------------------------------------------------------------------
# Regenerated corpus (current Quantum-L9/.github main)
# ---------------------------------------------------------------------------


def test_regenerated_corpus_verifies_against_its_receipt() -> None:
    corpus_bytes = _resource("repository_corpus.yaml")
    receipt = yaml.safe_load(_resource("repository_corpus.receipt.yaml"))
    digest = f"sha256:{hashlib.sha256(corpus_bytes).hexdigest()}"
    assert receipt["output"]["digest"] == digest
    corpus = load_repository_corpus()  # verifies the receipt and the binding
    assert receipt["projection"]["source_revision"] == corpus.source_revision


@pytest.mark.parametrize(
    ("member_id", "github"),
    [
        ("cognitive-engine-graphs", "Quantum-L9/Cognitive.Engine.Graphs"),
        ("enrichment-inference-engine", "Quantum-L9/Enrichment.Inference.Engine"),
        ("dot-github", "Quantum-L9/.github"),
    ],
)
def test_l9_repositories_token_includes_newly_projected_members(
    member_id: str, github: str
) -> None:
    corpus = load_repository_corpus()
    member = corpus.resolve(member_id)
    assert member is not None and member.current
    assert member.coordinate.canonical == github
    assert member.namespace in expand_namespace_grants((L9_REPOSITORIES_TOKEN,), scope="write")
    assert load_registry(MemorySettings())["repos"][member.namespace]["github"] == github
