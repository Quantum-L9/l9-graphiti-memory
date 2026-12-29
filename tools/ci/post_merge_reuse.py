#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/ci/post_merge_reuse.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-29

"""Which PR-lane jobs did the pull request already pass on this exact tree?

Called by the `reuse` job of `.github/workflows/ci.yml` on a push to main. A job
that is `proven` is skipped on that push; every other answer is `run`. Writes
`<job>=proven|run`, `<job>-pull` and `<job>-run` to `$GITHUB_OUTPUT`, and the
evidence to the job summary, so a skip is recorded, never silent.

`proven` needs all of:

- the push carried one commit, and it is the landing of one merged pull request
  from this repository into the pushed branch (`merge_commit_sha` is the pushed
  commit);
- the pushed commit's tree is that pull request head's tree;
- the head already contained the branch's previous tip. The pull request run
  tested GitHub's merge of the head into the base of that moment; a head that
  contains the previous tip contains every earlier base, so that merge had the
  head's tree, and `tools/ci/pr_tests.py` measured the change from the same base;
- a successful `pull_request` run of this workflow at that head, from this
  repository, in which the same job (by name) and each of its steps succeeded.
  A step in `CHOSEN_BY_THE_CHANGE` may also be skipped there: the same change
  from the same base skips it on the push as well.

Anything else, an unreadable answer or an API error included, is `run`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from typing import Any

WORKFLOW = "ci.yml"
#: ci.yml job -> the names its jobs carry in a run (one per matrix leg).
CHECKS: dict[str, tuple[str, ...]] = {"validate": ("validate (3.12)",)}
#: ci.yml job -> the steps `tools/ci/pr_tests.py` turns on or off for a change.
CHOSEN_BY_THE_CHANGE: dict[str, frozenset[str]] = {
    "validate": frozenset({"Test what the change affects", "Test the workflow files"}),
}
#: ci.yml job -> artifacts of the pull request run that a later job still reads.
ARTIFACTS: dict[str, tuple[str, ...]] = {}
Api = Callable[[str], Any]


class NotProven(Exception):
    """Why a job has to run."""


def gh(path: str) -> Any:
    done = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def landing(api: Api, repo: str, sha: str, before: str, branch: str) -> tuple[int, str]:
    """(pull request, its head) when the push landed exactly that head's tree."""
    commit = api(f"repos/{repo}/git/commits/{sha}")
    if commit["parents"][0]["sha"] != before:
        raise NotProven("the push carried more than the one landing commit")
    for pull in api(f"repos/{repo}/commits/{sha}/pulls"):
        if pull["merge_commit_sha"] != sha or not pull["merged_at"]:
            continue
        if (pull["head"]["repo"] or {}).get("full_name") != repo:
            raise NotProven(f"pull request {pull['number']} comes from a fork")
        if pull["base"]["repo"]["full_name"] != repo or pull["base"]["ref"] != branch:
            raise NotProven(f"pull request {pull['number']} was not into {branch}")
        head = str(pull["head"]["sha"])
        if api(f"repos/{repo}/git/commits/{head}")["tree"]["sha"] != commit["tree"]["sha"]:
            raise NotProven("the landed tree is not the pull request head's tree")
        if api(f"repos/{repo}/compare/{before}...{head}")["behind_by"] != 0:
            raise NotProven("the pull request head did not contain the previous tip")
        return int(pull["number"]), head
    raise NotProven("no pull request landed this commit")


def prove(api: Api, repo: str, check: str, head: str) -> tuple[int, str]:
    """(id, URL) of the pull request run that proves *check*, or ``NotProven``."""
    listing = api(
        f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
        f"?event=pull_request&status=success&head_sha={head}&per_page=5"
    )
    reason = "the pull request has no successful run of this workflow at its head"
    for run in listing["workflow_runs"]:
        try:
            if run["head_sha"] != head or run["event"] != "pull_request":
                raise NotProven("its run is not a pull request run of that head")
            if run["status"] != "completed" or run["conclusion"] != "success":
                raise NotProven(f"its run was {run['conclusion']}")
            if (run["head_repository"] or {}).get("full_name") != repo:
                raise NotProven("its run comes from a fork")
            jobs = api(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
            for name in CHECKS[check]:
                found = [job for job in jobs if job["name"] == name]
                if len(found) != 1:
                    raise NotProven(f"its run has {len(found)} jobs named {name!r}")
                if found[0]["conclusion"] != "success":
                    raise NotProven(f"its job {name!r} was {found[0]['conclusion']}")
                for step in found[0]["steps"]:
                    chosen = step["name"] in CHOSEN_BY_THE_CHANGE.get(check, ())
                    if step["conclusion"] != "success" and not (
                        chosen and step["conclusion"] == "skipped"
                    ):
                        raise NotProven(f"its step {step['name']!r} was {step['conclusion']}")
            for name in ARTIFACTS.get(check, ()):
                kept = api(f"repos/{repo}/actions/runs/{run['id']}/artifacts?name={name}")
                if [item["expired"] for item in kept["artifacts"]] != [False]:
                    raise NotProven(f"its artifact {name!r} is gone")
        except NotProven as exc:
            reason = str(exc)
        else:
            return int(run["id"]), str(run["html_url"])
    raise NotProven(reason)


def decide(api: Api, repo: str, sha: str, before: str, branch: str) -> dict[str, dict[str, str]]:
    """Per job: ``proven`` or ``run``, why, and the pull request and run that prove it."""
    unreadable = (KeyError, IndexError, TypeError, ValueError, OSError, subprocess.SubprocessError)
    try:
        pull, head = landing(api, repo, sha, before, branch)
    except (NotProven, *unreadable) as exc:
        why = str(exc) or type(exc).__name__
        return {check: {"decision": "run", "why": why} for check in CHECKS}
    decisions: dict[str, dict[str, str]] = {}
    for check in CHECKS:
        try:
            run, url = prove(api, repo, check, head)
        except (NotProven, *unreadable) as exc:
            decisions[check] = {"decision": "run", "why": str(exc) or type(exc).__name__}
        else:
            decisions[check] = {
                "decision": "proven",
                "why": f"reused from pull request #{pull} run {run}: {url}",
                "pull": str(pull),
                "run": str(run),
            }
    return decisions


def main() -> int:
    env = os.environ
    decisions = decide(
        gh,
        env["GITHUB_REPOSITORY"],
        env["GITHUB_SHA"],
        env.get("BEFORE_SHA", ""),
        env.get("GITHUB_REF_NAME", ""),
    )
    lines = ["| Job | Decision | Why |", "|---|---|---|"]
    lines += [f"| {check} | {d['decision']} | {d['why']} |" for check, d in decisions.items()]
    sys.stdout.write("\n".join(lines) + "\n")
    if output := env.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            for check, d in decisions.items():
                handle.write(f"{check}={d['decision']}\n")
                handle.write(f"{check}-pull={d.get('pull', '')}\n")
                handle.write(f"{check}-run={d.get('run', '')}\n")
    if summary := env.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
