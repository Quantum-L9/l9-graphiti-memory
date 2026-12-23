#!/usr/bin/env python3
"""Prove the release-autonomy conditions hold in code (ADR-022 2026-12-15, WP7).

The `release` environment's required reviewer is a recurring manual approval
of every Memory release. It may be removed only when the release path itself
guarantees what that approval was standing in for. This checks each condition
against the workflows and ``.github/release-governance.json``, offline:

1. trusted source identity: a release tag is written only by the release-tag
   App (tag ruleset), and publication checks the tag's author;
2. exact-subject qualification: publication builds the tag's own commit and
   uploads only bytes the default-branch receipt admits for it;
3. authorized tag creation and main-bound publication;
4. least-privilege App permissions;
5. environments and the tag ruleset declared as code, covering every
   environment a workflow names;
6. replay and duplicate-publication safety.

A declared release environment without required reviewers is accepted only when
all six hold. ``--live`` additionally reads back, with GET requests only, what
GitHub holds (the tag ruleset; environments where the token may read them) and
reports each item MATCH, MISSING or UNKNOWN. It never writes.

    python3 scripts/check_release_governance.py [--live] [--json]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
CONFIG = ROOT / ".github" / "release-governance.json"
BINDING_SCRIPT = ROOT / "scripts" / "require_release_tag_on_main.sh"


@dataclass(frozen=True)
class Condition:
    name: str
    holds: bool
    reasons: tuple[str, ...]


def _workflow(name: str) -> dict[Any, Any]:
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise TypeError(f"{name} is not a workflow")
    return document


def _index(steps: list[dict[str, Any]], needle: str, key: str = "run") -> int:
    for position, step in enumerate(steps):
        if needle in str(step.get(key, "")):
            return position
    return -1


def _config(root: Path) -> dict[str, Any]:
    document = json.loads((root / ".github" / "release-governance.json").read_text("utf-8"))
    if document.get("schema") != "l9.memory.release-governance/v1":
        raise ValueError("release-governance.json has an unknown schema")
    return document


def _check(reasons: list[str], ok: bool, reason: str) -> None:
    if not ok:
        reasons.append(reason)


def trusted_source(config: dict[str, Any]) -> Condition:
    r: list[str] = []
    ruleset = config.get("tag_ruleset") or {}
    _check(r, ruleset.get("target") == "tag", "the tag ruleset does not target tags")
    _check(
        r, "refs/tags/v*" in (ruleset.get("include") or []), "the tag ruleset misses refs/tags/v*"
    )
    for rule in ("creation", "update", "deletion"):
        _check(r, rule in (ruleset.get("rules") or []), f"the tag ruleset does not restrict {rule}")
    bypass = ruleset.get("bypass_actors") or []
    _check(
        r,
        len(bypass) == 1 and bypass[0].get("actor_type") == "Integration",
        "the tag ruleset must let the release-tag App alone bypass it",
    )
    script = BINDING_SCRIPT.read_text(encoding="utf-8")
    _check(r, '"${RELEASE_TAG_APP_SLUG}[bot]"' in script, "the tag author is not checked")
    slug = "${{ vars.RELEASE_TAG_APP_SLUG }}"
    publish = _workflow("publish.yml")["jobs"]["validate-and-publish"]["steps"]
    container = _workflow("release-container.yml")["jobs"]["admission"]["steps"]
    for name, steps in (("publish.yml", publish), ("release-container.yml", container)):
        at = _index(steps, "require_release_tag_on_main.sh")
        env = steps[at].get("env", {}) if at >= 0 else {}
        _check(r, env.get("RELEASE_TAG_APP_SLUG") == slug, f"{name} does not check the tag author")
    return Condition("trusted source identity", not r, tuple(r))


def exact_subject() -> Condition:
    r: list[str] = []
    steps = _workflow("publish.yml")["jobs"]["validate-and-publish"]["steps"]
    binding = _index(steps, "require_release_tag_on_main.sh")
    build = _index(steps, "build_release_artifacts.sh")
    admission = _index(steps, "verify_release_admission.py")
    digests = _index(steps, "release_receipt_check.py upload")
    upload = _index(steps, "pypa/gh-action-pypi-publish@", key="uses")
    _check(
        r,
        -1 < binding < build < admission < digests < upload,
        "publish.yml order is not binding < build < admission < digests < upload",
    )
    if binding >= 0:
        _check(
            r,
            'test "$(git rev-parse HEAD)" = "${commit}"' in steps[binding]["run"],
            "publish.yml does not build the tag's own commit",
        )
    if admission >= 0:
        _check(
            r,
            '--source-revision "$(git rev-parse HEAD)"' in steps[admission]["run"],
            "the admission does not name the built commit",
        )
    container = _workflow("release-container.yml")["jobs"]
    runs = " ".join(str(s.get("run", "")) for s in container["admission"]["steps"])
    _check(
        r,
        '--source-revision "$GITHUB_SHA"' in runs,
        "the container admission does not name the run's commit",
    )
    _check(
        r,
        "admission" in container["release"]["needs"],
        "the container release does not need its admission",
    )
    return Condition("exact-subject release qualification", not r, tuple(r))


def authorized_tags(config: dict[str, Any]) -> Condition:
    r: list[str] = []
    job = _workflow("release.yml")["jobs"]["tag"]
    _check(r, job.get("environment") == "release-tag", "the tag job is not bound to release-tag")
    steps = job["steps"]
    _check(
        r,
        "Require this workflow to run from the default branch" in str(steps[0].get("name")),
        "the default-branch guard is not the tag job's first step",
    )
    writers = [s for s in steps if "-X POST" in str(s.get("run", ""))]
    _check(
        r,
        len(writers) == 1
        and writers[0].get("env", {}).get("GH_TOKEN") == "${{ steps.tag-token.outputs.token }}",
        "a ref is written by something other than the release-tag App token",
    )
    policy = ((config.get("environments") or {}).get("release-tag") or {}).get(
        "deployment_branch_policy"
    ) or {}
    _check(
        r,
        policy.get("branches") == ["main"] and not policy.get("tags"),
        "release-tag is not main-only",
    )
    for name, job_name in (
        ("publish.yml", "validate-and-publish"),
        ("release-container.yml", "admission"),
    ):
        steps = _workflow(name)["jobs"][job_name]["steps"]
        _check(
            r,
            _index(steps, "require_release_tag_on_main.sh") >= 0,
            f"{name} does not bind the tag to main",
        )
    return Condition("authorized tag creation and main-bound publication", not r, tuple(r))


def least_privilege(config: dict[str, Any]) -> Condition:
    r: list[str] = []
    job = _workflow("release.yml")["jobs"]["tag"]
    _check(
        r,
        job.get("permissions") == {"contents": "read", "actions": "write"},
        "the tag job token can write the repository",
    )
    token = [
        s
        for s in job["steps"]
        if str(s.get("uses", "")).startswith("actions/create-github-app-token@")
    ]
    if len(token) != 1:
        r.append("the tag job mints no single App token")
    else:
        inputs = token[0].get("with", {})
        perms = {k: v for k, v in inputs.items() if k.startswith("permission-")}
        _check(r, perms == {"permission-contents": "write"}, f"the App token asks for {perms}")
        _check(
            r,
            inputs.get("repositories") == "${{ github.event.repository.name }}",
            "the App token is not scoped to this repository",
        )
    _check(
        r,
        (config.get("app") or {}).get("permissions") == {"contents": "write", "metadata": "read"},
        "the declared App permissions are not contents:write + metadata:read",
    )
    return Condition("least-privilege App permissions", not r, tuple(r))


def declared_as_code(config: dict[str, Any]) -> Condition:
    r: list[str] = []
    declared = set((config.get("environments") or {}).keys())
    used: set[str] = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job in (yaml.safe_load(path.read_text("utf-8")).get("jobs") or {}).values():
            env = job.get("environment")
            env = env.get("name") if isinstance(env, dict) else env
            if isinstance(env, str) and "${{" not in env:
                used.add(env)
    _check(
        r, {"release", "release-tag"} <= used, "the workflows no longer use release and release-tag"
    )
    _check(r, {"release", "release-tag"} <= declared, "release or release-tag is not declared")
    tags = (
        (config["environments"].get("release") or {}).get("deployment_branch_policy") or {}
    ).get("tags") or []
    _check(
        r,
        {"v*.*.*", "client-v*"} <= set(tags),
        "release does not admit exactly the release tag refs",
    )
    _check(
        r,
        not (
            (
                (config["environments"].get("release") or {}).get("deployment_branch_policy") or {}
            ).get("branches")
        ),
        "release admits a branch",
    )
    return Condition("environments and ruleset declared as code", not r, tuple(r))


def replay_safety() -> Condition:
    r: list[str] = []
    publish = _workflow("publish.yml")
    group = str(publish["concurrency"]["group"])
    _check(
        r,
        "inputs.release_tag" in group and "github.ref_name" in group,
        "a tag push and a dispatch do not share one publish group",
    )
    _check(
        r,
        publish["concurrency"].get("cancel-in-progress") is False,
        "a publish can be cancelled mid-upload",
    )
    steps = publish["jobs"]["validate-and-publish"]["steps"]
    upload = steps[_index(steps, "pypa/gh-action-pypi-publish@", key="uses")]
    _check(
        r, upload.get("with", {}).get("skip-existing") is True, "the upload is not skip-existing"
    )
    tag = " ".join(str(s.get("run", "")) for s in _workflow("release.yml")["jobs"]["tag"]["steps"])
    _check(
        r,
        "appeared after the plan; refusing to touch it" in tag,
        "tag creation can overwrite a tag",
    )
    return Condition("replay and duplicate-publication safety", not r, tuple(r))


def evaluate(root: Path = ROOT) -> tuple[list[Condition], Condition]:
    config = _config(root)
    conditions = [
        trusted_source(config),
        exact_subject(),
        authorized_tags(config),
        least_privilege(config),
        declared_as_code(config),
        replay_safety(),
    ]
    reviewers = (config["environments"].get("release") or {}).get("required_reviewers")
    all_hold = all(c.holds for c in conditions)
    # Fail closed: a release environment that is not declared, or whose reviewers are
    # not a list, keeps nothing provable. Reviewers kept is always acceptable; no
    # reviewers is acceptable only while every condition holds.
    if not isinstance(reviewers, list):
        reasons: tuple[str, ...] = ("release declares no required_reviewers list",)
    elif not reviewers and not all_hold:
        reasons = ("release declares no reviewers while a condition fails",)
    else:
        reasons = ()
    approval = Condition("the release approval may be removed", not reasons, reasons)
    return conditions, approval


def _get(path: str) -> tuple[int, Any]:
    result = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return result.returncode, (result.stderr or result.stdout).strip()[:200]
    return 0, json.loads(result.stdout)


def live(config: dict[str, Any]) -> list[tuple[str, str, str]]:
    """GET-only read-back of what GitHub holds: (item, MATCH|MISSING|UNKNOWN, detail)."""
    repo = config["repository"]
    rows: list[tuple[str, str, str]] = []
    code, rulesets = _get(f"repos/{repo}/rulesets?includes_parents=true")
    if code:
        rows.append(("tag ruleset", "UNKNOWN", str(rulesets)))
    else:
        tags = [
            s for s in rulesets if s.get("target") == "tag" and s.get("enforcement") == "active"
        ]
        rows.append(
            (
                "tag ruleset",
                "MATCH" if tags else "MISSING",
                ", ".join(s["name"] for s in tags) or "no active tag ruleset",
            )
        )
    for name in config["environments"]:
        code, env = _get(f"repos/{repo}/environments/{name}")
        if code:
            rows.append((f"environment {name}", "UNKNOWN", str(env)))
            continue
        reviewers = [
            r for rule in env.get("protection_rules", []) for r in rule.get("reviewers", [])
        ]
        wanted = config["environments"][name]["required_reviewers"]
        rows.append(
            (
                f"environment {name}",
                "MATCH" if (not reviewers) == (not wanted) else "MISSING",
                f"{len(reviewers)} required reviewer(s)",
            )
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--live", action="store_true", help="also read back GitHub's state (GET only)"
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    conditions, approval = evaluate()
    rows = live(_config(ROOT)) if args.live else []
    # Live: anything GitHub does not hold as declared, or that cannot be read, is not proven.
    passed = (
        all(c.holds for c in conditions)
        and approval.holds
        and all(state == "MATCH" for _, state, _ in rows)
    )
    if args.json:
        sys.stdout.write(
            json.dumps(
                {
                    "conditions": [
                        {"name": c.name, "holds": c.holds, "reasons": list(c.reasons)}
                        for c in [*conditions, approval]
                    ],
                    "live": [{"item": i, "state": s, "detail": d} for i, s, d in rows],
                    "passed": passed,
                },
                indent=2,
            )
            + "\n"
        )
    else:
        for c in [*conditions, approval]:
            sys.stdout.write(
                f"{'HOLDS' if c.holds else 'FAILS'} {c.name}"
                + "".join(f"\n  - {x}" for x in c.reasons)
                + "\n"
            )
        for item, state, detail in rows:
            sys.stdout.write(f"{state} {item}: {detail}\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
