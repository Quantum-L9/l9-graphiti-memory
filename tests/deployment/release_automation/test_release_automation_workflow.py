# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_automation_workflow.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-11

"""A merged release receipt starts the release; nobody dispatches it (MEM-AUTO-RELEASE).

release.yml runs on a push to the default branch that adds
``docs/receipts/l9-memory-release-<version>.md`` (ADR-094: the merged receipt
is the admission). Its ``resolve`` job derives the version and admitted commit
from that one receipt and checks them with ``scripts/release_receipt_check.py``;
after ``verify`` the ``container`` job calls release-dispatch.yml. The static
tests pin the wiring; the resolve tests run the job's own shell against the
real 3.4.8 receipt with a stubbed ``gh``, so the derivation is exercised, not
only read.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE = WORKFLOWS / "release.yml"
PUBLISH = WORKFLOWS / "publish.yml"
RECEIPT_348 = "docs/receipts/l9-memory-release-3.4.8.md"
COMMIT_348 = "493cd2903fc1567eb93fe136523cde82ffd19245"
BEFORE = "1" * 40
AFTER = "2" * 40


def _workflow(path: Path = RELEASE) -> dict[Any, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _jobs() -> dict[str, Any]:
    jobs: dict[str, Any] = _workflow()["jobs"]
    return jobs


def _resolve_script() -> str:
    steps = [s for s in _jobs()["resolve"]["steps"] if s.get("id") == "resolve"]
    assert len(steps) == 1
    run: str = steps[0]["run"]
    return run


# ── wiring ─────────────────────────────────────────────────────────────────


def test_a_receipt_push_to_main_and_a_manual_dispatch_are_the_only_triggers() -> None:
    triggers = _workflow()[True]  # PyYAML reads the bare `on:` key as True.
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"] == {
        "branches": ["main"],
        "paths": ["docs/receipts/l9-memory-release-*.md"],
    }
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"version", "admitted_commit"}
    assert all(inputs[name]["required"] is True for name in inputs)


def test_every_release_job_takes_its_version_and_commit_from_resolve() -> None:
    jobs = _jobs()
    assert list(jobs) == ["resolve", "tag", "github-release", "verify", "container"]
    assert jobs["tag"]["needs"] == "resolve"
    assert jobs["tag"]["if"] == "needs.resolve.outputs.release == 'true'"
    assert set(jobs["github-release"]["needs"]) == {"resolve", "tag"}
    assert set(jobs["verify"]["needs"]) == {"resolve", "github-release"}
    for name in ("tag", "github-release", "verify"):
        env = jobs[name]["env"]
        assert env["VERSION"] == "${{ needs.resolve.outputs.version }}", name
        assert env["ADMITTED_COMMIT"] == "${{ needs.resolve.outputs.admitted_commit }}", name
        assert env["TAG"] == "v${{ needs.resolve.outputs.version }}", name
    source = [
        s
        for s in jobs["github-release"]["steps"]
        if s.get("name") == "Check out the admitted commit"
    ]
    assert source[0]["with"]["ref"] == "${{ needs.resolve.outputs.admitted_commit }}"
    # Dispatch inputs are read in one place only, and only through env.
    text = RELEASE.read_text(encoding="utf-8")
    assert text.count("${{ inputs.") == 3
    assert jobs["resolve"]["env"]["INPUT_VERSION"] == "${{ inputs.version }}"
    assert jobs["resolve"]["env"]["INPUT_ADMITTED_COMMIT"] == "${{ inputs.admitted_commit }}"
    assert _workflow()["concurrency"]["group"] == "release-${{ inputs.version || github.sha }}"
    assert jobs["resolve"]["permissions"] == {"contents": "read"}


def test_the_existing_admission_and_verify_logic_is_kept() -> None:
    tag_runs = "\n".join(str(s.get("run", "")) for s in _jobs()["tag"]["steps"])
    assert "release_receipt_check.py receipt" in tag_runs
    assert "compare/$ADMITTED_COMMIT...$DEFAULT_BRANCH" in tag_runs
    assert "release_receipt_check.py plan" in tag_runs
    assert 'gh workflow run publish.yml --ref "$TAG" -f release_tag="$TAG"' in tag_runs
    verify = "\n".join(str(s.get("run", "")) for s in _jobs()["verify"]["steps"])
    for decision in ("tag_action=reuse", "pypi_action=skip", "release_action=verify"):
        assert f"grep -qx '{decision}' verified.txt" in verify
    release_runs = "\n".join(str(s.get("run", "")) for s in _jobs()["github-release"]["steps"])
    assert "scripts/build_release_artifacts.sh" in release_runs
    assert "release_receipt_check.py assets" in release_runs
    assert _jobs()["github-release"]["env"]["SOURCE_DATE_EPOCH"] == "${{ needs.tag.outputs.epoch }}"


def test_only_the_deployment_request_is_set_aside_from_the_release_assets() -> None:
    for job in ("tag", "verify"):
        runs = "\n".join(str(s.get("run", "")) for s in _jobs()[job]["steps"])
        assert "mv release-assets/deployment-request.json release-sidecar/" in runs, job
        # Nothing else is removed before the exact-asset check.
        assert runs.count("mv release-assets/") == 1, job
        assert "rm " not in runs, job


def test_the_container_release_follows_verify_automatically() -> None:
    container = _jobs()["container"]
    assert container["uses"] == "./.github/workflows/release-dispatch.yml"
    assert set(container["needs"]) == {"resolve", "verify"}
    assert container["with"]["environment"] == "production"


def test_publish_yml_keeps_the_release_environment_its_pypi_publisher_is_bound_to() -> None:
    # PyPI trusted publishing binds the publisher to publish.yml and the
    # environment name `release`; removing its reviewers keeps the name.
    jobs = _workflow(PUBLISH)["jobs"]
    assert {name: job.get("environment") for name, job in jobs.items()} == {
        "validate-and-publish": "release"
    }


# ── the resolve job's own shell ────────────────────────────────────────────


def _checkout(tmp_path: Path) -> Path:
    """A minimal checkout: the checker, its parser, and the real 3.4.8 receipt."""

    root = tmp_path / "checkout"
    for relative in (
        "scripts/release_receipt_check.py",
        "tools/assurance/verify_release_admission.py",
        RECEIPT_348,
    ):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    return root


def _run_resolve(
    tmp_path: Path,
    root: Path,
    *,
    event: str = "push",
    files: list[dict[str, str]] | None = None,
    before: str = BEFORE,
    inputs: tuple[str, str] = ("", ""),
) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    compare = tmp_path / "compare.json"
    compare.write_text(json.dumps({"files": files or []}), encoding="utf-8")
    calls = tmp_path / "gh-calls.txt"
    gh = bin_dir / "gh"
    gh.write_text(
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$GH_CALLS"\ncat "$GH_COMPARE"\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    python3 = bin_dir / "python3"
    if not python3.exists():
        python3.symlink_to(sys.executable)
    output = tmp_path / "github-output.txt"
    output.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GH_CALLS": str(calls),
        "GH_COMPARE": str(compare),
        "GH_REPO": "Quantum-L9/l9-graphiti-memory",
        "PACKAGE": "l9-graphite-memory",
        "EVENT_NAME": event,
        "INPUT_VERSION": inputs[0],
        "INPUT_ADMITTED_COMMIT": inputs[1],
        "PUSH_BEFORE": before,
        "PUSH_AFTER": AFTER,
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    # GitHub runs a `run` with no `shell` as `bash -e {0}`.
    result = subprocess.run(
        ["bash", "-e", "-c", _resolve_script()],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    outputs = dict(
        line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines() if line
    )
    return result, outputs


def test_a_push_adding_one_receipt_resolves_its_version_and_admitted_commit(
    tmp_path: Path,
) -> None:
    root = _checkout(tmp_path)
    files = [
        {"filename": RECEIPT_348, "status": "added"},
        {"filename": "CHANGELOG.md", "status": "modified"},
    ]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert outputs == {"release": "true", "version": "3.4.8", "admitted_commit": COMMIT_348}
    assert (tmp_path / "gh-calls.txt").read_text(encoding="utf-8").split() == [
        "api",
        f"repos/Quantum-L9/l9-graphiti-memory/compare/{BEFORE}...{AFTER}",
    ]


def test_a_push_that_adds_no_receipt_releases_nothing(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    files = [{"filename": RECEIPT_348, "status": "modified"}]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert outputs == {"release": "false"}


def test_a_push_adding_two_receipts_refuses(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    files = [
        {"filename": RECEIPT_348, "status": "added"},
        {"filename": "docs/receipts/l9-memory-release-3.4.9.md", "status": "added"},
    ]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode != 0
    assert "adds 2 release receipts" in result.stderr
    assert outputs == {}


def test_a_receipt_without_a_parseable_admitted_source_refuses(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    receipt = root / RECEIPT_348
    receipt.write_text(
        receipt.read_text(encoding="utf-8").replace(COMMIT_348, "not-a-commit"), encoding="utf-8"
    )
    files = [{"filename": RECEIPT_348, "status": "added"}]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode != 0
    assert "no single Admitted source row" in result.stderr
    assert outputs == {}


def test_a_receipt_the_checker_refuses_stops_the_release(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    receipt = root / RECEIPT_348
    # A well-formed commit, but the receipt no longer admits this package version.
    receipt.write_text(
        receipt.read_text(encoding="utf-8").replace(
            "`l9-graphite-memory` `3.4.8`", "`l9-graphite-memory` `3.4.9`"
        ),
        encoding="utf-8",
    )
    files = [{"filename": RECEIPT_348, "status": "added"}]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode != 0
    assert "FAIL:" in result.stdout
    assert outputs == {}


@pytest.mark.parametrize("before", ["0" * 40, ""], ids=["new-branch", "absent"])
def test_a_push_without_a_previous_commit_refuses(tmp_path: Path, before: str) -> None:
    root = _checkout(tmp_path)
    result, outputs = _run_resolve(tmp_path, root, before=before)
    assert result.returncode != 0
    assert "no previous commit" in result.stderr
    assert outputs == {}


def test_a_listing_that_may_be_truncated_refuses(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    files = [{"filename": f"f{i}", "status": "added"} for i in range(300)]
    result, outputs = _run_resolve(tmp_path, root, files=files)
    assert result.returncode != 0
    assert "300 or more files" in result.stderr
    assert outputs == {}


def test_a_manual_dispatch_is_checked_by_the_same_receipt_checker(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    result, outputs = _run_resolve(
        tmp_path, root, event="workflow_dispatch", inputs=("3.4.8", COMMIT_348)
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert outputs == {"release": "true", "version": "3.4.8", "admitted_commit": COMMIT_348}
    assert not (tmp_path / "gh-calls.txt").exists()

    wrong, wrong_outputs = _run_resolve(
        tmp_path, root, event="workflow_dispatch", inputs=("3.4.8", "f" * 40)
    )
    assert wrong.returncode != 0
    assert wrong_outputs == {}
