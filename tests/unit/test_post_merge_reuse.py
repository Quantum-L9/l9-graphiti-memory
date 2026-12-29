"""A push to main skips `validate` only when its pull request passed it on that exact tree."""

from __future__ import annotations

import copy
import importlib.util
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
SCRIPT = ROOT / "tools" / "ci" / "post_merge_reuse.py"
_spec = importlib.util.spec_from_file_location("post_merge_reuse", SCRIPT)
assert _spec is not None and _spec.loader is not None
reuse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reuse)

REPO = "Quantum-L9/l9-graphiti-memory"
LANDED, BEFORE, HEAD = "a" * 40, "b" * 40, "c" * 40
JOB = "validate (3.12)"
CHOSEN = "Test what the change affects"
RUNS = (
    f"repos/{REPO}/actions/workflows/ci.yml/runs"
    f"?event=pull_request&status=success&head_sha={HEAD}&per_page=5"
)
JOBS = f"repos/{REPO}/actions/runs/1/jobs?per_page=100"
PULLS = f"repos/{REPO}/commits/{LANDED}/pulls"
COMPARE = f"repos/{REPO}/compare/{BEFORE}...{HEAD}"


def _world() -> dict[str, Any]:
    """GitHub's answers for a squash merge whose pull request passed on the same tree."""

    return {
        f"repos/{REPO}/git/commits/{LANDED}": {"tree": {"sha": "t"}, "parents": [{"sha": BEFORE}]},
        f"repos/{REPO}/git/commits/{HEAD}": {"tree": {"sha": "t"}, "parents": [{"sha": BEFORE}]},
        PULLS: [
            {
                "number": 7,
                "merge_commit_sha": LANDED,
                "merged_at": "2026-12-29T00:00:00Z",
                "head": {"sha": HEAD, "repo": {"full_name": REPO}},
                "base": {"ref": "main", "repo": {"full_name": REPO}},
            }
        ],
        COMPARE: {"behind_by": 0, "ahead_by": 2},
        RUNS: {
            "workflow_runs": [
                {
                    "id": 1,
                    "html_url": "https://run/1",
                    "head_sha": HEAD,
                    "event": "pull_request",
                    "status": "completed",
                    "conclusion": "success",
                    "head_repository": {"full_name": REPO},
                }
            ]
        },
        JOBS: {
            "jobs": [
                {
                    "name": JOB,
                    "conclusion": "success",
                    "steps": [
                        {"name": "Static checks", "conclusion": "success"},
                        {"name": CHOSEN, "conclusion": "success"},
                        {"name": "Test the workflow files", "conclusion": "skipped"},
                    ],
                },
                {"name": "constellation-contract", "conclusion": "success", "steps": []},
            ]
        },
    }


def _decide(world: dict[str, Any], before: str = BEFORE) -> dict[str, str]:
    return reuse.decide(world.__getitem__, REPO, LANDED, before, "main")["validate"]


def test_a_merge_of_the_tested_tree_is_proven_and_names_its_evidence() -> None:
    decision = _decide(_world())
    assert decision["decision"] == "proven"
    assert decision["pull"] == "7" and decision["run"] == "1"
    assert decision["why"] == "reused from pull request #7 run 1: https://run/1"


def _pull(world: dict[str, Any]) -> dict[str, Any]:
    return world[PULLS][0]


def _run(world: dict[str, Any]) -> dict[str, Any]:
    return world[RUNS]["workflow_runs"][0]


def _job(world: dict[str, Any]) -> dict[str, Any]:
    return world[JOBS]["jobs"][0]


DOUBTS = {
    "a direct push, no pull request": lambda w: w.update({PULLS: []}),
    "a pull request this commit only belongs to": lambda w: _pull(w).update(
        merge_commit_sha="e" * 40
    ),
    "a pull request that is not merged": lambda w: _pull(w).update(merged_at=None),
    "a pull request from a fork": lambda w: _pull(w)["head"].update(repo={"full_name": "x/y"}),
    "a fork that was deleted": lambda w: _pull(w)["head"].update(repo=None),
    "a pull request into another branch": lambda w: _pull(w)["base"].update(ref="release"),
    "a different tree": lambda w: w[f"repos/{REPO}/git/commits/{HEAD}"].update(
        tree={"sha": "other"}
    ),
    "a head behind the previous tip": lambda w: w[COMPARE].update(behind_by=1),
    "no successful run": lambda w: w[RUNS].update(workflow_runs=[]),
    "a run of another head": lambda w: _run(w).update(head_sha="f" * 40),
    "a run of another event": lambda w: _run(w).update(event="push"),
    "a run still going": lambda w: _run(w).update(status="in_progress", conclusion=None),
    "a failed run": lambda w: _run(w).update(conclusion="failure"),
    "a cancelled run": lambda w: _run(w).update(conclusion="cancelled"),
    "a run from a fork": lambda w: _run(w).update(head_repository={"full_name": "x/y"}),
    "a run without the job": lambda w: _job(w).update(name="other"),
    "a job listed twice": lambda w: w[JOBS]["jobs"].append(copy.deepcopy(_job(w))),
    "a skipped job": lambda w: _job(w).update(conclusion="skipped"),
    "a failed job": lambda w: _job(w).update(conclusion="failure"),
    "a failed step": lambda w: _job(w)["steps"][1].update(conclusion="failure"),
    "a skipped step the change does not choose": lambda w: _job(w)["steps"][0].update(
        conclusion="skipped"
    ),
    "an unreadable commit": lambda w: w.update({f"repos/{REPO}/git/commits/{LANDED}": {}}),
    "an unreadable run list": lambda w: w.update({RUNS: {}}),
    "an unreadable job list": lambda w: w.update({JOBS: []}),
    "a missing answer": lambda w: w.pop(COMPARE),
}


@pytest.mark.parametrize("doubt", sorted(DOUBTS))
def test_any_doubt_runs_the_job(doubt: str) -> None:
    world = _world()
    DOUBTS[doubt](world)
    decision = _decide(world)
    assert decision["decision"] == "run", doubt
    assert decision["why"] and "pull" not in decision and "run" not in decision


def test_a_push_of_more_than_the_landing_commit_runs() -> None:
    assert _decide(_world(), before="9" * 40)["decision"] == "run"
    assert _decide(_world(), before="")["decision"] == "run"


def test_an_api_error_runs() -> None:
    def api(path: str) -> Any:
        raise subprocess.CalledProcessError(1, ["gh", "api", path])

    assert reuse.decide(api, REPO, LANDED, BEFORE, "main")["validate"]["decision"] == "run"


def test_a_later_good_run_proves_it_after_an_unusable_one() -> None:
    world = _world()
    bad = dict(_run(world), id=2, head_repository={"full_name": "x/y"})
    world[RUNS]["workflow_runs"].insert(0, bad)
    assert _decide(world)["run"] == "1"


def test_the_script_writes_the_decision_and_its_evidence(tmp_path, monkeypatch) -> None:
    world = _world()
    monkeypatch.setattr(reuse, "gh", world.__getitem__)
    output, summary = tmp_path / "output", tmp_path / "summary"
    for name, value in {
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_SHA": LANDED,
        "BEFORE_SHA": BEFORE,
        "GITHUB_REF_NAME": "main",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }.items():
        monkeypatch.setenv(name, value)
    assert reuse.main() == 0
    assert output.read_text().splitlines() == [
        "validate=proven",
        "validate-pull=7",
        "validate-run=1",
    ]
    assert "reused from pull request #7 run 1" in summary.read_text()

    monkeypatch.setenv("BEFORE_SHA", "")
    output.write_text("")
    assert reuse.main() == 0
    assert output.read_text().splitlines() == ["validate=run", "validate-pull=", "validate-run="]


# -- agreement with ci.yml ------------------------------------------------------


@pytest.fixture(scope="module")
def jobs() -> dict[str, dict[str, Any]]:
    return yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))["jobs"]


def test_the_deciding_job_runs_on_a_push_only_and_reads_nothing_it_may_not(jobs) -> None:
    job = jobs["reuse"]
    assert job["if"] == "github.event_name == 'push'"
    assert job["permissions"] == {"contents": "read", "actions": "read", "pull-requests": "read"}
    assert job["timeout-minutes"] <= 5
    assert "needs" not in job
    assert set(job["outputs"]) == set(reuse.CHECKS)
    for check in reuse.CHECKS:
        assert job["outputs"][check] == f"${{{{ steps.reuse.outputs.{check} }}}}"
    checkout, decide = job["steps"]
    assert checkout["with"] == {"persist-credentials": False}
    assert decide["id"] == "reuse"
    assert decide["run"] == "python3 tools/ci/post_merge_reuse.py"
    # Event data reaches the script through the environment, never the shell text.
    assert decide["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "BEFORE_SHA": "${{ github.event.before }}",
    }
    # No action this workflow did not already pin.
    others = {
        step["uses"]
        for name, other in jobs.items()
        if name != "reuse"
        for step in other.get("steps", [])
        if "uses" in step
    }
    assert checkout["uses"] in others


def test_a_reusable_job_is_gated_on_that_answer_and_runs_on_every_other_event(jobs) -> None:
    for check in reuse.CHECKS:
        job = jobs[check]
        assert job["needs"] == "reuse"
        condition = " ".join(job["if"].split())
        # `reuse` is skipped off a push and leaves its output empty when it fails, so
        # only its `proven` skips the job; `!cancelled()` keeps a skipped need from
        # skipping it.
        assert condition == (
            "!cancelled() && (github.event_name == 'pull_request' || "
            "github.event_name == 'push' || github.event_name == 'merge_group') && "
            f"needs.reuse.outputs.{check} != 'proven'"
        )


def test_no_other_job_is_gated(jobs) -> None:
    """The nightly lane, and the SDK contract job, never depend on the answer."""

    for name, job in jobs.items():
        if name in reuse.CHECKS or name == "reuse":
            continue
        needs = job.get("needs") or []
        assert "reuse" not in ([needs] if isinstance(needs, str) else needs), name
        assert "needs.reuse" not in str(job), name


def test_the_script_names_the_jobs_and_steps_ci_runs(jobs) -> None:
    job = jobs["validate"]
    legs = tuple(f"validate ({version})" for version in job["strategy"]["matrix"]["python-version"])
    assert reuse.CHECKS == {"validate": legs}
    # Every step with a condition is one the change chooses; a new one must be declared.
    conditional = {step["name"] for step in job["steps"] if "if" in step}
    assert conditional == set(reuse.CHOSEN_BY_THE_CHANGE["validate"])
    for step in job["steps"]:
        if "if" in step:
            assert "steps.tests.outputs.scope" in step["if"]
    # A job the pull request lane does not run on a pull request proves nothing.
    assert "github.event_name == 'pull_request'" in job["if"]
    assert reuse.ARTIFACTS == {}
