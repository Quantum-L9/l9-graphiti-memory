"""The corpus refresh job: one open projection, opened only for a repository change.

Every projection pull request edits the same generated lines, so two open ones
conflict and an older one drops repositories. On 2026-12-23 eight were open and
six of them changed no repository.
"""

from __future__ import annotations

import copy
import importlib.util
import os
import re
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "authority" / "corpus_projection_change.py"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "l9-repository-corpus-projection.yml"


def _tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("corpus_projection_change", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load(relative: str) -> dict[str, Any]:
    loaded = yaml.safe_load((REPO_ROOT / relative).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _member(name: str) -> dict[str, Any]:
    return {
        "id": name,
        "namespace": name,
        "coordinate": {"provider": "github", "organization": "Quantum-L9", "repository": name},
        "lifecycle": "current",
        "class_ref": "l9.repository-class/l9@1",
    }


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True, capture_output=True)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A repository whose HEAD carries the packaged corpus and registry."""

    tool = _tool()
    for relative in (tool.CORPUS, tool.REGISTRY):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REPO_ROOT / relative).read_bytes())
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def _run(tree: Path) -> tuple[str, str]:
    output, body = tree / "output", tree / "body.md"
    assert (
        _tool().main(
            ["--root", str(tree), "--github-output", str(output), "--body-file", str(body)]
        )
        == 0
    )
    return output.read_text(encoding="utf-8"), body.read_text(encoding="utf-8")


def _advance_revision(corpus: dict[str, Any]) -> None:
    corpus["projection"]["source_revision"] = "a" * 40
    for source in corpus["projection"]["sources"].values():
        source["digest"] = "sha256:" + "b" * 64


def test_a_new_recorded_revision_alone_opens_no_pull_request(tree: Path) -> None:
    tool = _tool()
    corpus = _load(tool.CORPUS)
    _advance_revision(corpus)
    (tree / tool.CORPUS).write_text(yaml.safe_dump(corpus, sort_keys=False), encoding="utf-8")
    registry = (tree / tool.REGISTRY).read_text(encoding="utf-8")
    (tree / tool.REGISTRY).write_text(
        re.sub(r"@ [0-9a-f]{40}", "@ " + "a" * 40, registry, count=1), encoding="utf-8"
    )
    assert (tree / tool.REGISTRY).read_text(encoding="utf-8") != registry
    output, _ = _run(tree)
    assert output == "changed=false\n"


def test_an_added_repository_opens_one_that_names_it(tree: Path) -> None:
    tool = _tool()
    corpus = _load(tool.CORPUS)
    _advance_revision(corpus)
    corpus["repositories"].append(_member("l9-example-addition"))
    (tree / tool.CORPUS).write_text(yaml.safe_dump(corpus, sort_keys=False), encoding="utf-8")
    output, body = _run(tree)
    assert output == "changed=true\n"
    assert "Quantum-L9/.github@" + "a" * 40 in body
    added = body.split("## Repositories added", 1)[1].split("##", 1)[0]
    assert re.findall(r"^- `([^`]+)`", added, re.MULTILINE) == ["l9-example-addition"]
    assert "Repositories removed" not in body
    assert "@l9-repositories" in body
    assert "## Rollback" in body
    assert "never auto-merged" in body


def test_removed_and_changed_repositories_are_named(tree: Path) -> None:
    tool = _tool()
    corpus = _load(tool.CORPUS)
    removed = corpus["repositories"].pop(0)["id"]
    corpus["repositories"][0]["lifecycle"] = "retired"
    changed = corpus["repositories"][0]["id"]
    (tree / tool.CORPUS).write_text(yaml.safe_dump(corpus, sort_keys=False), encoding="utf-8")
    output, body = _run(tree)
    assert output == "changed=true\n"
    assert f"## Repositories removed\n\n- `{removed}`" in body
    assert f"## Repositories changed (new values)\n\n- `{changed}`" in body
    assert "Repositories added" not in body


def test_a_registration_change_alone_is_material(tree: Path) -> None:
    tool = _tool()
    registry = _load(tool.REGISTRY)
    after = copy.deepcopy(registry)
    after["repos"]["l9-ci-core"]["path_hints"] = ["another-hint"]
    corpus = _load(tool.CORPUS)
    assert tool.material_change(corpus, corpus, registry, after) is True
    assert tool.material_change(corpus, corpus, registry, copy.deepcopy(registry)) is False


def test_an_unreadable_projection_fails_instead_of_reporting_no_change(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _tool()
    (tree / tool.CORPUS).write_text("repositories: []\nprojection: {}\n", encoding="utf-8")
    output = tree / "output"
    code = tool.main(
        ["--root", str(tree), "--github-output", str(output), "--body-file", str(tree / "body")]
    )
    assert code == 1
    assert not output.exists()
    assert "cannot compare the projection" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# The workflow that calls it
# ---------------------------------------------------------------------------


def _jobs() -> dict[str, Any]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return dict(workflow["jobs"])


def test_the_refresh_job_publishes_what_the_tool_decided() -> None:
    refresh = _jobs()["refresh"]
    detect = next(step for step in refresh["steps"] if step.get("id") == "diff")
    assert "corpus_projection_change.py" in detect["run"]
    assert "changed=true" not in detect["run"], "only the tool may report a change"
    opener = next(
        step for step in refresh["steps"] if step.get("name") == "Open projection pull request"
    )
    body_file = re.search(r'--body-file "([^"]+)"', detect["run"])
    assert body_file is not None
    assert f'--body-file "{body_file.group(1)}"' in opener["run"]
    assert refresh["outputs"] == {
        "authority_ref": "${{ steps.authority.outputs.ref }}",
        "branch": "${{ steps.branch.outputs.branch }}",
    }


def test_the_retire_job_is_least_privilege_and_only_follows_a_main_projection() -> None:
    retire = _jobs()["retire"]
    assert retire["needs"] == "refresh"
    assert retire["if"] == "needs.refresh.outputs.authority_ref == 'main'"
    assert retire["permissions"] == {"pull-requests": "write"}
    (step,) = retire["steps"]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert "--delete-branch" not in step["run"]
    pattern = re.search(r'test\("([^"]+)"\)', step["run"])
    assert pattern is not None
    prefix = "automation/l9-repository-corpus-"
    assert re.search(pattern.group(1), prefix + "5d5f78c99e06")
    for other in ("agent/claude-code/x", prefix + "notes", "x/" + prefix + "5d5f78c99e06"):
        assert not re.search(pattern.group(1), other), other


@pytest.mark.parametrize(
    ("current", "listed", "reason"),
    [
        ("automation/l9-repository-corpus-5d5f78c99e06", "385\n399\n", "5d5f78c99e06"),
        ("", "385\n", "main already carries"),
        ("automation/l9-repository-corpus-5d5f78c99e06", "", None),
    ],
)
def test_the_retire_step_closes_exactly_the_listed_pull_requests(
    tmp_path: Path, current: str, listed: str, reason: str | None
) -> None:
    """Run the job's own script against a recording `gh`."""

    (step,) = _jobs()["retire"]["steps"]
    log = tmp_path / "calls"
    (tmp_path / "listed").write_text(listed, encoding="utf-8")
    fake = tmp_path / "bin" / "gh"
    fake.parent.mkdir()
    fake.write_text(
        '#!/usr/bin/env bash\nif [[ "$2" == "list" ]]; then cat "$LISTED"; exit 0; fi\n'
        'printf "%s\\n" "$*" >> "$CALLS"\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]],
        check=True,
        env={
            "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
            "CURRENT_BRANCH": current,
            "LISTED": str(tmp_path / "listed"),
            "CALLS": str(log),
        },
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert [call.split()[:3] for call in calls] == [
        ["pr", "close", number] for number in listed.split()
    ]
    for call in calls:
        assert reason is not None and reason in call


def test_dependabot_leaves_the_core_pins_to_the_binding_engine() -> None:
    """Quantum-L9/.github ADR-0019: only the binding engine moves an l9-ci-core pin."""

    config = _load(".github/dependabot.yml")
    (actions,) = [
        entry for entry in config["updates"] if entry["package-ecosystem"] == "github-actions"
    ]
    ignored = [entry for entry in actions["ignore"] if set(entry) == {"dependency-name"}]
    names = [str(entry["dependency-name"]) for entry in ignored]
    release = (REPO_ROOT / ".github" / "workflows" / "release-container.yml").read_text()
    core_uses = re.findall(r"uses:\s*(Quantum-L9/l9-ci-core[^@\s]*)@", release)
    assert core_uses
    for used in core_uses:
        # Dependabot's `*` matches zero or more characters.
        assert any(
            re.fullmatch(re.escape(name).replace(r"\*", ".*"), used, re.IGNORECASE)
            for name in names
        ), used
