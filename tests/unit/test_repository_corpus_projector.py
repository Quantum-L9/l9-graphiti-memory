"""The repository-corpus projector against a committed fixture registry (ADR-096, ADR-107)."""

from __future__ import annotations

import functools
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from l9_graphite_memory.repository_corpus import (
    RepositoryCorpus,
    RepositoryCorpusError,
    namespace_alias_digest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTOR = REPO_ROOT / "tools" / "authority" / "project_l9_repository_corpus.py"
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "repository_registry"
BINDING = REPO_ROOT / "src" / "l9_graphite_memory" / "resources" / "repository_corpus_binding.yaml"
REVISION = "b" * 40


@functools.cache
def _projector() -> ModuleType:
    spec = importlib.util.spec_from_file_location("corpus_projector", PROJECTOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _project(
    *,
    registry: dict[str, Any] | None = None,
    aliases: dict[str, str] | None = None,
) -> dict[str, Any]:
    projector = _projector()
    binding_aliases = projector.namespace_aliases(_load(BINDING))
    return projector.project(
        registry=registry or _load(FIXTURE_ROOT / "semantics" / "repository_registry.yaml"),
        classes=_load(FIXTURE_ROOT / "semantics" / "repository_classes.yaml"),
        source_revision=REVISION,
        registry_digest="sha256:" + "1" * 64,
        classes_digest="sha256:" + "2" * 64,
        aliases=binding_aliases if aliases is None else aliases,
    )


def test_projection_applies_the_memory_owned_alias_table() -> None:
    corpus = _project()
    namespaces = {item["id"]: item["namespace"] for item in corpus["repositories"]}
    # Operator decision 2026-11-20: Quantum-L9/.github writes under its registry
    # id; quantum-l9-github is a read-only legacy namespace, not an alias.
    assert namespaces["dot-github"] == "dot-github"
    assert namespaces["l9-pr-repair"] == "pr-repair"
    assert namespaces["seo-bot"] == "seo-bot"
    assert namespaces["splitwisely-ai"] == "splitwisely-ai"


def test_projection_keeps_every_lifecycle_and_drops_other_classes() -> None:
    corpus = _project()
    lifecycles = {item["id"]: item["lifecycle"] for item in corpus["repositories"]}
    assert lifecycles["golden-repo"] == "retired"
    assert lifecycles["cognitive-engine-graphs"] == "superseded"
    assert "vendor-fork" not in lifecycles


def test_projection_records_the_alias_table_digest() -> None:
    corpus = _project()
    aliases = _projector().namespace_aliases(_load(BINDING))
    assert corpus["projection"]["namespace_aliases"]["digest"] == namespace_alias_digest(aliases)


def test_loader_accepts_the_projected_corpus_and_agrees_on_namespaces() -> None:
    loaded = RepositoryCorpus.from_documents(_project(), _load(BINDING))
    assert "pr-repair" in loaded.namespaces(current_only=True)
    assert "golden-repo" not in loaded.namespaces(current_only=True)
    assert "golden-repo" in loaded.namespaces(current_only=False)


def test_loader_refuses_a_projection_from_another_alias_table() -> None:
    corpus = _project(aliases={"dot-github": "quantum-l9-github"})
    with pytest.raises(RepositoryCorpusError, match="different namespace alias table"):
        RepositoryCorpus.from_documents(corpus, _load(BINDING))


def test_loader_refuses_a_member_namespace_the_alias_table_disagrees_with() -> None:
    corpus = _project()
    corpus["projection"].pop("namespace_aliases")
    for item in corpus["repositories"]:
        if item["id"] == "l9-pr-repair":
            item["namespace"] = "l9-pr-repair"
    with pytest.raises(RepositoryCorpusError, match="alias table resolves it"):
        RepositoryCorpus.from_documents(corpus, _load(BINDING))


def test_alias_target_equal_to_another_registry_id_fails_closed() -> None:
    projector = _projector()
    registry = _load(FIXTURE_ROOT / "semantics" / "repository_registry.yaml")
    registry["repositories"].append(
        {
            "id": "pr-repair",
            "coordinate": {
                "provider": "github",
                "organization": "Quantum-L9",
                "repository": "pr-repair",
            },
            "lifecycle": "current",
            "class_ref": "l9.repository-class/l9@1",
        }
    )
    with pytest.raises(projector.ProjectionError, match="collision"):
        _project(registry=registry)


def test_two_ids_aliased_to_one_namespace_fail_closed() -> None:
    projector = _projector()
    binding = _load(BINDING)
    binding["namespace_binding"]["repository_aliases"] = {"seo-bot": "x", "splitwisely-ai": "x"}
    with pytest.raises(projector.ProjectionError, match="two registry ids"):
        projector.namespace_aliases(binding)


def test_unusable_namespace_fails_closed() -> None:
    projector = _projector()
    with pytest.raises(projector.ProjectionError, match="unusable namespace"):
        _project(aliases={"seo-bot": "main"})


def _run(tmp_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(PROJECTOR),
            "--authority-root",
            str(FIXTURE_ROOT),
            "--binding",
            str(BINDING),
            "--source-revision",
            REVISION,
            "--output",
            "corpus.yaml",
            "--receipt",
            "corpus.receipt.yaml",
            *extra,
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )


def test_check_mode_passes_on_a_fresh_projection_and_fails_when_tampered(tmp_path: Path) -> None:
    assert _run(tmp_path).returncode == 0
    receipt = _load(tmp_path / "corpus.receipt.yaml")
    assert receipt["projection"]["source_revision"] == REVISION
    assert receipt["output"]["digest"].startswith("sha256:")
    assert receipt["projection"]["namespace_aliases"]["digest"].startswith("sha256:")
    assert _run(tmp_path, "--check").returncode == 0
    corpus_path = tmp_path / "corpus.yaml"
    corpus_path.write_text(
        corpus_path.read_text(encoding="utf-8").replace("pr-repair", "l9-pr-repair"),
        encoding="utf-8",
    )
    stale = _run(tmp_path, "--check")
    assert stale.returncode == 1
    assert "stale generated projection" in stale.stderr


def test_a_binding_outside_the_repository_tree_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "binding.yaml"
    outside.write_bytes(BINDING.read_bytes())
    result = _run(tmp_path, "--binding", str(outside))
    assert result.returncode != 0
    assert "outside the repository tree" in result.stderr
    assert not (tmp_path / "corpus.yaml").exists()


def test_a_binding_escaping_the_repository_through_dotdot_is_refused(tmp_path: Path) -> None:
    escaping = REPO_ROOT / "src" / ".." / ".." / "repository_corpus_binding.yaml"
    result = _run(tmp_path, "--binding", str(escaping))
    assert result.returncode != 0
    assert "outside the repository tree" in result.stderr
