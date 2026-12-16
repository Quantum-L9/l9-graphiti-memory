# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_tag_main_binding.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-15

"""Release tags are minted from main only and published from main only (ADR-022, B3/H04).

The C6 audit found ``publish.yml`` and ``release-container.yml`` UNSAFE: both
can be started on a tag, a run on a tag runs that tag's own workflow file, and
neither bound the tag to the default branch. These tests prove the binding by
running the real shell, ``scripts/require_release_tag_on_main.sh`` and the
workflow steps that call it, against a stubbed ``gh`` that answers as the
GitHub REST API does:

- ``release.yml``'s ``tag`` job is bound to the ``release-tag`` environment, its
  first step refuses any ref but the default branch, and the tag is written
  only with the single-repository App token, never the job token;
- ``publish.yml`` and ``release-container.yml`` refuse a tag that is
  lightweight, not ``v<MAJOR.MINOR.PATCH>``, or whose commit is not on the
  default branch (``behind`` / ``diverged``) before they build anything.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPT = ROOT / "scripts" / "require_release_tag_on_main.sh"
REPO = "Quantum-L9/l9-graphiti-memory"
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40


def _workflow(name: str) -> dict[Any, Any]:
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _step(steps: list[dict[str, Any]], predicate: Any) -> tuple[int, dict[str, Any]]:
    for index, step in enumerate(steps):
        if predicate(step):
            return index, step
    raise AssertionError("step not found")


def _stub_gh(
    tmp_path: Path,
    *,
    ref_type: str = "tag",
    target_type: str = "commit",
    commit: str = COMMIT,
    compare: str = "ahead",
    tag: str = "v3.4.11",
    tagger: str = "l9-release-tag[bot]",
) -> dict[str, str]:
    """A ``gh`` on PATH that answers the three REST reads the script makes."""
    answers = tmp_path / "answers"
    answers.mkdir()
    (answers / "ref.json").write_text(
        json.dumps({"ref": f"refs/tags/{tag}", "object": {"type": ref_type, "sha": TAG_OBJECT}}),
        encoding="utf-8",
    )
    (answers / "tag.json").write_text(
        json.dumps({"object": {"type": target_type, "sha": commit}, "tagger": {"name": tagger}}),
        encoding="utf-8",
    )
    (answers / "compare").write_text(compare + "\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'printf \'%s\\n\' "$*" >> "$GH_CALLS"\n'
        'case "$2" in\n'
        f'  repos/{REPO}/git/ref/tags/*) cat "$ANSWERS/ref.json" ;;\n'
        f'  repos/{REPO}/git/tags/*) cat "$ANSWERS/tag.json" ;;\n'
        f'  repos/{REPO}/compare/*) cat "$ANSWERS/compare" ;;\n'
        '  *) echo "unexpected gh call: $*" >&2; exit 1 ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "ANSWERS": str(answers),
        "GH_CALLS": str(tmp_path / "gh-calls"),
        "GH_REPO": REPO,
        "DEFAULT_BRANCH": "main",
        "TAG": tag,
    }


def _run(script: str, env: dict[str, str], cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    # GitHub runs a `run` with no `shell` as `bash -e {0}`.
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )


# --- release.yml: a tag cannot be minted from a non-main ref -------------------


def _tag_job() -> dict[str, Any]:
    return _workflow("release.yml")["jobs"]["tag"]


def test_the_tag_job_is_bound_to_the_main_only_release_tag_environment() -> None:
    job = _tag_job()
    assert job["environment"] == "release-tag"
    # The job token can no longer write the repository: only the App token can.
    assert job["permissions"] == {"contents": "read", "actions": "write"}


@pytest.mark.parametrize(
    "ref", ["refs/heads/feature", "refs/heads/main-copy", "refs/tags/v3.4.11", "refs/pull/1/merge"]
)
def test_the_tag_job_refuses_any_ref_but_the_default_branch(ref: str) -> None:
    steps = _tag_job()["steps"]
    _, guard = _step(
        steps,
        lambda s: "Require this workflow to run from the default branch" in str(s.get("name")),
    )
    result = _run(guard["run"], {"GITHUB_REF": ref, "DEFAULT_BRANCH": "main"})
    assert result.returncode != 0
    assert f"not {ref}" in result.stderr


def test_the_tag_job_admits_the_default_branch() -> None:
    steps = _tag_job()["steps"]
    _, guard = _step(
        steps,
        lambda s: "Require this workflow to run from the default branch" in str(s.get("name")),
    )
    assert (
        _run(guard["run"], {"GITHUB_REF": "refs/heads/main", "DEFAULT_BRANCH": "main"}).returncode
        == 0
    )


def test_the_guard_runs_before_any_credential_is_minted_or_tag_written() -> None:
    steps = _tag_job()["steps"]
    guard, _ = _step(
        steps,
        lambda s: "Require this workflow to run from the default branch" in str(s.get("name")),
    )
    token, _ = _step(
        steps, lambda s: str(s.get("uses", "")).startswith("actions/create-github-app-token@")
    )
    create, _ = _step(steps, lambda s: "git/refs" in str(s.get("run", "")))
    assert guard == 0
    assert guard < token < create


def test_the_tag_is_written_only_with_the_single_repository_app_token() -> None:
    job = _tag_job()
    _, token = _step(
        job["steps"],
        lambda s: str(s.get("uses", "")).startswith("actions/create-github-app-token@"),
    )
    # Pinned to a full commit, and scoped to this one repository and contents only.
    assert len(token["uses"].split("@", 1)[1].split()[0]) == 40
    assert token["with"]["repositories"] == "${{ github.event.repository.name }}"
    assert token["with"]["permission-contents"] == "write"
    assert token["if"] == "steps.plan.outputs.tag_action == 'create'"
    _, create = _step(job["steps"], lambda s: "git/refs" in str(s.get("run", "")))
    assert create["env"]["GH_TOKEN"] == "${{ steps.tag-token.outputs.token }}"
    # No other step writes a ref.
    writers = [s for s in job["steps"] if "-X POST" in str(s.get("run", ""))]
    assert writers == [create]


# --- the shared binding script ---------------------------------------------------


def test_an_annotated_tag_on_main_is_admitted_and_names_its_commit(tmp_path: Path) -> None:
    for status in ("ahead", "identical"):
        case = tmp_path / status
        case.mkdir()
        result = _run(f"bash {SCRIPT}", _stub_gh(case, compare=status))
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == COMMIT
        calls = (case / "gh-calls").read_text(encoding="utf-8")
        assert f"repos/{REPO}/compare/{COMMIT}...main" in calls


@pytest.mark.parametrize("status", ["behind", "diverged", "", "null"])
def test_a_tag_whose_commit_is_not_on_main_is_refused(tmp_path: Path, status: str) -> None:
    result = _run(f"bash {SCRIPT}", _stub_gh(tmp_path, compare=status))
    assert result.returncode != 0
    assert "is not on main" in result.stderr


def test_a_lightweight_tag_is_refused(tmp_path: Path) -> None:
    result = _run(f"bash {SCRIPT}", _stub_gh(tmp_path, ref_type="commit"))
    assert result.returncode != 0
    assert "lightweight" in result.stderr


def test_a_tag_of_a_non_commit_is_refused(tmp_path: Path) -> None:
    result = _run(f"bash {SCRIPT}", _stub_gh(tmp_path, target_type="tree"))
    assert result.returncode != 0
    assert "not a commit" in result.stderr


@pytest.mark.parametrize("tag", ["v3.4", "3.4.11", "v3.4.11-rc1", "client-v1.0.0", "v3.4.11/x"])
def test_a_tag_that_is_not_a_release_version_is_refused_before_any_api_call(
    tmp_path: Path, tag: str
) -> None:
    result = _run(f"bash {SCRIPT}", _stub_gh(tmp_path, tag=tag))
    assert result.returncode != 0
    assert "not a v<MAJOR.MINOR.PATCH> tag" in result.stderr
    assert not (tmp_path / "gh-calls").exists()


def test_a_tag_on_another_commit_than_the_run_is_refused(tmp_path: Path) -> None:
    env = _stub_gh(tmp_path)
    env["EXPECTED_COMMIT"] = "c" * 40
    result = _run(f"bash {SCRIPT}", env)
    assert result.returncode != 0
    assert "but this run is at" in result.stderr


# --- publish.yml and release-container.yml call it before anything is built ------


def test_publish_refuses_a_tag_not_on_main_before_it_builds(tmp_path: Path) -> None:
    steps = _workflow("publish.yml")["jobs"]["validate-and-publish"]["steps"]
    binding, step = _step(
        steps, lambda s: "require_release_tag_on_main.sh" in str(s.get("run", ""))
    )
    build, _ = _step(steps, lambda s: "build_release_artifacts.sh" in str(s.get("run", "")))
    upload, _ = _step(
        steps, lambda s: str(s.get("uses", "")).startswith("pypa/gh-action-pypi-publish@")
    )
    assert binding < build < upload
    assert binding == 1  # directly after the checkout of the tag
    condition = str(step["if"])
    assert "startsWith(github.ref, 'refs/tags/v')" in condition
    assert "startsWith(inputs.release_tag, 'v')" in condition
    assert step["env"]["DEFAULT_BRANCH"] == "${{ github.event.repository.default_branch }}"
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"

    result = _run(step["run"], _stub_gh(tmp_path, compare="diverged"))
    assert result.returncode != 0
    assert "is not on main" in result.stderr


def test_publish_refuses_when_the_checkout_is_not_the_tags_commit(tmp_path: Path) -> None:
    # The checked-out HEAD (this repository) is not COMMIT, so the second
    # check refuses even though the tag itself is on main.
    steps = _workflow("publish.yml")["jobs"]["validate-and-publish"]["steps"]
    _, step = _step(steps, lambda s: "require_release_tag_on_main.sh" in str(s.get("run", "")))
    assert _run(step["run"], _stub_gh(tmp_path, compare="ahead")).returncode != 0


def test_container_admission_refuses_a_tag_not_on_main_before_it_builds(tmp_path: Path) -> None:
    jobs = _workflow("release-container.yml")["jobs"]
    steps = jobs["admission"]["steps"]
    annotated, _ = _step(steps, lambda s: "git cat-file -t" in str(s.get("run", "")))
    binding, step = _step(
        steps, lambda s: "require_release_tag_on_main.sh" in str(s.get("run", ""))
    )
    build, _ = _step(steps, lambda s: "build_release_artifacts.sh" in str(s.get("run", "")))
    assert annotated < binding < build
    assert step["env"]["EXPECTED_COMMIT"] == "${{ github.sha }}"
    assert step["env"]["TAG"] == "${{ github.ref_name }}"
    assert "admission" in jobs["release"]["needs"]

    env = _stub_gh(tmp_path, compare="behind")
    env["EXPECTED_COMMIT"] = COMMIT
    result = _run(step["run"], env)
    assert result.returncode != 0
    assert "is not on main" in result.stderr


def test_container_admission_admits_an_annotated_tag_on_main(tmp_path: Path) -> None:
    steps = _workflow("release-container.yml")["jobs"]["admission"]["steps"]
    _, step = _step(steps, lambda s: "require_release_tag_on_main.sh" in str(s.get("run", "")))
    env = _stub_gh(tmp_path, compare="ahead")
    env["EXPECTED_COMMIT"] = COMMIT
    result = _run(step["run"], env)
    assert result.returncode == 0, result.stderr


# --- WP7: trusted source identity ----------------------------------------------------


def test_a_tag_written_by_the_release_tag_app_is_admitted(tmp_path: Path) -> None:
    env = _stub_gh(tmp_path, tagger="l9-release-tag[bot]")
    env["RELEASE_TAG_APP_SLUG"] = "l9-release-tag"
    result = _run(f"bash {SCRIPT}", env)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("tagger", ["github-actions[bot]", "cryptoxdog", "l9-release-tag", ""])
def test_a_tag_written_by_anyone_else_is_refused(tmp_path: Path, tagger: str) -> None:
    env = _stub_gh(tmp_path, tagger=tagger)
    env["RELEASE_TAG_APP_SLUG"] = "l9-release-tag"
    result = _run(f"bash {SCRIPT}", env)
    assert result.returncode != 0
    assert "not the release-tag App l9-release-tag[bot]" in result.stderr


def test_without_the_app_slug_the_author_is_reported_unverified(tmp_path: Path) -> None:
    result = _run(f"bash {SCRIPT}", _stub_gh(tmp_path, tagger="github-actions[bot]"))
    assert result.returncode == 0, result.stderr
    assert "github-actions[bot] is unverified" in result.stderr
