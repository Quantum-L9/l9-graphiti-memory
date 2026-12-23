"""Each make phase does one thing, once (issue #404, ADR-104 amendment 2026-12-22).

`make validate` ran the whole suite through scripts/validate_release.sh, so
Core's nightly ran every test twice and its pull-request check would have run
them all. These cases keep the phases apart.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_MK = (REPO_ROOT / "Repo.mk").read_text(encoding="utf-8")
RELEASE = (REPO_ROOT / "scripts" / "validate_release.sh").read_text(encoding="utf-8")
#: What release validation runs that no phase does: the two that need the pinned
#: semantic authority, the benchmark, and the evidence report itself.
RELEASE_ONLY = {
    "validate_product_topology.py",
    "generate_product_manifest.py",
    "benchmark_local.py",
    "generate_validation_evidence.py",
}


def _target(name: str) -> tuple[str, list[str]]:
    """The target's prerequisites and its recipe lines."""

    match = re.search(rf"^{name}:([^#\n]*)##[^\n]*\n((?:\t[^\n]*\n)+)", REPO_MK, re.MULTILINE)
    assert match, f"Repo.mk declares no documented target {name}"
    return match.group(1).strip(), [line.strip() for line in match.group(2).splitlines()]


def _validators(text: str) -> list[str]:
    return re.findall(r"tools/assurance/(\w+\.py)", text)


@pytest.mark.parametrize("name", ["repo-validate", "repo-check"])
def test_the_static_phases_run_no_test_build_or_other_phase(name: str) -> None:
    prerequisites, recipe = _target(name)
    assert prerequisites == ""
    for line in recipe:
        assert not re.search(r"pytest|unittest|benchmark|build|validate_release|\$\(MAKE\)", line)


def test_every_static_validator_is_in_exactly_one_phase() -> None:
    phases = [
        script
        for name in ("repo-validate", "repo-check")
        for script in _validators("\n".join(_target(name)[1]))
    ]
    assert len(phases) == len(set(phases))
    # The public API gate is CI's own; release validation never ran it.
    release = set(_validators(RELEASE)) - RELEASE_ONLY
    assert set(phases) == release | {"check_active_memory_public_api.py"}


def test_the_test_phase_is_the_whole_suite() -> None:
    assert _target("repo-test") == ("", ["pytest -q -p no:cacheprovider"])


def test_release_validation_is_its_own_target_behind_the_suite_base() -> None:
    prerequisites, recipe = _target("repo-release-validation")
    assert prerequisites == "repo-suite-base"
    assert "bash scripts/validate_release.sh" in recipe[-1]
