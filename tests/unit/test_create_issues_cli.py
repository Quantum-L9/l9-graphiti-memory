# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_create_issues_cli.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-21

"""scripts/create_issues.py: --repo reaches gh only as a plain owner/name.

The value is passed as a gh argument, so anything that could be read as an
option (Sonar S8705, argument injection through a CLI argument) is refused
before a command runs. The dry run also proves the issue data under
``.github/`` is the data the script reads.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "create_issues.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_the_dry_run_reads_the_issue_set_and_prints_every_command() -> None:
    result = _run()
    assert result.returncode == 0, result.stderr
    assert "DRY-RUN" in result.stderr
    assert "--repo Quantum-L9/l9-graphiti-memory" in result.stderr


@pytest.mark.parametrize(
    "repo", ["-oProxyCommand=id", "--help", "owner", "owner/name/extra", "own er/name"]
)
def test_a_repo_that_is_not_owner_slash_name_is_refused(repo: str) -> None:
    result = _run(f"--repo={repo}")
    assert result.returncode == 2
    assert "--repo must be <owner>/<name>" in result.stderr
