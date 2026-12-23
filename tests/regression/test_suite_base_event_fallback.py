"""ADR-104: `repo-suite-base` resolves the V-001 base without origin credentials.

Core's checkout fetches the candidate with a token and then strips it from
origin before any consumer code runs. Once the repository is private, the
recipe's `git fetch origin main` cannot authenticate. These cases build the
same shape locally -- a pull request merge commit checked out shallowly, with
an origin that cannot be read -- and pin what the recipe must do: use the base
commit named in the job's event payload when the checkout holds it, and fail
with the reason when it does not. It never passes without a base.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_MK = REPO_ROOT / "Repo.mk"
EVENT_REF = "refs/l9/suite-base"

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **_GIT_ENV},
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _has_ref(cwd: Path) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", EVENT_REF],
        cwd=cwd,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def _upstream(root: Path) -> dict[str, str]:
    """main=B, a feature commit H on B, and GitHub's merge ref M = merge(B, H)."""

    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("base\n")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "base")
    base = _git(root, "rev-parse", "HEAD")
    _git(root, "switch", "-q", "-c", "feature")
    (root / "b.txt").write_text("feature\n")
    _git(root, "add", "b.txt")
    _git(root, "commit", "-q", "-m", "feature")
    _git(root, "switch", "-q", "--detach", "main")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge", "feature")
    merge = _git(root, "rev-parse", "HEAD")
    _git(root, "update-ref", "refs/pull/1/merge", merge)
    _git(root, "switch", "-q", "main")
    return {"base": base, "merge": merge}


def _candidate(root: Path, upstream: Path, depth: int, origin: str) -> Path:
    """Core's checkout: init, fetch the event revision at ``depth``, detach, reset origin."""

    root.mkdir(parents=True)
    _git(root, "init", "-q")
    _git(root, "remote", "add", "origin", upstream.as_uri())
    _git(root, "fetch", "-q", f"--depth={depth}", "origin", "refs/pull/1/merge")
    _git(root, "checkout", "-q", "--detach", "FETCH_HEAD")
    _git(root, "remote", "set-url", "origin", origin)
    return root


def _suite_base(
    cwd: Path, event: dict[str, object] | None, tmp: Path
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **_GIT_ENV}
    for name in ("L9_SUITE_BASE_REF", "GITHUB_EVENT_PATH"):
        env.pop(name, None)
    if event is not None:
        path = tmp / "event.json"
        path.write_text(json.dumps(event), encoding="utf-8")
        env["GITHUB_EVENT_PATH"] = str(path)
    # The facade's shell, exactly: Makefile sets these and includes Repo.mk.
    return subprocess.run(
        [
            "make",
            "--no-print-directory",
            "--eval=SHELL := /usr/bin/env bash",
            "--eval=.SHELLFLAGS := -eu -o pipefail -c",
            "-f",
            str(REPO_MK),
            "repo-suite-base",
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _unreadable_origin(tmp_path: Path) -> str:
    return (tmp_path / "no-such-origin").as_uri()


def test_event_base_resolves_when_origin_is_unreadable(tmp_path: Path) -> None:
    shas = _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 2, _unreadable_origin(tmp_path))
    event = {"pull_request": {"base": {"ref": "main", "sha": shas["base"]}}}
    result = _suite_base(cand, event, tmp_path)
    assert result.returncode == 0, result.stderr
    assert f"using the event's base commit {shas['base']}" in result.stdout
    assert _git(cand, "rev-parse", EVENT_REF) == shas["base"]
    assert _git(cand, "merge-base", "HEAD", EVENT_REF) == shas["base"]


def test_merge_group_base_is_honoured(tmp_path: Path) -> None:
    shas = _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 2, _unreadable_origin(tmp_path))
    result = _suite_base(cand, {"merge_group": {"base_sha": shas["base"]}}, tmp_path)
    assert result.returncode == 0, result.stderr
    assert _git(cand, "rev-parse", EVENT_REF) == shas["base"]


def test_no_event_base_fails_closed(tmp_path: Path) -> None:
    _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 2, _unreadable_origin(tmp_path))
    result = _suite_base(cand, None, tmp_path)
    assert result.returncode != 0
    assert "event payload names no base commit" in result.stderr
    assert not _has_ref(cand)


def test_malformed_event_base_fails_closed(tmp_path: Path) -> None:
    _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 2, _unreadable_origin(tmp_path))
    result = _suite_base(cand, {"pull_request": {"base": {"sha": "HEAD"}}}, tmp_path)
    assert result.returncode != 0
    assert "event payload names no base commit" in result.stderr


def test_event_base_missing_from_a_depth_one_checkout_fails_closed(tmp_path: Path) -> None:
    shas = _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 1, _unreadable_origin(tmp_path))
    event = {"pull_request": {"base": {"ref": "main", "sha": shas["base"]}}}
    result = _suite_base(cand, event, tmp_path)
    assert result.returncode != 0
    assert f"the event's base commit {shas['base']} is not in this checkout" in result.stderr
    assert not _has_ref(cand)


def test_readable_origin_still_fetches_main_and_clears_a_stale_event_base(tmp_path: Path) -> None:
    shas = _upstream(tmp_path / "up")
    cand = _candidate(tmp_path / "cand", tmp_path / "up", 1, (tmp_path / "up").as_uri())
    _git(cand, "update-ref", EVENT_REF, "HEAD")
    event = {"pull_request": {"base": {"ref": "main", "sha": shas["base"]}}}
    result = _suite_base(cand, event, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "origin/main resolves" in result.stdout
    assert _git(cand, "rev-parse", "origin/main") == shas["base"]
    assert not _has_ref(cand)


def test_release_validation_hands_the_event_base_to_the_release_script() -> None:
    text = REPO_MK.read_text(encoding="utf-8")
    recipe = text.split("repo-release-validation: ", 1)[1].split("\n\n", 1)[0]
    assert recipe.startswith("repo-suite-base ")
    assert "$(SUITE_BASE_EVENT_REF)" in recipe
    assert 'L9_SUITE_BASE_REF="$$ref" bash scripts/validate_release.sh' in recipe
    assert f"SUITE_BASE_EVENT_REF := {EVENT_REF}" in text
