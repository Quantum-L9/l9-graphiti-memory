# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_environment_gates.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-15

"""Every job bound to the `release` environment is gated in code (MEM-REL-ENV-GATE).

ADR-022's 2026-12-11 amendment leaves required reviewers on `release` to the
repository owner. With no reviewer, the environment admits nothing by itself, so
each job that publishes from it must refuse an unqualified ref on its own:

- ``publish.yml`` uploads to PyPI only on a ``v*`` tag, after
  ``verify_release_admission.py`` checks the default-branch receipt and
  ``release_receipt_check.py upload`` checks PyPI's files against it;
- ``release-container.yml``'s ``release`` job runs only on a ``v*`` tag, after
  the exact-release ``admission`` job;
- ``typescript-client-publish.yml`` publishes only on a ``client-v*`` tag that
  names ``clients/typescript/package.json``'s version.

A new job that uses the environment without a gate fails here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"


def _load(path: Path) -> dict[Any, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _release_jobs() -> list[tuple[str, str, dict[str, Any]]]:
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in (_load(path).get("jobs") or {}).items():
            environment = job.get("environment")
            if isinstance(environment, dict):
                environment = environment.get("name")
            if environment == "release":
                found.append((path.name, name, job))
    return found


def _step_index(steps: list[dict[str, Any]], predicate: Any) -> int:
    for index, step in enumerate(steps):
        if predicate(step):
            return index
    raise AssertionError("step not found")


def test_the_release_environment_jobs_are_exactly_the_three_publishers() -> None:
    assert {(workflow, job) for workflow, job, _ in _release_jobs()} == {
        ("publish.yml", "validate-and-publish"),
        ("release-container.yml", "release"),
        ("typescript-client-publish.yml", "publish"),
    }


def test_pypi_upload_runs_only_on_a_v_tag_after_receipt_admission() -> None:
    job = _load(WORKFLOWS / "publish.yml")["jobs"]["validate-and-publish"]
    steps = job["steps"]
    upload = _step_index(
        steps, lambda s: str(s.get("uses", "")).startswith("pypa/gh-action-pypi-publish@")
    )
    admission = _step_index(steps, lambda s: "verify_release_admission.py" in str(s.get("run", "")))
    digests = _step_index(
        steps, lambda s: "release_receipt_check.py upload" in str(s.get("run", ""))
    )
    assert admission < digests < upload
    for index in (admission, digests, upload):
        condition = str(steps[index].get("if", ""))
        assert "startsWith(github.ref, 'refs/tags/v')" in condition
        assert "startsWith(inputs.release_tag, 'v')" in condition


def test_container_release_runs_only_on_a_v_tag_after_exact_release_admission() -> None:
    jobs = _load(WORKFLOWS / "release-container.yml")["jobs"]
    release = jobs["release"]
    assert "admission" in release["needs"]
    assert "startsWith(github.ref, 'refs/tags/v')" in str(release["if"])
    admission_runs = " ".join(str(step.get("run", "")) for step in jobs["admission"]["steps"])
    assert "verify_release_admission.py" in admission_runs
    assert "refs/tags/v" in admission_runs


def test_client_publish_runs_only_on_a_client_tag_naming_the_package_version() -> None:
    job = _load(WORKFLOWS / "typescript-client-publish.yml")["jobs"]["publish"]
    condition = str(job["if"])
    assert "github.ref_type == 'tag'" in condition
    assert "startsWith(github.ref_name, 'client-v')" in condition
    steps = job["steps"]
    check = _step_index(
        steps, lambda s: 'require("./package.json").version' in str(s.get("run", ""))
    )
    publish = _step_index(steps, lambda s: str(s.get("run", "")).strip() == "npm publish")
    assert check < publish
    assert '"client-v${version}"' in steps[check]["run"]
    assert steps[check]["env"]["TAG"] == "${{ github.ref_name }}"
