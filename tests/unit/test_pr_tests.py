"""ci.yml's pull request lane tests what a change can affect (tools/ci/pr_tests.py)."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "ci" / "pr_tests.py"
_spec = importlib.util.spec_from_file_location("pr_tests", SCRIPT)
assert _spec is not None and _spec.loader is not None
pr_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr_tests)

GATE_TEST, PACKET_TEST = pr_tests.SDK_TESTS
SKIP_SDK = [f"--deselect={GATE_TEST}", f"--deselect={PACKET_TEST}"]
FULL = {"mode": "full"}
NONE = {"mode": "none"}
SERVICE = "src/l9_graphite_memory/services/memory_service.py"


def _scoped(*selected: str) -> dict[str, object]:
    return {"mode": "scoped", "selected": list(selected), "argsfile": "/tmp/args"}


@pytest.mark.parametrize(
    ("changed", "core", "sdk", "expected"),
    [
        (["docs/a.md"], NONE, False, ("none", [])),
        ([SERVICE], _scoped("tests/unit/test_a.py"), False, ("affected", ["@/tmp/args"])),
        # The SDK job runs its files, so this lane leaves them out.
        (["uv.lock"], FULL, True, ("bounded", SKIP_SDK)),
        ([GATE_TEST], _scoped(GATE_TEST, "x.py"), True, ("affected", ["@/tmp/args", *SKIP_SDK])),
        ([GATE_TEST], _scoped(GATE_TEST), True, ("none", [])),
        ([".github/workflows/release-container.yml"], FULL, False, ("workflows", [])),
        ([".github/workflows/release.yml", "Repo.mk"], FULL, False, ("bounded", [])),
        # A changed test outside the bounded list still runs.
        (
            ["Repo.mk", "tests/deployment/carrier/test_release_workflow.py"],
            FULL,
            False,
            ("bounded", ["tests/deployment/carrier/test_release_workflow.py"]),
        ),
        (["Repo.mk", "tests/deployment/test_deleted.py"], FULL, False, ("bounded", [])),
        # Core sees only the tests that name a data file, not those that load it.
        (["config/group_registry.yaml"], _scoped("x.py"), False, ("bounded", [])),
        (["src/l9_graphite_memory/resources/a.yaml"], NONE, False, ("bounded", [])),
    ],
)
def test_the_plan_for_a_change(monkeypatch, changed, core, sdk, expected) -> None:
    monkeypatch.chdir(ROOT)
    assert pr_tests.plan(changed, core, sdk) == expected


def test_a_change_to_the_sdk_binding_is_seen(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_new.py").write_text(f"pytest.{pr_tests.SDK_BINDING}\n")
    (tmp_path / "tests/test_other.py").write_text("pass\n")
    assert all(pr_tests.touches_sdk([path]) for path in pr_tests.SDK_PATHS)
    assert pr_tests.touches_sdk(["tests/test_new.py"])
    assert not pr_tests.touches_sdk(["tests/test_other.py", "tests/test_deleted.py", SERVICE])


def _repository(path: Path) -> list[str]:
    """Three commits on main: the lane measures from the right one."""

    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    for name in ("one", "two", "three"):
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", name], check=True)
    log = subprocess.run([*git, "log", "--reverse", "--format=%H"], check=True, capture_output=True)
    return log.stdout.decode().split()


def _main(monkeypatch, path: Path, event: str, payload: dict, selector: str) -> dict[str, str]:
    (path / "event.json").write_text(json.dumps(payload))
    (path / "selector.py").write_text(selector)
    output = path / "output"
    monkeypatch.chdir(path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path / "event.json"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    status = pr_tests.main(["--selector", str(path / "selector.py")])
    assert status == 0
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


#: Stands in for Core's selector: reports the base it was given as the argsfile.
ECHO = (
    "import json, sys\n"
    "base = sys.argv[sys.argv.index('--base') + 1]\n"
    "print(json.dumps({'mode': 'scoped', 'selected': ['x'], 'argsfile': base, 'reason': 'r'}))\n"
)


@pytest.mark.parametrize(
    ("event", "parent"), [("pull_request", 1), ("merge_group", 1), ("push", 0)]
)
def test_the_base_of_each_event(monkeypatch, tmp_path, event, parent) -> None:
    commits = _repository(tmp_path)
    # A synchronize payload also carries `before`: the pull request's own old head.
    outputs = _main(monkeypatch, tmp_path, event, {"before": commits[0]}, ECHO)
    assert outputs == {"sdk": "false", "scope": "affected", "addopts": f"@{commits[parent]}"}


@pytest.mark.parametrize(
    ("payload", "selector"),
    [
        ({"before": "0" * 40}, ECHO),
        ({}, ECHO),
        (None, "raise SystemExit(3)"),
        (None, "print('no')"),
    ],
)
def test_an_undecided_change_gets_the_bounded_list_and_the_sdk_job(
    monkeypatch, tmp_path, payload, selector
) -> None:
    commits = _repository(tmp_path)
    payload = {"before": commits[0]} if payload is None else payload
    outputs = _main(monkeypatch, tmp_path, "push", payload, selector)
    # Whichever job the SDK tests belong to, exactly one of the two runs them.
    left_out = " ".join(SKIP_SDK) if outputs["sdk"] == "true" else ""
    assert outputs["scope"] == "bounded" and outputs["addopts"] == left_out
    assert outputs["sdk"] == ("false" if payload.get("before") == commits[0] else "true")


def test_the_selection_does_not_reach_a_pytest_that_a_test_starts() -> None:
    probe = "import os; from tests import conftest; print('PYTEST_ADDOPTS' in os.environ)"
    env = {**os.environ, "PYTEST_ADDOPTS": "--deselect=x"}
    command = [sys.executable, "-c", probe]
    printed = subprocess.check_output(command, cwd=ROOT, env=env, text=True)
    assert printed.strip() == "False"


# -- agreement with ci.yml ------------------------------------------------------


@pytest.fixture(scope="module")
def steps() -> dict[str, dict]:
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    return {
        step["name"]: step
        for name in ("validate", "constellation-contract")
        for step in jobs[name]["steps"]
        if "name" in step
    }


def _paths(step: dict) -> set[str]:
    return set(re.findall(r"\btests/\S+", step["run"]))


def test_ci_runs_the_lists_this_script_names(steps) -> None:
    affected = steps["Test what the change affects"]
    assert _paths(affected) == set(pr_tests.BOUNDED)
    assert affected["env"]["PYTEST_ADDOPTS"] == "${{ steps.tests.outputs.addopts }}"
    assert _paths(steps["Run the constellation contract tests"]) == set(pr_tests.SDK_TESTS)
    assert "--cov" not in str(steps)


def test_every_test_that_reads_a_workflow_runs_when_only_workflows_change(steps) -> None:
    listed = _paths(steps["Test the workflow files"])
    assert all((ROOT / path).exists() for path in listed)
    readers = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "tests").rglob("test_*.py")
        if re.search(
            r'ROOT / "\.github"|\.github/workflows/\S+\.yml', path.read_text(encoding="utf-8")
        )
    }
    missing = {path for path in readers if not path.startswith(tuple(listed))}
    assert not missing, f"add to ci.yml's 'Test the workflow files' step: {sorted(missing)}"
