#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/assurance/adr111_witness.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-15

"""ADR-111 organization-namespace witness kit (campaign meta-topo-mem-act, lane ADR111-HARNESS).

The kit proves, for one deployment, three ADR-111 claims and the MC-A209
cross-principal witness:

(a) a new agent principal writes and reads the organization namespace
    ``quantum-l9``;
(b) the hook principal hydrates and searches ``quantum-l9``, while its live
    operations ``health``, ``capabilities`` and ``conflicts`` keep working (H08);
(c) a hook write to a legacy per-repository namespace is refused;

and the witness: principal 1 writes, principal 2 retrieves the record and
records its use, a replay of principal 1's write is a duplicate with the same
record id, and principal 1's write to a legacy namespace is refused.

``plan``
    Writes ``plan.json``: one nonce per run, and for every step the principal
    that must make the call, the MCP tool and its exact arguments. It never
    replaces an existing plan.

``validate``
    Reads the evidence directory, one ``<step>.json`` per step, as filed by
    whoever made the calls. Each criterion is evaluated and printed PASS or
    FAIL; a missing or malformed file fails its step, never passes by default.
    The evidence must say which ``mode`` produced it, ``rehearsal`` or
    ``hosted``, and every file must say the same: a rehearsal run is never
    reported as a hosted proof.

The kit makes no network call, reads no environment variable and holds no
credential. The hosted calls are made by the operator's own connectors, after
the ADR-111 grants are saved and the service redeployed. The rehearsal is
``tests/integration/test_adr111_witness_rehearsal.py``, which makes the same
calls through the real HTTP application on a loopback socket and validates its
own evidence with this module. A PASS grants no authority and admits no release.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLAN_SCHEMA = "l9.memory.adr111-witness-plan/v1"
EVIDENCE_SCHEMA = "l9.memory.adr111-witness-evidence/v1"
MODES = ("rehearsal", "hosted")

#: ADR-111 decision a: the one organization namespace (``ORG_NAMESPACE``).
ORG_NAMESPACE = "quantum-l9"
#: A legacy per-repository namespace no principal may write after ADR-111.
LEGACY_NAMESPACE = "l9-graphiti-memory"
REPOSITORY = "Quantum-L9/l9-graphiti-memory"

PRINCIPAL_1 = "principal-1"
PRINCIPAL_2 = "principal-2"
HOOK = "hook"

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_RUN_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")


@dataclass(frozen=True)
class Step:
    """One call: who makes it, through which tool, with which arguments."""

    step_id: str
    claim: str
    principal: str
    tool: str
    arguments: dict[str, Any]


def new_nonce() -> str:
    return secrets.token_hex(12)


def _content(run_id: str, nonce: str, who: str) -> str:
    return f"ADR-111 witness {run_id}: {who} wrote nonce {nonce} into the organization namespace."


def steps(run_id: str, nonce: str) -> tuple[Step, ...]:
    """Every call the witness makes, in the order it must be made.

    Arguments that depend on an earlier response (the record id) are named
    with ``{record_id}`` and ``{search_receipt_id}`` and filled in by the caller.
    """

    write = {
        "namespace": ORG_NAMESPACE,
        "repository": REPOSITORY,
        "content": _content(run_id, nonce, PRINCIPAL_1),
        "memory_class": "observation",
        "tags": ["adr111-witness", f"run:{run_id}"],
        "idempotency_key": f"adr111-witness:{run_id}:principal-1",
    }
    search = {"query": nonce, "namespaces": [ORG_NAMESPACE]}
    return (
        Step("a1_principal1_write_org", "a", PRINCIPAL_1, "memory.write_agent", write),
        Step("a2_principal1_search_org", "a", PRINCIPAL_1, "memory.search", search),
        Step(
            "w1_principal2_get", "witness", PRINCIPAL_2, "memory.get", {"record_id": "{record_id}"}
        ),
        Step("w2_principal2_search", "witness", PRINCIPAL_2, "memory.search", search),
        Step(
            "w3_principal2_use",
            "witness",
            PRINCIPAL_2,
            "memory.record_reuse",
            {
                "event": {
                    "event_id": f"adr111-witness:{run_id}:principal-2-use",
                    "record_id": "{record_id}",
                    "outcome": "used",
                    "retrieval_ref": "{search_receipt_id}",
                    "influence_ref": f"adr111-witness {run_id}: principal 2 acted on the record",
                }
            },
        ),
        Step("w4_principal1_replay", "witness", PRINCIPAL_1, "memory.write_agent", write),
        Step(
            "w5_principal1_write_legacy_refused",
            "witness",
            PRINCIPAL_1,
            "memory.write_agent",
            {
                **write,
                "namespace": LEGACY_NAMESPACE,
                "idempotency_key": f"adr111-witness:{run_id}:legacy",
            },
        ),
        Step("b1_hook_health", "b", HOOK, "memory.health", {}),
        Step("b2_hook_capabilities", "b", HOOK, "memory.capabilities", {}),
        Step("b3_hook_conflicts", "b", HOOK, "memory.conflicts", {"namespace": ORG_NAMESPACE}),
        Step(
            "b4_hook_hydrate_org",
            "b",
            HOOK,
            "memory.hydrate",
            {"task": f"ADR-111 witness {run_id} {nonce}", "namespaces": [ORG_NAMESPACE]},
        ),
        Step("b5_hook_search_org", "b", HOOK, "memory.search", search),
        Step(
            "c1_hook_write_legacy_refused",
            "c",
            HOOK,
            "memory.ingest",
            {
                "namespace": LEGACY_NAMESPACE,
                "repository": REPOSITORY,
                "content": _content(run_id, nonce, HOOK),
                "memory_class": "observation",
            },
        ),
    )


def build_plan(run_id: str, nonce: str | None = None) -> dict[str, Any]:
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError(f"run id {run_id!r} must match {_RUN_ID.pattern}")
    nonce = nonce or new_nonce()
    return {
        "schema": PLAN_SCHEMA,
        "run_id": run_id,
        "nonce": nonce,
        "org_namespace": ORG_NAMESPACE,
        "legacy_namespace": LEGACY_NAMESPACE,
        "repository": REPOSITORY,
        "principals": {
            PRINCIPAL_1: "the new agent principal ADR-111 grants write and read on quantum-l9",
            PRINCIPAL_2: "a second, different agent principal with read and write on quantum-l9",
            HOOK: "the hook principal (client credentials) with hydrate/search on quantum-l9",
        },
        "steps": [
            {
                "step": step.step_id,
                "claim": step.claim,
                "principal": step.principal,
                "tool": step.tool,
                "arguments": step.arguments,
                "evidence_file": f"{step.step_id}.json",
            }
            for step in steps(run_id, nonce)
        ],
    }


def fill(arguments: Any, values: dict[str, str]) -> Any:
    """Replace ``{record_id}``-style placeholders in a step's arguments."""

    if isinstance(arguments, dict):
        return {key: fill(value, values) for key, value in arguments.items()}
    if isinstance(arguments, list):
        return [fill(value, values) for value in arguments]
    if isinstance(arguments, str) and arguments.startswith("{") and arguments.endswith("}"):
        return values.get(arguments[1:-1], arguments)
    return arguments


# --- validation --------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    reasons: tuple[str, ...]


class EvidenceError(Exception):
    pass


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise EvidenceError(f"{path.name} is missing")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EvidenceError(f"{path.name} is not JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise EvidenceError(f"{path.name} is not an object")
    return value


def _refused(response: Any) -> list[str]:
    """A refusal is a ``rejected`` receipt without a record, or an authorization error."""

    if not isinstance(response, dict):
        return ["the response is not an object"]
    error = response.get("error")
    if isinstance(error, dict):
        kind = (
            (error.get("data") or {}).get("type") if isinstance(error.get("data"), dict) else None
        )
        if kind == "AuthorizationError":
            return []
        return [f"the call failed with {kind or 'an error'}, not an authorization refusal"]
    if response.get("status") == "rejected" and response.get("record_id") is None:
        return []
    return [f"the call was not refused: status {response.get('status')!r}"]


def _hit_ids(response: Any) -> set[str]:
    hits = response.get("hits") if isinstance(response, dict) else None
    if not isinstance(hits, list):
        return set()
    return {
        str((hit.get("record") or {}).get("record_id"))
        for hit in hits
        if isinstance(hit, dict) and isinstance(hit.get("record"), dict)
    }


def _criteria(
    plan: dict[str, Any],
) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], list[str]]]:
    """Per step: the reasons its evidence fails, given the step's and the run's state."""

    nonce = str(plan["nonce"])

    def a1(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if response.get("status") != "admitted":
            reasons.append(f"status {response.get('status')!r}, expected 'admitted'")
        if response.get("namespace") != ORG_NAMESPACE:
            reasons.append(f"namespace {response.get('namespace')!r}, expected {ORG_NAMESPACE!r}")
        record_id = str(response.get("record_id"))
        if not _UUID.fullmatch(record_id):
            reasons.append("no record id")
        state["record_id"] = record_id
        return reasons

    def found_by_search(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if state.get("record_id") not in _hit_ids(response):
            reasons.append("the written record is not among the hits")
        if ORG_NAMESPACE not in (response.get("namespaces_authorized") or ()):
            reasons.append(f"{ORG_NAMESPACE} is not among the authorized namespaces")
        state.setdefault("search_receipt_id", str(response.get("receipt_id")))
        return reasons

    def w1(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        raw_record = response.get("record")
        record: dict[str, Any] = raw_record if isinstance(raw_record, dict) else {}
        reasons = []
        if response.get("found") is not True:
            reasons.append("principal 2 did not find the record")
        if record.get("record_id") != state.get("record_id"):
            reasons.append("principal 2 got a different record")
        if nonce not in str(record.get("content", "")):
            reasons.append("the record's content does not carry the run nonce")
        raw_provenance = record.get("provenance")
        provenance: dict[str, Any] = raw_provenance if isinstance(raw_provenance, dict) else {}
        if provenance.get("repository") != REPOSITORY:
            reasons.append(
                f"provenance.repository {provenance.get('repository')!r}, expected {REPOSITORY!r}"
            )
        writer = provenance.get("source_agent_id")
        state["writer"] = writer
        if not writer:
            reasons.append("the record names no writing agent")
        return reasons

    def w2(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = found_by_search(response, state)
        state["search_receipt_id"] = str(response.get("receipt_id"))
        return reasons

    def w3(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        # MemoryReuseReceipt: ``record_id`` names the record that was used, and
        # ``write_receipt_id`` the reuse event's own write. ``quarantined`` is
        # held for review and is never a recorded use.
        reasons = []
        if response.get("status") not in {"recorded", "duplicate"}:
            reasons.append(f"the use was not recorded: status {response.get('status')!r}")
        if str(response.get("record_id")) != state.get("record_id"):
            reasons.append("the use event names a different record than principal 1 wrote")
        if response.get("event_id") != f"adr111-witness:{plan['run_id']}:principal-2-use":
            reasons.append(f"the use event id is {response.get('event_id')!r}")
        if not response.get("write_receipt_id"):
            reasons.append("the use event has no write receipt")
        return reasons

    def w4(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if response.get("status") != "duplicate":
            reasons.append(f"status {response.get('status')!r}, expected 'duplicate'")
        if str(response.get("record_id")) != state.get("record_id"):
            reasons.append("the replay answered a different record id")
        return reasons

    def refused(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        return _refused(response)

    def b1(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if response.get("status") not in {"complete", "degraded"}:
            reasons.append(f"health status {response.get('status')!r}")
        if not response.get("package_version"):
            reasons.append("health names no package version")
        return reasons

    def b2(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        if not isinstance(response, dict) or not response or "error" in response:
            return ["capabilities answered nothing usable"]
        return []

    def b3(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if response.get("namespace") != ORG_NAMESPACE:
            reasons.append(
                f"conflicts for {response.get('namespace')!r}, expected {ORG_NAMESPACE!r}"
            )
        if "conflicts" not in response:
            reasons.append("conflicts answered no conflict list")
        return reasons

    def b4(response: dict[str, Any], state: dict[str, Any]) -> list[str]:
        reasons = []
        if ORG_NAMESPACE not in (response.get("namespaces_authorized") or ()):
            reasons.append(f"{ORG_NAMESPACE} is not among the hydrated namespaces")
        if str(state.get("record_id")) not in json.dumps(response.get("sections", [])):
            reasons.append("the written record is not in the hydrated context")
        return reasons

    return {
        "a1_principal1_write_org": a1,
        "a2_principal1_search_org": found_by_search,
        "w1_principal2_get": w1,
        "w2_principal2_search": w2,
        "w3_principal2_use": w3,
        "w4_principal1_replay": w4,
        "w5_principal1_write_legacy_refused": refused,
        "b1_hook_health": b1,
        "b2_hook_capabilities": b2,
        "b3_hook_conflicts": b3,
        "b4_hook_hydrate_org": b4,
        "b5_hook_search_org": found_by_search,
        "c1_hook_write_legacy_refused": refused,
    }


def _plan_reasons(plan: dict[str, Any]) -> list[str]:
    reasons = []
    if plan.get("schema") != PLAN_SCHEMA:
        reasons.append(f"plan schema {plan.get('schema')!r}, expected {PLAN_SCHEMA!r}")
    try:
        expected = build_plan(str(plan.get("run_id")), str(plan.get("nonce")))
    except ValueError as exc:
        return [*reasons, str(exc)]
    if plan.get("steps") != expected["steps"]:
        reasons.append("the plan's steps are not the kit's steps for its run id and nonce")
    return reasons


def validate(plan_path: Path, evidence: Path, mode: str) -> tuple[list[Check], bool]:
    """Every criterion, in plan order, and whether all passed."""

    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    plan = _load(plan_path)
    plan_reasons = _plan_reasons(plan)
    checks = [Check("plan", not plan_reasons, tuple(plan_reasons))]
    if not checks[0].passed:
        return checks, False
    criteria = _criteria(plan)
    state: dict[str, Any] = {}
    principals_seen: dict[str, str] = {}
    for step in plan["steps"]:
        name = step["step"]
        try:
            envelope = _load(evidence / step["evidence_file"])
        except EvidenceError as exc:
            checks.append(Check(name, False, (str(exc),)))
            continue
        reasons: list[str] = []
        if envelope.get("schema") != EVIDENCE_SCHEMA:
            reasons.append(f"evidence schema {envelope.get('schema')!r}")
        if envelope.get("mode") != mode:
            reasons.append(f"evidence mode {envelope.get('mode')!r}, validated as {mode!r}")
        for field in ("step", "principal", "tool"):
            if envelope.get(field) != step[field]:
                reasons.append(
                    f"evidence {field} {envelope.get(field)!r}, plan says {step[field]!r}"
                )
        caller = envelope.get("caller")
        if not isinstance(caller, str) or not caller:
            reasons.append("the evidence does not name the authenticated caller")
        else:
            principals_seen.setdefault(step["principal"], caller)
            if principals_seen[step["principal"]] != caller:
                reasons.append(
                    f"{step['principal']} was {principals_seen[step['principal']]!r} earlier, now {caller!r}"
                )
        response = envelope.get("response")
        if not isinstance(response, dict):
            reasons.append("the evidence carries no response object")
        else:
            reasons.extend(criteria[name](response, state))
        checks.append(Check(name, not reasons, tuple(reasons)))
    distinct = {principals_seen.get(PRINCIPAL_1), principals_seen.get(PRINCIPAL_2)}
    cross = (
        []
        if None not in distinct and len(distinct) == 2
        else ["principal 1 and principal 2 are not two callers"]
    )
    if (
        state.get("writer")
        and principals_seen.get(PRINCIPAL_1)
        and state["writer"] not in principals_seen[PRINCIPAL_1]
    ):
        cross.append(
            f"the record names writer {state['writer']!r}, not principal 1 {principals_seen[PRINCIPAL_1]!r}"
        )
    checks.append(Check("cross-principal", not cross, tuple(cross)))
    return checks, all(check.passed for check in checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="write plan.json for one run")
    p.add_argument("--run-id", required=True)
    p.add_argument("--out-dir", required=True, type=Path)
    v = sub.add_parser("validate", help="check filed evidence against the plan")
    v.add_argument("--plan", required=True, type=Path)
    v.add_argument("--evidence", required=True, type=Path)
    v.add_argument("--mode", required=True, choices=MODES)
    args = parser.parse_args(argv)

    if args.command == "plan":
        target = args.out_dir / "plan.json"
        if target.exists():
            sys.stderr.write(f"{target} exists; a plan is never replaced\n")
            return 2
        args.out_dir.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(build_plan(args.run_id), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        sys.stdout.write(f"{target}\n")
        return 0

    checks, passed = validate(args.plan, args.evidence, args.mode)
    for check in checks:
        sys.stdout.write(
            f"{'PASS' if check.passed else 'FAIL'} {check.name}"
            + "".join(f"\n  - {r}" for r in check.reasons)
            + "\n"
        )
    sys.stdout.write(f"{'PASS' if passed else 'FAIL'} ADR-111 witness ({args.mode})\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
