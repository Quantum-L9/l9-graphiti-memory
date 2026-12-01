"""The group registry mirrors are generated from the corpus projection plus extras (ADR-107)."""

from __future__ import annotations

import dataclasses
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
    assert repos["pr-repair"]["github"] == "Quantum-L9/l9-pr-repair"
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


def _with_retired(namespace: str, github: str) -> Any:
    """The committed corpus with *namespace* as a retired member at *github*."""

    corpus = load_repository_corpus()
    template = corpus.members[0]
    owner, name = github.split("/", 1)
    retired = dataclasses.replace(
        template,
        id=namespace,
        namespace=namespace,
        lifecycle="retired",
        coordinate=dataclasses.replace(template.coordinate, organization=owner, repository=name),
    )
    others = tuple(member for member in corpus.members if member.namespace != namespace)
    return dataclasses.replace(corpus, members=(*others, retired))


def test_a_retired_member_with_a_full_extras_entry_is_not_reregistered() -> None:
    extras = _extras()
    # ib-odoo-19 is not projected, so its extras entry is a full one (`github`
    # and remote patterns); a retirement must still drop it.
    entry = extras["repos"]["ib-odoo-19"]
    assert entry["github"] and entry["remote_patterns"]
    corpus = _with_retired("ib-odoo-19", entry["github"])
    repos = _generator().build(corpus, extras)["repos"]
    assert "ib-odoo-19" not in repos


def test_a_retired_member_with_hints_only_is_dropped_without_failing() -> None:
    extras = _extras()
    assert "github" not in extras["repos"]["cursor-governance"]
    corpus = _with_retired("cursor-governance", "Quantum-L9/Cursor-Governance")
    repos = _generator().build(corpus, extras)["repos"]
    assert "cursor-governance" not in repos
    assert "seo-bot" in repos


def test_the_refresh_job_regenerates_detects_and_stages_both_mirrors() -> None:
    """The mirror header carries the corpus source_revision, so every automated
    corpus refresh must regenerate and commit the mirrors with it."""

    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "l9-repository-corpus-projection.yml").read_text()
    )
    steps = workflow["jobs"]["refresh"]["steps"]
    runs = [str(step.get("run", "")) for step in steps]
    generate = next(
        index
        for index, run in enumerate(runs)
        if "generate_group_registry.py" in run and "--check" not in run
    )
    detect = next(index for index, step in enumerate(steps) if step.get("id") == "diff")
    stage = next(index for index, step in enumerate(steps) if step.get("id") == "branch")
    corpus = next(
        index for index, run in enumerate(runs) if "project_l9_repository_corpus.py" in run
    )
    assert corpus < generate < detect < stage
    for mirror in _generator().MIRRORS:
        relative = mirror.relative_to(REPO_ROOT).as_posix()
        assert relative in runs[detect], f"refresh change detection ignores {relative}"
        assert relative in runs[stage], f"refresh does not stage {relative}"


def test_the_refresh_pull_request_is_opened_with_a_scoped_app_token() -> None:
    """GITHUB_TOKEN may not create pull requests here (enterprise policy), so the
    projection PR is opened with the governance App's installation token: the
    action is pinned by full commit SHA, the token carries only contents and
    pull-requests write, and missing App credentials fail with a named error."""

    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "l9-repository-corpus-projection.yml").read_text()
    )
    job = workflow["jobs"]["refresh"]
    steps = job["steps"]
    ids = [step.get("id") for step in steps]
    mint = steps[ids.index("app-token")]
    action, _, ref = mint["uses"].partition("@")
    assert action == "actions/create-github-app-token"
    assert len(ref) == 40 and all(char in "0123456789abcdef" for char in ref)
    inputs = mint["with"]
    assert inputs["app-id"] == "${{ vars.GOVERNANCE_APP_ID }}"
    assert inputs["private-key"] == "${{ secrets.GOVERNANCE_APP_PRIVATE_KEY }}"
    permissions = {key: value for key, value in inputs.items() if key.startswith("permission-")}
    assert permissions == {"permission-contents": "write", "permission-pull-requests": "write"}
    assert "owner" not in inputs and "repositories" not in inputs  # this repository only
    assert inputs.get("skip-token-revoke") in (None, False, "false")

    names = [step.get("name") for step in steps]
    guard = names.index("Require the governance App credentials")
    opener = names.index("Open projection pull request")
    assert guard < ids.index("app-token") < opener
    assert "GOVERNANCE_APP_PRIVATE_KEY" in str(steps[guard]["env"])
    assert steps[opener]["env"]["GH_TOKEN"] == "${{ steps.app-token.outputs.token }}"
    assert "github.token" not in yaml.safe_dump(steps[opener])
    assert job["permissions"] == {"contents": "write"}
