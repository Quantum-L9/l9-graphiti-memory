# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_nightly_maintenance_schedule.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-12-02

"""SP-15 / SP-16: nightly scheduling is 02:00 America/New_York, and the runner
is a caller of the control plane rather than an owner of canonical state."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "nightly-maintenance.yml"
GATE_PATH = ROOT / "tools" / "ci" / "nightly_maintenance_gate.py"
TZ = ZoneInfo("America/New_York")


def _load_gate():
    spec = importlib.util.spec_from_file_location("nightly_gate", GATE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gate():
    return _load_gate()


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


# -- SP-15: the schedule ------------------------------------------------------


def test_no_run_waits_for_a_runner_that_does_not_exist() -> None:
    """ADR-075, amendment 2026-12-23: nothing is scheduled, and a manual run says why it stops."""

    for name in ("nightly-maintenance.yml", "c1-graph-ops.yml"):
        document = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text("utf-8"))
        assert set(document[True]) == {"workflow_dispatch"}, name
        jobs = document["jobs"]
        assert jobs["no-runner"]["runs-on"] == "ubuntu-latest", name
        assert jobs["no-runner"]["steps"][-1]["run"].rstrip().endswith("exit 1"), name
        for job, body in jobs.items():
            if job == "no-runner":
                continue
            needs = body["needs"]
            assert "no-runner" in ([needs] if isinstance(needs, str) else needs), (name, job)
            # A job that runs whatever its needs came to must ask about this one by name.
            condition = str(body.get("if", ""))
            assert "always()" not in condition or "needs.no-runner.result == 'success'" in condition


def test_workflow_declares_the_maintenance_timezone(gate) -> None:
    assert gate.MAINTENANCE_TIMEZONE == "America/New_York"
    assert gate.MAINTENANCE_HOUR == 2


@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        # Standard time: 07:00 UTC is 02:00 EST.
        ("2026-01-15T07:00:00+00:00", True),
        ("2026-01-15T06:00:00+00:00", False),
        # Daylight time: 06:00 UTC is 02:00 EDT.
        ("2026-06-15T06:00:00+00:00", True),
        ("2026-06-15T07:00:00+00:00", False),
    ],
)
def test_exactly_one_firing_is_admitted_per_day(gate, utc: str, expected: bool) -> None:
    should_run, _ = gate.decide(datetime.fromisoformat(utc))
    assert should_run is expected


def test_spring_forward_still_runs_once(gate) -> None:
    """On the date 02:00 local does not exist, the run is not skipped."""

    day = datetime(2026, 3, 8, tzinfo=timezone.utc)
    assert gate.decide(day.replace(hour=6))[0] is False
    should_run, reason = gate.decide(day.replace(hour=7))
    assert should_run is True
    assert "does not exist" in reason


def test_fall_back_runs_once(gate) -> None:
    """On the date 01:00 local happens twice, the run is not duplicated."""

    day = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert gate.decide(day.replace(hour=6))[0] is False
    assert gate.decide(day.replace(hour=7))[0] is True


def test_every_day_of_the_year_admits_exactly_one_run(gate) -> None:
    """SP-15 as a property, not a spot check: 365 days, one run each."""

    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for offset in range(365):
        day = start + timedelta(days=offset)
        admitted = [hour for hour in (6, 7) if gate.decide(day.replace(hour=hour))[0]]
        local_date = day.replace(hour=7).astimezone(TZ).date()
        assert len(admitted) == 1, f"{local_date}: admitted firings {admitted}"


def test_gate_reports_its_decision_as_json(tmp_path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(GATE_PATH),
            "--now",
            "2026-06-15T06:00:00+00:00",
        ],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "GITHUB_OUTPUT": str(tmp_path / "out")},
    )
    assert result.returncode == 0
    assert '"should_run": true' in result.stdout
    assert "should_run=true" in (tmp_path / "out").read_text(encoding="utf-8")


def test_manual_dispatch_bypasses_the_gate(tmp_path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(GATE_PATH),
            "--now",
            "2026-06-15T15:00:00+00:00",
            "--force",
        ],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "GITHUB_OUTPUT": str(tmp_path / "out")},
    )
    assert result.returncode == 0
    assert '"should_run": true' in result.stdout


# -- SP-16: the runner is a caller, not an owner ------------------------------


def _job(workflow: dict) -> dict:
    return workflow["jobs"]["maintain"]


def test_workflow_runs_on_the_c1_runner(workflow) -> None:
    """D-MAINT (Q3): the work l9-deploy takes over runs inside the release container."""

    job = _job(workflow)
    assert job["runs-on"] == ["self-hosted", "l9-memory"]
    steps = job["steps"]
    run_step = next(
        step
        for step in steps
        if step.get("name") == "Run canonical memory maintenance in the release container"
    )
    body = run_step["run"]
    assert "docker exec" in body
    assert "--all-granted" in body
    assert "l9-memory" in body
    # The project is deployment configuration, not a name baked into the command.
    assert "l9-graphiti-memory-app-1" not in body
    assert run_step["env"]["PROJECT"].startswith("${{ inputs.project")


def test_workflow_holds_no_database_credential(workflow) -> None:
    """The store publishes no port; only the C1 release container reaches it."""

    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "L9_MEMORY_POSTGRES_DSN" not in text
    assert "secrets.L9_MEMORY_POSTGRES_DSN" not in text


def test_workflow_grants_only_maintain_authority(workflow) -> None:
    """SP-10 at the deployment boundary: no write, promote, or admin grant."""

    steps = _job(workflow)["steps"]
    run_step = next(
        step
        for step in steps
        if step.get("name") == "Run canonical memory maintenance in the release container"
    )
    env = run_step["env"]
    assert "L9_MEMORY_MAINTENANCE_GRANTS" in env["GRANTS"]
    for forbidden in (
        "L9_MEMORY_LOCAL_WRITE_NAMESPACES",
        "L9_MEMORY_LOCAL_PROMOTE_NAMESPACES",
        "L9_MEMORY_LOCAL_IS_ADMIN",
    ):
        assert forbidden not in env


def test_workflow_never_owns_or_synchronizes_a_database_file(workflow) -> None:
    """SP-16: no DB file is created, cached, uploaded, downloaded, or committed."""

    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    forbidden_markers = (
        "L9_MEMORY_DATABASE_PATH",
        "memory.sqlite3",
        ".sqlite",
        "sqlite3 ",
        "download-artifact",
        "actions/cache",
        "git push",
        "git commit",
        "rsync",
        "scp ",
    )
    for marker in forbidden_markers:
        assert marker not in text, f"workflow must not reference {marker!r}"

    steps = _job(workflow)["steps"]
    # The receipt is uploaded by the C1 run that owns the execution.
    uploads = [step for step in steps if "upload-artifact" in str(step.get("uses", ""))]
    assert len(uploads) == 1
    assert uploads[0]["with"]["retention-days"] == 90


def test_workflow_is_least_privilege_and_serialized(workflow) -> None:
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"]["group"] == "nightly-memory-maintenance"
    assert workflow["concurrency"]["cancel-in-progress"] is False
    assert _job(workflow)["timeout-minutes"] == 30


def test_workflow_carries_a_run_identity(workflow) -> None:
    steps = _job(workflow)["steps"]
    run_step = next(
        step
        for step in steps
        if step.get("name") == "Run canonical memory maintenance in the release container"
    )
    # Bound as an environment variable, not expanded into the script.
    assert run_step["env"]["RUN_ID"] == "${{ github.run_id }}"
    assert "${RUN_ID}" in run_step["run"]


def test_no_workflow_expression_is_expanded_inside_a_run_body(workflow) -> None:
    """githubactions:S7630 — a dispatch input expanded in a run block is shell.

    workflow_dispatch inputs come from whoever triggers the run, so binding
    them to environment variables is what keeps them data instead of code.
    """

    offenders: list[tuple[str, list[str]]] = []
    for step in _job(workflow)["steps"]:
        body = step.get("run")
        if body and "${{" in body:
            offenders.append((step.get("name", "<unnamed>"), re.findall(r"\$\{\{[^}]*\}\}", body)))

    assert offenders == []


def test_dispatch_inputs_reach_the_script_only_through_env(workflow) -> None:
    run_step = next(
        step
        for step in _job(workflow)["steps"]
        if step.get("name") == "Run canonical memory maintenance in the release container"
    )
    env = run_step["env"]

    assert env["INPUT_NAMESPACE"] == "${{ inputs.namespace }}"
    assert env["INPUT_APPLY"] == "${{ inputs.apply }}"
    # Referenced as shell variables, so their contents are never parsed as code.
    assert "${INPUT_NAMESPACE:-" in run_step["run"]
    assert "${INPUT_APPLY}" in run_step["run"]


def test_unattended_run_is_a_dry_run_and_apply_requires_a_backup(workflow) -> None:
    """One schedule, the principal's grants, and no apply without a backup id."""

    steps = _job(workflow)["steps"]
    run_step = next(
        step
        for step in steps
        if step.get("name") == "Run canonical memory maintenance in the release container"
    )
    body = run_step["run"]
    env = run_step["env"]
    assert "--group-id" not in body
    assert "for ns in" not in body
    assert "refusing to apply without a verified backup id" in body
    assert body.index("refusing to apply without a verified backup id") < body.index("APPLY=true")
    assert "L9_MEMORY_MAINTENANCE_GRANTS" in env["GRANTS"]
    assert "L9_MEMORY_MAINTENANCE_NAMESPACES" in env["NAMESPACE"]
    assert env["GRANTS"] != env["NAMESPACE"]
    assert workflow[True]["workflow_dispatch"]["inputs"]["apply"]["default"] is False
    assert workflow[True]["workflow_dispatch"]["inputs"]["namespace"]["required"] is False
    runbook = (ROOT / "RUNBOOK.md").read_text(encoding="utf-8")
    assert "L9_MEMORY_MAINTENANCE_GRANTS" in runbook
    assert "narrowing override" in runbook
    assert "Scheduled runs apply." not in runbook
