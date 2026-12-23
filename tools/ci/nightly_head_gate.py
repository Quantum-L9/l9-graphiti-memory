#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/ci/nightly_head_gate.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 1.1.0
#   updated: 2026-12-22

"""Decide whether this firing of the CI nightly lane runs or skips.

`ci.yml` has two lanes. The PR lane (`pull_request`, `push`) runs `validate`
and the constellation contract. The nightly lane (`schedule`,
`workflow_dispatch`) runs release validation, which holds the whole suite, and
the environment-heavy live suites.

A scheduled firing skips only when the commit it would test, `main`'s HEAD,
already has a successful nightly-lane run of the same workflow: nothing changed
since that proof. Every other outcome runs the suite:

- a manual dispatch always runs (someone asked for it);
- no earlier successful nightly run of this commit runs;
- any lookup failure -- no token, an HTTP or network error, an unreadable or
  unexpected response -- runs. An API outage never turns into a skipped proof.

It also names `suite_base`, the commit V-001 compares the collected suite with
(ADR-101 rule 4): the newest other commit whose scheduled run succeeded. On main
HEAD is its own merge-base with origin/main, so without it a lost test would go
unseen. When none is found it is empty, and `release-validation` fails on that.

The lookups are read-only Actions API calls (`actions: read`). The reason is
written to the step outputs and the job summary, so a skip is recorded, never
silent.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from typing import Any

#: Events that run the nightly lane of ci.yml.
NIGHTLY_EVENTS = frozenset({"schedule", "workflow_dispatch"})
DEFAULT_API_URL = "https://api.github.com"
DEFAULT_WORKFLOW = "ci.yml"
REQUEST_TIMEOUT_S = 30


class LookupFailed(RuntimeError):
    """The earlier-run lookup could not produce a trustworthy answer."""


def find_successful_nightly(
    runs: Iterable[Mapping[str, Any]], head_sha: str, current_run_id: int | None
) -> Mapping[str, Any] | None:
    """Return an earlier successful nightly-lane run of ``head_sha``, if any."""

    for run in runs:
        if run.get("id") == current_run_id:
            continue
        if (
            run.get("head_sha") == head_sha
            and run.get("event") in NIGHTLY_EVENTS
            and run.get("status") == "completed"
            and run.get("conclusion") == "success"
        ):
            return run
    return None


def resolve_suite_base(
    head_sha: str, fetch_runs: Callable[[], list[Mapping[str, Any]]]
) -> tuple[str, str]:
    """Return the suite base, or "" when none can be named, and why.

    ``fetch_runs`` lists newest first, the order the Actions API uses.
    """

    try:
        runs = fetch_runs()
    except Exception as exc:  # noqa: BLE001 - no base is named, so the consumer fails closed
        return "", f"suite base lookup failed ({type(exc).__name__}: {exc})"
    for run in runs:
        sha = str(run.get("head_sha") or "")
        if (
            sha != head_sha
            and re.fullmatch(r"[0-9a-f]{40}", sha)
            and run.get("event") == "schedule"
            and run.get("status") == "completed"
            and run.get("conclusion") == "success"
        ):
            return sha, f"suite base {sha[:12]}: the last other commit with a green nightly"
    return "", "no earlier successful scheduled run names a suite base"


def decide(
    event_name: str,
    head_sha: str,
    current_run_id: int | None,
    fetch_runs: Callable[[], list[Mapping[str, Any]]],
) -> tuple[bool, str]:
    """Return whether the nightly lane runs, and why."""

    if event_name != "schedule":
        return True, f"{event_name} firing always runs the nightly lane"
    if not head_sha:
        return True, "head commit unknown; running the nightly lane"
    try:
        runs = fetch_runs()
    except Exception as exc:  # noqa: BLE001 - any lookup failure runs the suite
        return True, (
            f"lookup of earlier nightly runs failed ({type(exc).__name__}: {exc}); "
            "running the nightly lane"
        )
    earlier = find_successful_nightly(runs, head_sha, current_run_id)
    if earlier is None:
        return True, f"no successful nightly run of {head_sha[:12]} yet; running the nightly lane"
    return False, (
        f"{head_sha[:12]} already has a successful nightly run "
        f"({earlier.get('id')}, {earlier.get('event')}, {earlier.get('html_url', 'no url')}); "
        "nothing changed since, so this firing skips the nightly lane"
    )


def fetch_runs_via_api(
    *,
    repository: str,
    workflow: str,
    head_sha: str = "",
    event: str = "",
    token: str | None,
    api_url: str = DEFAULT_API_URL,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> list[Mapping[str, Any]]:
    """List successful runs of ``workflow``, filtered; raise LookupFailed otherwise."""

    if not token:
        raise LookupFailed("no GITHUB_TOKEN to query the Actions API")
    if not repository or "/" not in repository:
        raise LookupFailed(f"repository not resolvable: {repository!r}")
    filters = {"head_sha": head_sha, "event": event, "status": "success", "per_page": 100}
    query = urllib.parse.urlencode({key: value for key, value in filters.items() if value})
    url = (
        f"{api_url.rstrip('/')}/repos/{repository}/actions/workflows/"
        f"{urllib.parse.quote(workflow)}/runs?{query}"
    )
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with opener(request, timeout=REQUEST_TIMEOUT_S) as response:
        payload = json.loads(response.read().decode("utf-8"))
    runs = payload.get("workflow_runs") if isinstance(payload, dict) else None
    if not isinstance(runs, list) or not all(isinstance(run, dict) for run in runs):
        raise LookupFailed("Actions API response has no workflow_runs list")
    return runs


def _write_outputs(should_run: bool, reason: str, suite_base: str, base_reason: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"should_run={'true' if should_run else 'false'}\n")
            handle.write(f"reason={reason}\n")
            handle.write(f"suite_base={suite_base}\n")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        verdict = "runs" if should_run else "skips"
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(f"### Nightly lane {verdict}\n\n{reason}\n\n{base_reason}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    parser.add_argument("--head-sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    parser.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API_URL))
    args = parser.parse_args(argv)

    run_id = int(args.run_id) if args.run_id.isdigit() else None
    fetch = functools.partial(
        fetch_runs_via_api,
        repository=args.repository,
        workflow=args.workflow,
        token=os.environ.get("GITHUB_TOKEN"),
        api_url=args.api_url,
    )
    should_run, reason = decide(
        args.event, args.head_sha, run_id, lambda: fetch(head_sha=args.head_sha)
    )
    suite_base, base_reason = resolve_suite_base(args.head_sha, lambda: fetch(event="schedule"))
    sys.stdout.write(
        json.dumps(
            {
                "should_run": should_run,
                "reason": reason,
                "event": args.event,
                "head_sha": args.head_sha,
                "suite_base": suite_base,
                "suite_base_reason": base_reason,
            },
            indent=2,
        )
        + "\n"
    )
    _write_outputs(should_run, reason, suite_base, base_reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
