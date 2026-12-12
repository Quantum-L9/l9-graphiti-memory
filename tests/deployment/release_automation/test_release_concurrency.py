# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_concurrency.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-12

"""MEM-FIX-CARRY: one release tag publishes once; one version releases one stage at a time.

Master audit of #329: release.yml pushes the tag with GITHUB_TOKEN, which
starts no ``push`` run, and dispatches publish.yml on the tag
(``workflow_dispatch`` is GitHub's documented exception). A tag pushed by any
other credential also starts a ``push`` run of publish.yml. Without a shared
concurrency group the two runs could upload at the same time. These tests
evaluate the group expressions for both trigger shapes instead of only reading
the YAML text.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE = WORKFLOWS / "release.yml"
PUBLISH = WORKFLOWS / "publish.yml"

_EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")


def _load(path: Path) -> dict[Any, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _lookup(path: str, context: dict[str, Any]) -> Any:
    value: Any = context
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def _evaluate(expression: str, context: dict[str, Any]) -> Any:
    """Evaluate the expression forms these groups use, with Actions semantics.

    Supported: ``a == 'b' && x || y`` and a bare context path. ``&&`` and
    ``||`` return an operand, not a boolean, exactly as in GitHub Actions.
    """

    expression = expression.strip()
    if "||" in expression:
        left, right = expression.split("||", 1)
        value = _evaluate(left, context)
        return value if value else _evaluate(right, context)
    if "&&" in expression:
        left, right = expression.split("&&", 1)
        value = _evaluate(left, context)
        return _evaluate(right, context) if value else value
    match = re.fullmatch(r"(\S+)\s*==\s*'([^']*)'", expression)
    if match:
        return _lookup(match.group(1), context) == match.group(2)
    return _lookup(expression, context)


def _render(template: str, context: dict[str, Any]) -> str:
    return _EXPRESSION.sub(lambda item: str(_evaluate(item.group(1), context)), template)


def _publish_group(context: dict[str, Any]) -> str:
    concurrency = _load(PUBLISH)["concurrency"]
    return _render(concurrency["group"], context)


def test_publish_has_one_group_per_tag_and_never_cancels_an_upload() -> None:
    concurrency = _load(PUBLISH)["concurrency"]
    assert concurrency["cancel-in-progress"] is False


def test_a_tag_push_and_the_release_dispatch_share_one_publish_group() -> None:
    # release.yml's dispatch: `gh workflow run publish.yml --ref "$TAG" -f release_tag="$TAG"`.
    dispatched = _publish_group(
        {
            "github": {"event_name": "workflow_dispatch", "ref_name": "v9.9.9"},
            "inputs": {"release_tag": "v9.9.9"},
        }
    )
    # The same tag pushed by a credential other than GITHUB_TOKEN.
    pushed = _publish_group({"github": {"event_name": "push", "ref_name": "v9.9.9"}, "inputs": {}})
    assert dispatched == pushed == "publish-v9.9.9"
    other = _publish_group({"github": {"event_name": "push", "ref_name": "v9.9.10"}, "inputs": {}})
    assert other != dispatched


def test_release_dispatches_publish_on_the_tag_it_names() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    assert 'gh workflow run publish.yml --ref "$TAG" -f release_tag="$TAG"' in text


def test_a_receipt_push_and_a_dispatch_of_one_version_serialize_together() -> None:
    # The workflow-level group (`inputs.version || github.sha`) cannot name the
    # version of a push run: only the resolve job derives it from the added
    # receipt. Every stage that acts on the version therefore groups on the
    # resolved version, which is the same for both triggers.
    jobs = _load(RELEASE)["jobs"]
    resolved = {"resolve": {"outputs": {"version": "9.9.9"}}}
    pushed = {
        "github": {"event_name": "push", "sha": "a" * 40, "ref_name": "main"},
        "inputs": {},
        "needs": resolved,
    }
    dispatched = {
        "github": {"event_name": "workflow_dispatch", "sha": "b" * 40, "ref_name": "main"},
        "inputs": {"version": "9.9.9", "admitted_commit": "c" * 40},
        "needs": resolved,
    }
    for stage in ("tag", "github-release", "verify", "container"):
        group = jobs[stage]["concurrency"]["group"]
        assert _render(group, pushed) == _render(group, dispatched), stage


def test_tag_job_uses_the_workflow_token_and_rest_tag_creation() -> None:
    # The tag is pushed with GITHUB_TOKEN, which starts no publish.yml `push`
    # run; publish.yml runs only through the explicit dispatch (the premise of
    # the shared publish group above).
    tag_job = _load(RELEASE)["jobs"]["tag"]
    assert tag_job["env"]["GH_TOKEN"] == "${{ github.token }}"
    steps = {step.get("name", ""): step for step in tag_job["steps"]}
    create = next(
        step for name, step in steps.items() if name.startswith("Create the annotated tag")
    )
    script = create["run"]
    assert 'gh api -X POST "repos/$GH_REPO/git/tags"' in script
    assert 'gh api -X POST "repos/$GH_REPO/git/refs" -f ref="refs/tags/$TAG"' in script
    # Never forced, never a git push.
    assert "git push" not in script
    assert "force" not in script.replace("never forced", "")


def test_every_release_stage_after_resolve_is_serialized_per_version() -> None:
    jobs = _load(RELEASE)["jobs"]
    stages = ("tag", "github-release", "verify", "container")
    groups: dict[str, str] = {}
    for stage in stages:
        concurrency = jobs[stage]["concurrency"]
        assert concurrency["cancel-in-progress"] is False, stage
        needs = jobs[stage]["needs"]
        assert "resolve" in ([needs] if isinstance(needs, str) else needs), stage
        context = {"needs": {"resolve": {"outputs": {"version": "9.9.9"}}}}
        groups[stage] = _render(concurrency["group"], context)
        assert "9.9.9" in groups[stage], stage
    # Distinct per stage, so a run never queues behind its own earlier stage.
    assert len(set(groups.values())) == len(stages)
    # Another version never waits on this one.
    other = _render(
        jobs["tag"]["concurrency"]["group"],
        {"needs": {"resolve": {"outputs": {"version": "9.9.10"}}}},
    )
    assert other != groups["tag"]
