"""The group registry mirrors are generated from the corpus projection plus extras (ADR-107)."""

from __future__ import annotations

import functools
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from l9_graphite_memory.repository_corpus import load_repository_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPO_ROOT / "tools" / "authority" / "generate_group_registry.py"


@functools.cache
def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("group_registry_generator", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _extras() -> dict[str, Any]:
    loaded = yaml.safe_load((REPO_ROOT / "config" / "group_registry_extras.yaml").read_text())
    assert isinstance(loaded, dict)
    return loaded


def test_both_mirrors_equal_the_generated_bytes() -> None:
    generator = _generator()
    expected = generator.render(load_repository_corpus(), _extras())
    for mirror in generator.MIRRORS:
        assert mirror.read_bytes() == expected, f"{mirror} is stale; run the generator"


def test_check_mode_reports_current() -> None:
    assert _generator().main(["--check"]) == 0


def test_every_projected_member_has_an_exact_remote_entry_under_its_namespace() -> None:
    corpus = load_repository_corpus()
    repos = _generator().build(corpus, _extras())["repos"]
    for member in corpus.members:
        if member.lifecycle == "retired":
            assert member.namespace not in repos
            continue
        entry = repos[member.namespace]
        assert entry["github"] == member.coordinate.canonical
        assert f"*/{member.coordinate.canonical}" in entry["remote_patterns"]


def test_aliased_members_register_under_the_alias() -> None:
    repos = _generator().build(load_repository_corpus(), _extras())["repos"]
    assert repos["quantum-l9-github"]["github"] == "Quantum-L9/.github"
    assert repos["pr-repair"]["github"] == "Quantum-L9/l9-pr-repair"
    assert "dot-github" not in repos
    assert "l9-pr-repair" not in repos


def test_extras_cannot_override_a_projected_coordinate() -> None:
    extras = _extras()
    extras["repos"]["seo-bot"] = {"github": "Somebody/Else"}
    with pytest.raises(_generator().GenerationError, match="comes from the registry"):
        _generator().build(load_repository_corpus(), extras)


def test_an_unprojected_extra_must_name_its_coordinate() -> None:
    extras = _extras()
    extras["repos"]["orphan"] = {"remote_patterns": ["*/x/orphan"]}
    with pytest.raises(_generator().GenerationError, match="must name `github`"):
        _generator().build(load_repository_corpus(), extras)


def test_unknown_extras_keys_are_refused() -> None:
    extras = _extras()
    extras["repos"]["seo-bot"] = {"write_namespaces": ["*"]}
    with pytest.raises(_generator().GenerationError, match="unknown keys"):
        _generator().build(load_repository_corpus(), extras)


def test_hand_written_hints_survive_generation() -> None:
    repos = _generator().build(load_repository_corpus(), _extras())["repos"]
    assert "GlobalCommands" in repos["cursor-governance"]["path_hints"]
    assert repos["cognitive-engine-graphs"]["path_hints"][-1] == "CEG"
    assert repos["ib-odoo-19"]["github"] == "cryptoxdog/IB-Odoo_19"
