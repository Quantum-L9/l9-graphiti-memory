# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_governance.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-15

"""The release approval is removable only while every autonomy condition holds (WP7).

``scripts/check_release_governance.py`` evaluates six conditions against the real
workflows and ``.github/release-governance.json``. These tests prove each holds
on this tree, and that breaking any one of them (on a copy) makes the checker
fail it, including refusing a declared release environment without reviewers.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_release_governance", ROOT / "scripts" / "check_release_governance.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve their module through sys.modules while the class is built.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cg = _load()


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the workflows, the binding script and the governance file to break."""
    (tmp_path / ".github").mkdir()
    shutil.copytree(ROOT / ".github" / "workflows", tmp_path / ".github" / "workflows")
    shutil.copy(ROOT / ".github" / "release-governance.json", tmp_path / ".github")
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "require_release_tag_on_main.sh", tmp_path / "scripts")
    monkeypatch.setattr(cg, "WORKFLOWS", tmp_path / ".github" / "workflows")
    monkeypatch.setattr(
        cg, "BINDING_SCRIPT", tmp_path / "scripts" / "require_release_tag_on_main.sh"
    )
    return tmp_path


def _edit_workflow(root: Path, name: str, edit: Any) -> None:
    path = root / ".github" / "workflows" / name
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    edit(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _edit_config(root: Path, edit: Any) -> None:
    path = root / ".github" / "release-governance.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    edit(document)
    path.write_text(json.dumps(document), encoding="utf-8")


def _failing(root: Path) -> set[str]:
    conditions, approval = cg.evaluate(root)
    return {c.name for c in [*conditions, approval] if not c.holds}


def test_every_condition_holds_on_this_tree() -> None:
    conditions, approval = cg.evaluate(ROOT)
    assert [c.name for c in conditions if not c.holds] == [], [c.reasons for c in conditions]
    assert approval.holds
    assert len(conditions) == 6


def test_the_cli_passes_offline() -> None:
    assert cg.main([]) == 0


def _publish_steps(document: dict[str, Any]) -> list[dict[str, Any]]:
    return document["jobs"]["validate-and-publish"]["steps"]


BREAKS = {
    "trusted source identity": [
        lambda root: _edit_config(root, lambda c: c["tag_ruleset"].update(rules=["update"])),
        lambda root: _edit_config(root, lambda c: c["tag_ruleset"].update(bypass_actors=[])),
        lambda root: _edit_workflow(
            root,
            "publish.yml",
            lambda d: [
                s.get("env", {}).pop("RELEASE_TAG_APP_SLUG", None) for s in _publish_steps(d)
            ],
        ),
    ],
    "exact-subject release qualification": [
        lambda root: _edit_workflow(
            root,
            "publish.yml",
            lambda d: d["jobs"]["validate-and-publish"].update(
                steps=[
                    s
                    for s in _publish_steps(d)
                    if "verify_release_admission" not in str(s.get("run", ""))
                ]
            ),
        ),
    ],
    "authorized tag creation and main-bound publication": [
        lambda root: _edit_workflow(
            root, "release.yml", lambda d: d["jobs"]["tag"].pop("environment")
        ),
        lambda root: _edit_config(
            root,
            lambda c: c["environments"]["release-tag"]["deployment_branch_policy"].update(
                branches=["main", "develop"]
            ),
        ),
    ],
    "least-privilege App permissions": [
        lambda root: _edit_workflow(
            root, "release.yml", lambda d: d["jobs"]["tag"]["permissions"].update(contents="write")
        ),
        lambda root: _edit_config(root, lambda c: c["app"]["permissions"].update(actions="write")),
    ],
    "environments and ruleset declared as code": [
        lambda root: _edit_config(root, lambda c: c["environments"].pop("release")),
        lambda root: _edit_config(
            root,
            lambda c: c["environments"]["release"]["deployment_branch_policy"].update(
                branches=["main"]
            ),
        ),
    ],
    "replay and duplicate-publication safety": [
        lambda root: _edit_workflow(
            root, "publish.yml", lambda d: d["concurrency"].update({"cancel-in-progress": True})
        ),
        lambda root: _edit_workflow(
            root,
            "publish.yml",
            lambda d: [
                s.get("with", {}).update({"skip-existing": False})
                for s in _publish_steps(d)
                if str(s.get("uses", "")).startswith("pypa/")
            ],
        ),
    ],
}


@pytest.mark.parametrize(
    ("condition", "index"),
    [(name, i) for name, breaks in BREAKS.items() for i in range(len(breaks))],
)
def test_breaking_a_condition_fails_it_and_keeps_the_approval(
    copy: Path, condition: str, index: int
) -> None:
    BREAKS[condition][index](copy)
    failing = _failing(copy)
    assert condition in failing
    # The declared release environment has no reviewers, so a failing condition
    # also refuses the approval's removal.
    assert "the release approval may be removed" in failing


def test_a_declared_reviewer_keeps_the_approval_whatever_fails(copy: Path) -> None:
    _edit_config(copy, lambda c: c["environments"]["release"].update(required_reviewers=["owner"]))
    _edit_config(copy, lambda c: c["tag_ruleset"].update(rules=[]))
    failing = _failing(copy)
    assert "trusted source identity" in failing
    assert "the release approval may be removed" not in failing


def test_live_read_back_that_is_missing_or_unreadable_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = {
        "rulesets": (0, [{"name": "branch", "target": "branch", "enforcement": "active"}]),
        "environments": (1, "HTTP 403"),
    }

    def fake_get(path: str) -> tuple[int, Any]:
        return answers["rulesets"] if "/rulesets" in path else answers["environments"]

    monkeypatch.setattr(cg, "_get", fake_get)
    rows = cg.live(cg._config(ROOT))
    assert ("tag ruleset", "MISSING", "no active tag ruleset") in rows
    assert all(state == "UNKNOWN" for item, state, _ in rows if item.startswith("environment"))
    assert cg.main(["--live"]) == 1


def test_live_read_back_that_matches_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(path: str) -> tuple[int, Any]:
        if "/rulesets" in path:
            return 0, [{"name": "release tags", "target": "tag", "enforcement": "active"}]
        return 0, {"protection_rules": []}

    monkeypatch.setattr(cg, "_get", fake_get)
    assert cg.main(["--live"]) == 0
