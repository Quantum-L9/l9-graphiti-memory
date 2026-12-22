# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_nightly_ci_gate.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.1.0
#   updated: 2026-12-22

"""The CI nightly lane runs once a night, and only when main changed.

Witnesses for tools/ci/nightly_head_gate.py (skip, run and lookup-failure
paths) and for the lane split in .github/workflows/ci.yml.
"""

from __future__ import annotations

import importlib.util
import io
import json
import re
import subprocess
import urllib.error
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GATE_PATH = ROOT / "tools" / "ci" / "nightly_head_gate.py"
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
HEAD = "0123456789abcdef0123456789abcdef01234567"
CURRENT_RUN = 900
LOCKED_PYTHON = "3.12"


def _load_gate():
    spec = importlib.util.spec_from_file_location("nightly_head_gate", GATE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gate():
    return _load_gate()


@pytest.fixture(scope="module")
def ci() -> dict:
    return yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))


def _run(run_id: int, *, event: str = "schedule", sha: str = HEAD, conclusion: str = "success"):
    return {
        "id": run_id,
        "event": event,
        "head_sha": sha,
        "status": "completed",
        "conclusion": conclusion,
        "html_url": f"https://github.com/o/r/actions/runs/{run_id}",
    }


def _decide(gate, runs=None, *, event: str = "schedule", fetch=None):
    return gate.decide(event, HEAD, CURRENT_RUN, fetch or (lambda: runs or []))


# -- skip path ----------------------------------------------------------------


@pytest.mark.parametrize("earlier_event", ["schedule", "workflow_dispatch"])
def test_skips_when_head_already_has_a_successful_nightly_run(gate, earlier_event) -> None:
    should_run, reason = _decide(gate, [_run(41, event=earlier_event)])
    assert should_run is False
    assert "41" in reason and HEAD[:12] in reason


# -- run paths ----------------------------------------------------------------


def test_runs_when_no_earlier_run_exists(gate) -> None:
    assert _decide(gate, [])[0] is True


@pytest.mark.parametrize(
    "earlier",
    [
        _run(41, conclusion="failure"),
        _run(41, conclusion="cancelled"),
        _run(41, sha="f" * 40),
        # A PR-lane run of the same commit proves nothing about the nightly lane.
        _run(41, event="push"),
        _run(41, event="pull_request"),
        # The current run never counts as its own proof.
        _run(CURRENT_RUN),
        {**_run(41), "status": "in_progress", "conclusion": None},
    ],
)
def test_runs_when_no_earlier_run_proves_this_commit(gate, earlier) -> None:
    should_run, reason = _decide(gate, [earlier])
    assert should_run is True
    assert "no successful nightly run" in reason


def test_manual_dispatch_always_runs_without_a_lookup(gate) -> None:
    def fetch():
        raise AssertionError("dispatch must not consult earlier runs")

    should_run, reason = _decide(gate, event="workflow_dispatch", fetch=fetch)
    assert should_run is True and "workflow_dispatch" in reason


def test_unknown_head_runs(gate) -> None:
    assert gate.decide("schedule", "", CURRENT_RUN, lambda: [_run(41)])[0] is True


# -- API-error path: a lookup failure runs the suite, never skips it ----------


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError("https://api.github.com", 403, "Forbidden", {}, None),
        urllib.error.URLError("connection refused"),
        TimeoutError("timed out"),
        json.JSONDecodeError("bad", "doc", 0),
        RuntimeError("anything else"),
    ],
)
def test_lookup_failure_runs_the_suite(gate, error) -> None:
    def fetch():
        raise error

    should_run, reason = _decide(gate, fetch=fetch)
    assert should_run is True
    assert "lookup of earlier nightly runs failed" in reason


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fetch(gate, payload: bytes, *, token: str | None = "t", repository: str = "o/r"):
    seen: list = []

    def opener(request, timeout):
        seen.append((request, timeout))
        return _Response(payload)

    runs = gate.fetch_runs_via_api(
        repository=repository, workflow="ci.yml", head_sha=HEAD, token=token, opener=opener
    )
    return runs, seen


def test_api_lookup_is_a_read_only_filtered_query(gate) -> None:
    runs, seen = _fetch(gate, json.dumps({"workflow_runs": [_run(41)]}).encode())
    assert runs == [_run(41)]
    request, timeout = seen[0]
    assert request.get_method() == "GET"
    assert "/repos/o/r/actions/workflows/ci.yml/runs?" in request.full_url
    assert f"head_sha={HEAD}" in request.full_url and "status=success" in request.full_url
    assert request.get_header("Authorization") == "Bearer t"
    assert timeout == gate.REQUEST_TIMEOUT_S


@pytest.mark.parametrize(
    ("payload", "kwargs"),
    [
        (b'{"workflow_runs": [41]}', {}),
        (b'{"message": "Not Found"}', {}),
        (b"[]", {}),
        (b'{"workflow_runs": []}', {"token": None}),
        (b'{"workflow_runs": []}', {"repository": ""}),
    ],
)
def test_untrustworthy_api_answers_raise_and_therefore_run(gate, payload, kwargs) -> None:
    with pytest.raises(gate.LookupFailed):
        _fetch(gate, payload, **kwargs)


def test_main_records_the_reason_in_outputs_and_summary(gate, tmp_path, monkeypatch) -> None:
    output, summary = tmp_path / "out", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert gate.main(["--event", "schedule", "--head-sha", HEAD, "--repository", "o/r"]) == 0
    lines = output.read_text(encoding="utf-8").splitlines()
    # No token: the lookup fails, so the lane runs, and says why.
    assert lines[0] == "should_run=true"
    assert lines[1].startswith("reason=lookup of earlier nightly runs failed")
    # and no suite base is named, which release-validation refuses to run on.
    assert lines[2] == "suite_base="
    assert "Nightly lane runs" in summary.read_text(encoding="utf-8")


# -- the suite base: V-001 rule 4 on main, where HEAD is its own merge-base -----

PREVIOUS = "a" * 40


def test_suite_base_is_the_newest_other_commit_with_a_green_nightly(gate) -> None:
    runs = [
        _run(43),  # HEAD itself compares nothing
        _run(42, sha="b" * 40, conclusion="failure"),
        _run(41, sha="c" * 40, event="push"),
        _run(40, sha=PREVIOUS),
        _run(39, sha="d" * 40),
    ]
    assert gate.resolve_suite_base(HEAD, lambda: runs)[0] == PREVIOUS


@pytest.mark.parametrize("runs", [[], [_run(43)], [_run(42, sha="not-a-sha")]])
def test_no_suite_base_is_named_without_a_green_nightly(gate, runs) -> None:
    base, reason = gate.resolve_suite_base(HEAD, lambda: runs)
    assert base == "" and "no earlier successful scheduled run" in reason


def test_a_failed_suite_base_lookup_names_no_base(gate) -> None:
    def fetch():
        raise urllib.error.URLError("connection refused")

    base, reason = gate.resolve_suite_base(HEAD, fetch)
    assert base == "" and "suite base lookup failed" in reason


# -- the lane split in ci.yml -------------------------------------------------


def test_ci_has_a_pr_lane_and_a_nightly_lane(ci) -> None:
    triggers = ci[True]
    assert set(triggers) == {"push", "pull_request", "merge_group", "schedule", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"]}


def test_nightly_gate_reads_runs_and_nothing_more(ci) -> None:
    job = ci["jobs"]["nightly-gate"]
    assert job["permissions"] == {"contents": "read", "actions": "read"}
    assert "schedule" in job["if"] and "workflow_dispatch" in job["if"]
    assert "tools/ci/nightly_head_gate.py --workflow ci.yml" in job["steps"][-1]["run"]


def test_validate_runs_in_the_pr_lane_on_the_locked_python(ci) -> None:
    job = ci["jobs"]["validate"]
    assert job["strategy"]["matrix"]["python-version"] == [LOCKED_PYTHON]
    assert "pull_request" in job["if"] and "push" in job["if"]
    assert "merge_group" in job["if"]
    assert "schedule" not in job["if"]
    # SonarQube Cloud was dropped (operator decision 2026-12-03): no step may
    # probe or upload to it.
    assert not [s for s in job["steps"] if "sonar" in str(s).lower()]


def test_every_ci_job_runs_the_locked_python(ci) -> None:
    """The organization locks Python 3.12 (Core's toolchain lock); no other leg."""

    text = CI_PATH.read_text(encoding="utf-8")
    pinned = {
        str(step["with"]["python-version"])
        for job in ci["jobs"].values()
        for step in job.get("steps", [])
        if "python-version" in step.get("with", {})
    }
    assert pinned <= {LOCKED_PYTHON, "${{ matrix.python-version }}"}
    assert (
        "-Dsonar" not in text and "SONAR_TOKEN" not in text and "sonarqube-scan-action" not in text
    )


@pytest.mark.parametrize(
    "name", ["release-validation", "graph-live", "full-capability-live", "carrier-live"]
)
def test_live_service_jobs_run_only_in_the_gated_nightly_lane(ci, name) -> None:
    job = ci["jobs"][name]
    assert job["needs"] == "nightly-gate"
    assert job["if"] == "needs.nightly-gate.outputs.should_run == 'true'"


def test_the_nightly_lane_runs_the_strict_release_proof(ci) -> None:
    job = ci["jobs"]["release-validation"]
    assert set(job["services"]) == {"postgres", "redis"}
    env = job["env"]
    assert env["L9_SUITE_PROFILE"] == "ci"
    assert env["L9_SUITE_BASE_REF"] == "${{ needs.nightly-gate.outputs.suite_base }}"
    assert env["L9_SEMANTIC_AUTHORITY_ROOT"] == "build/semantic-authority"
    assert "suite_base" in ci["jobs"]["nightly-gate"]["outputs"]
    # The coverage floor needs the whole suite, so it is held here and nowhere else.
    floors = [name for name, other in ci["jobs"].items() if "fail-under" in str(other)]
    assert floors == ["release-validation"]


@pytest.mark.parametrize("base", ["", None])
def test_the_nightly_release_proof_refuses_an_empty_suite_base(ci, tmp_path, base) -> None:
    """The step stops before make: `make` here would only prove the stub ran."""

    step = next(s for s in ci["jobs"]["release-validation"]["steps"] if "make repo-" in str(s))
    ran = tmp_path / "ran"
    make = tmp_path / "make"
    make.write_text(f"#!/bin/sh\ntouch {ran}\n", encoding="utf-8")
    make.chmod(0o755)

    def exit_status(suite_base: str | None) -> int:
        env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
        if suite_base is not None:
            env["L9_SUITE_BASE_REF"] = suite_base
        command = ["bash", "-e", "-c", step["run"]]
        return subprocess.run(command, env=env, capture_output=True, check=False).returncode

    assert exit_status(base) != 0 and not ran.exists()
    assert exit_status(PREVIOUS) == 0 and ran.exists()


def test_where_the_whole_suite_runs(ci) -> None:
    """Every other pytest call in the workflow names literal test paths."""

    whole = []
    for name, job in ci["jobs"].items():
        for step in job.get("steps", []):
            run = str(step.get("run", ""))
            if "validate_release.sh" in run or "repo-release-validation" in run:
                whole.append(name)
            elif "pytest" in run:
                assert "tests/" in run, (name, step.get("name"))
                assert not re.search(r"(^|\s)tests(\s|$)", run), (name, step.get("name"))
    assert whole == ["release-validation"]


def test_constellation_contract_also_runs_nightly(ci) -> None:
    job = ci["jobs"]["constellation-contract"]
    assert job["needs"] == "nightly-gate"
    # Without a status function a skipped need (the PR lane) would skip the job.
    assert job["if"].startswith("!cancelled() && ")
    assert "needs.nightly-gate.outputs.should_run == 'true'" in job["if"]


def test_constellation_contract_stays_in_the_pr_lane(ci) -> None:
    condition = ci["jobs"]["constellation-contract"]["if"]
    assert "pull_request" in condition and "push" in condition
    assert "merge_group" in condition


def test_constellation_sync_builds_only_the_pinned_sdk(ci) -> None:
    steps = ci["jobs"]["constellation-contract"]["steps"]
    sync = next(step for step in steps if step.get("name") == "Sync the constellation group")
    command = sync["run"]
    assert "--no-build" in command
    assert "--no-binary-package constellation-node-sdk" in command


# -- merge-queue readiness ------------------------------------------------------
# GitHub: "You must use the `merge_group` event to trigger your GitHub Actions
# workflow when a pull request is added to a merge queue" (docs.github.com,
# "Managing a merge queue"). The default-branch ruleset requires the status
# check "Analyze (central Core)", which the organization's required workflow
# org-ci.yml provides from another repository, and every check of the PR lane
# below must also run on the merge group.

WORKFLOWS = CI_PATH.parent
#: Workflow file -> the jobs that run on pull requests and must also run on
#: the merge group commit.
MERGE_QUEUE_LANE = {"ci.yml": ("validate", "constellation-contract")}
REQUIRED_CHECKS = {"Analyze (central Core)"}


def test_the_pr_lane_runs_on_the_merge_group(ci) -> None:
    assert ci[True]["merge_group"] == {"types": ["checks_requested"]}
    for name in MERGE_QUEUE_LANE["ci.yml"]:
        condition = ci["jobs"][name]["if"]
        assert "github.event_name == 'merge_group'" in condition, name


#: Pull-request workflows that provide no required check. A merge queue waits
#: only on required checks, so these keep pull_request-only triggers: two of
#: them are path-filtered, and merge_group has no path filter, so declaring it
#: would run them on every queued merge.
NOT_QUEUE_GATING = {"codeql.yml", "l9-repository-corpus-projection.yml", "typescript-client.yml"}


def test_every_pull_request_workflow_is_either_queue_ready_or_declared_non_gating() -> None:
    """A pull_request workflow without merge_group would stall a queue if it were required.

    Each one is either in the merge-queue lane (declares merge_group) or named
    as non-gating above. A new pull_request workflow must choose one.
    """

    import yaml

    gating = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        triggers = yaml.safe_load(path.read_text(encoding="utf-8")).get(True) or {}
        if isinstance(triggers, dict) and "pull_request" in triggers:
            gating[path.name] = "merge_group" in triggers
    assert set(MERGE_QUEUE_LANE) <= set(gating)
    assert set(gating) == set(MERGE_QUEUE_LANE) | NOT_QUEUE_GATING
    for name in MERGE_QUEUE_LANE:
        assert gating[name], f"{name} must declare merge_group"
    for name in NOT_QUEUE_GATING:
        assert not gating[name], f"{name} declares merge_group; move it to MERGE_QUEUE_LANE"


def test_no_job_here_reads_pull_request_only_context() -> None:
    """github.event.pull_request, HEAD^2 and the PR number do not exist on a merge group."""

    for name in MERGE_QUEUE_LANE:
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        for token in (
            "github.event.pull_request",
            "HEAD^2",
            "github.event.number",
            "github.head_ref",
        ):
            assert token not in text, f"{name} reads {token}"


def test_the_required_check_is_not_defined_in_this_repository() -> None:
    """The required check comes from the organization's org-ci.yml, not from here."""

    import yaml

    names = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job in (yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}).values():
            names.add(str(job.get("name", "")))
    assert not REQUIRED_CHECKS & names
