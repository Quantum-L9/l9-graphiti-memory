#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/assurance/adr111_witness.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-23

"""ADR-111 organization-namespace witness kit (campaign meta-topo-mem-act, lane ADR111-HARNESS).

The kit proves, for one deployment, three ADR-111 claims and the MC-A209
cross-principal witness:

(a) a new agent principal writes and reads the organization namespace
    ``quantum-l9``;
(b) the hook principal hydrates and searches ``quantum-l9``, while ``health``,
    ``capabilities`` and ``conflicts`` keep answering on the deployment (H08).
    Principal 1 asks those three: the hook binding ADR-111 records does not
    admit them, so the kit does not claim that the hook can call them;
(c) a hook write to a legacy per-repository namespace is refused because the
    namespace is outside its write grant, and for no other reason;

and the witness: principal 1 writes, principal 2 retrieves the record and
records its use, a replay of principal 1's write is a duplicate with the same
record id, and principal 1's write to a legacy namespace is refused by the same
namespace decision.

``plan``
    Writes ``plan.json``: one nonce per run, and for every step the principal
    that must make the call, the MCP tool and its exact arguments. It never
    replaces an existing plan.

``validate``
    Reads the evidence directory, one ``<step>.json`` per step, as filed by
    whoever made the calls. Each criterion is evaluated and printed PASS or
    FAIL; a missing or malformed file fails its step, never passes by default.
    A step passes only on the planned call: the planned arguments, and the
    planned caller where the server's answer names one. An error is never an
    answer, and never a namespace refusal.
    The evidence must say which ``mode`` produced it, ``rehearsal`` or
    ``hosted``, and every file must say the same: a rehearsal run is never
    reported as a hosted proof.

What the kit cannot prove, it prints. A write receipt names the principal the
server judged, and a search or hydrate result names the agent it was served to.
No other answer names its caller, so for those steps the output says that the
caller is attested by whoever filed the evidence.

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
from dataclasses import dataclass, field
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

#: ``authorization.principal_id`` of every hook principal starts with this (ADR-108).
HOOK_PRINCIPAL_PREFIX = "hook-surface:"
#: The filed ``caller`` of a hook step is ``hook:<client>``; an agent's is its actor id.
HOOK_CALLER_PREFIX = "hook:"
#: Tools whose receipt names the principal the server judged.
WRITE_TOOLS = frozenset({"memory.write_agent", "memory.ingest"})
#: Tools whose result names the agent it was served to, or null for a hook.
READ_TOOLS = frozenset({"memory.search", "memory.hydrate"})
#: Health states that are an answer: ``complete``, and ``partial``, which the
#: server reports when a projection is unhealthy and the store still serves.
#: ``failed`` (the store is unhealthy) is not an answer that anything works.
HEALTH_ANSWERS = ("complete", "partial")

#: What a PASS leaves to the word of whoever filed the evidence, by tool.
_ATTESTED = "attested by the filer, not proven: "
NO_CALLER = _ATTESTED + "this answer does not name its caller"
NO_CALLER_NO_RUN = _ATTESTED + "this answer names neither its caller nor this run"
NO_HOOK = _ATTESTED + "this answer rules out both agents, but does not name the hook"
#: Tools whose answer carries nothing the plan put into the call.
RUN_FREE_TOOLS = frozenset({"memory.health", "memory.capabilities", "memory.conflicts"})

_NONCE = re.compile(r"^[0-9a-f]{24}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_RUN_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
#: The principal a server message quotes, also where ``repr`` escaped the quotes.
_SUBJECT = re.compile(r"""principal \\?(['"]).*?\1""")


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
        Step("b1_principal1_health", "b", PRINCIPAL_1, "memory.health", {}),
        Step("b2_principal1_capabilities", "b", PRINCIPAL_1, "memory.capabilities", {}),
        Step(
            "b3_principal1_conflicts",
            "b",
            PRINCIPAL_1,
            "memory.conflicts",
            {"namespace": ORG_NAMESPACE},
        ),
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
                # A class ADR-111 binds to the hook. Any other class is refused
                # by the hook envelope before the namespace is judged.
                "memory_class": "semantic",
                "idempotency_key": f"adr111-witness:{run_id}:hook-legacy",
            },
        ),
    )


def build_plan(run_id: str, nonce: str | None = None) -> dict[str, Any]:
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError(f"run id {run_id!r} must match {_RUN_ID.pattern}")
    nonce = new_nonce() if nonce is None else nonce
    if not _NONCE.fullmatch(nonce):
        raise ValueError(f"nonce {nonce!r} must match {_NONCE.pattern}")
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
            HOOK: "the hook principal (client credentials) under the binding ADR-111 records",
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


class EvidenceError(Exception):
    pass


def fill(arguments: Any, values: dict[str, str]) -> Any:
    """Replace ``{record_id}``-style placeholders in a step's arguments.

    A placeholder no earlier answer supplied is an error: a call whose
    arguments are unknown can be neither made nor judged.
    """

    if isinstance(arguments, dict):
        return {key: fill(value, values) for key, value in arguments.items()}
    placeholder = _PLACEHOLDER.fullmatch(arguments) if isinstance(arguments, str) else None
    if placeholder is None:
        return arguments
    if placeholder[1] not in values:
        raise EvidenceError(f"no earlier answer gave the {arguments} this step needs")
    return values[placeholder[1]]


# --- validation --------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    """One verdict. ``notes`` say what a PASS does not prove."""

    name: str
    passed: bool
    reasons: tuple[str, ...]
    notes: tuple[str, ...] = ()


@dataclass
class Run:
    """What the earlier steps established, which later steps are judged against."""

    run_id: str
    nonce: str
    #: ``record_id`` and ``search_receipt_id``, as the server returned them.
    values: dict[str, str] = field(default_factory=dict)
    #: The first ``caller`` filed for each principal, in plan order.
    callers: dict[str, str] = field(default_factory=dict)
    #: ``authorization.principal_id`` the server judged for principal 1.
    judged_principal: str | None = None
    #: ``provenance.source_agent_id`` of the record principal 2 retrieved.
    writer: str | None = None
    notes: list[str] = field(default_factory=list)

    def is_written_record(self, record_id: Any) -> bool:
        """Whether this is the record ``a1`` wrote. Never, when ``a1`` gave none."""

        return "record_id" in self.values and record_id == self.values["record_id"]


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


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _differs(what: str, found: Any, expected: Any) -> list[str]:
    """One reason when ``found`` is not ``expected``; ``0`` and ``1`` are not booleans."""

    if type(found) is type(expected) and found == expected:
        return []
    return [f"{what} {found!r}, expected {expected!r}"]


# Who made the call.


def _filed_caller(principal: str, caller: Any, run: Run) -> list[str]:
    """The caller the filer names: one per principal, never shared, never the wrong kind."""

    if not isinstance(caller, str) or not caller:
        return ["the evidence does not name the authenticated caller"]
    reasons = []
    if caller.startswith(HOOK_CALLER_PREFIX) != (principal == HOOK):
        kind = "a hook:<client>" if principal == HOOK else "an agent"
        reasons.append(f"caller {caller!r} is not {kind}, but the step is {principal}'s")
    reasons += _differs(f"{principal}'s caller", caller, run.callers.setdefault(principal, caller))
    # The first principal to use a caller owns it; a later one is borrowing it.
    owner = next((who for who, seen in run.callers.items() if seen == caller), principal)
    if owner != principal:
        reasons.append(f"caller {caller!r} is also {owner}'s caller")
    return reasons


def _named_caller(
    step: dict[str, Any], caller: Any, response: dict[str, Any], run: Run
) -> list[str]:
    """The caller the server itself names, judged where its answer carries one.

    A reason never prints ``principal_id``: for an agent it is an OAuth subject.
    """

    hook = step["principal"] == HOOK
    if step["tool"] in WRITE_TOOLS:
        judged = _object(response.get("authorization")).get("principal_id")
        if not isinstance(judged, str) or not judged:
            return ["the receipt does not name the principal the server judged"]
        if judged.startswith(HOOK_PRINCIPAL_PREFIX) != hook:
            return [
                f"the server judged {'an agent' if hook else 'a hook'}, not {step['principal']}"
            ]
        if not hook:
            run.judged_principal = run.judged_principal or judged
            if judged != run.judged_principal:
                return ["the server judged another principal than in principal 1's first write"]
        return []
    if step["tool"] in READ_TOOLS:
        if "reader_agent_id" not in response:
            return ["the answer does not say which agent it was served to"]
        if hook:
            run.notes.append(NO_HOOK)
        return _differs(
            "the server served agent", response["reader_agent_id"], None if hook else caller
        )
    run.notes.append(NO_CALLER_NO_RUN if step["tool"] in RUN_FREE_TOOLS else NO_CALLER)
    return []


# What the server answered.


def _failure(response: dict[str, Any]) -> list[str]:
    """A JSON-RPC error or an MCP ``isError`` result. It is never an answer.

    The server's own text is printed, without the OAuth subject a refusal names.
    """

    error = response.get("error")
    if error is not None:
        kind = _object(_object(error).get("data")).get("type") or "an error"
        detail = _object(error).get("message") or error
    elif response.get("isError") not in (None, False):
        kind, detail = "an MCP error result", response.get("content")
    else:
        return []
    return [f"the call failed with {kind}: {_SUBJECT.sub('principal <redacted>', str(detail))}"]


def _write_receipt(
    response: dict[str, Any], arguments: dict[str, Any], *, status: str, allowed: bool
) -> list[str]:
    """The receipt of the planned write, and the server's own namespace decision on it."""

    decision = _object(response.get("authorization"))
    return [
        *_differs("status", response.get("status"), status),
        *_differs("namespace", response.get("namespace"), arguments["namespace"]),
        *_differs("idempotency key", response.get("idempotency_key"), arguments["idempotency_key"]),
        *_differs("authorization action", decision.get("action"), "write"),
        *_differs("authorization namespace", decision.get("namespace"), arguments["namespace"]),
        *_differs("authorization allowed", decision.get("allowed"), allowed),
    ]


def _admitted(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    reasons = _write_receipt(response, arguments, status="admitted", allowed=True)
    record_id = response.get("record_id")
    if not isinstance(record_id, str) or not _UUID.fullmatch(record_id):
        return [*reasons, "no record id"]
    run.values["record_id"] = record_id
    return reasons


def _replayed(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    reasons = _write_receipt(response, arguments, status="duplicate", allowed=True)
    if not run.is_written_record(response.get("record_id")):
        reasons.append("the replay did not answer the written record's id")
    return reasons


def _refused(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    """Refused because the namespace is outside the caller's write grant.

    ``MemoryService`` answers that as a ``rejected`` receipt whose
    ``authorization`` says so. Every other refusal (an unbound hook operation,
    a record class outside the envelope, a missing actor) is an error, and says
    nothing about the namespace: the same caller could still write to it.
    The server's reason is noted, because it lists the caller's whole write grant.
    """

    run.notes.append(
        f"the server's reason: {_object(response.get('authorization')).get('reasons')}"
    )
    return [
        *_write_receipt(response, arguments, status="rejected", allowed=False),
        *_differs("record id", response.get("record_id"), None),
    ]


def _found_by_search(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    hits = response.get("hits")
    found = [
        _object(_object(hit).get("record")).get("record_id")
        for hit in (hits if isinstance(hits, list) else [])
    ]
    reasons = _differs("query", response.get("query"), arguments["query"])
    if not any(map(run.is_written_record, found)):
        reasons.append("the written record is not among the hits")
    if ORG_NAMESPACE not in (response.get("namespaces_authorized") or ()):
        reasons.append(f"{ORG_NAMESPACE} is not among the authorized namespaces")
    return reasons


def _retrieved(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    record = _object(response.get("record"))
    provenance = _object(record.get("provenance"))
    run.writer = provenance.get("source_agent_id")
    reasons = [
        *_differs("found", response.get("found"), True),
        *_differs("record id", record.get("record_id"), arguments["record_id"]),
        *_differs("record namespace", record.get("namespace"), ORG_NAMESPACE),
        *_differs("provenance.repository", provenance.get("repository"), REPOSITORY),
    ]
    if run.nonce not in str(record.get("content")):
        reasons.append("the record's content does not carry the run nonce")
    if not run.writer:
        reasons.append("the record names no writing agent")
    return reasons


def _searched_for_use(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    reasons = _found_by_search(response, arguments, run)
    receipt_id = response.get("receipt_id")
    if not isinstance(receipt_id, str) or not _UUID.fullmatch(receipt_id):
        return [*reasons, "no search receipt id"]
    run.values["search_receipt_id"] = receipt_id
    return reasons


def _used(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    """``MemoryReuseReceipt``: ``quarantined`` is held for review, never a recorded use."""

    event = arguments["event"]
    reasons = [
        *_differs("the used record's id", response.get("record_id"), event["record_id"]),
        *_differs("the use event's id", response.get("event_id"), event["event_id"]),
    ]
    if response.get("status") not in ("recorded", "duplicate"):
        reasons.append(f"the use was not recorded: status {response.get('status')!r}")
    if not response.get("write_receipt_id"):
        reasons.append("the use event has no write receipt")
    return reasons


def _healthy(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    status = response.get("status")
    reasons = []
    if status not in HEALTH_ANSWERS:
        reasons.append(f"health status {status!r}, expected one of {HEALTH_ANSWERS}")
    elif status != "complete":
        run.notes.append(f"health answered {status!r}: {response.get('degraded_reasons')}")
    if not response.get("package_version"):
        reasons.append("health names no package version")
    return reasons


def _capable(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    return [
        f"capabilities names no {name}"
        for name in ("package", "package_version")
        if not isinstance(response.get(name), str) or not response[name]
    ]


def _conflicts_listed(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    reasons = [
        *_differs("status", response.get("status"), "complete"),
        *_differs("namespace", response.get("namespace"), arguments["namespace"]),
    ]
    if not isinstance(response.get("conflicts"), list):
        reasons.append("conflicts answered no conflict list")
    return reasons


def _hydrated(response: dict[str, Any], arguments: dict[str, Any], run: Run) -> list[str]:
    sections = response.get("sections")
    served = [
        record_id
        for section in (sections if isinstance(sections, list) else [])
        for record_id in (_object(section).get("record_ids") or ())
    ]
    reasons = _differs("task", response.get("task"), arguments["task"])
    if ORG_NAMESPACE not in (response.get("namespaces_authorized") or ()):
        reasons.append(f"{ORG_NAMESPACE} is not among the hydrated namespaces")
    if not any(map(run.is_written_record, served)):
        reasons.append("the written record is not in the hydrated context")
    return reasons


#: Per step: the reasons its answer fails, given the planned arguments and the run.
CRITERIA: dict[str, Callable[[dict[str, Any], dict[str, Any], Run], list[str]]] = {
    "a1_principal1_write_org": _admitted,
    "a2_principal1_search_org": _found_by_search,
    "w1_principal2_get": _retrieved,
    "w2_principal2_search": _searched_for_use,
    "w3_principal2_use": _used,
    "w4_principal1_replay": _replayed,
    "w5_principal1_write_legacy_refused": _refused,
    "b1_principal1_health": _healthy,
    "b2_principal1_capabilities": _capable,
    "b3_principal1_conflicts": _conflicts_listed,
    "b4_hook_hydrate_org": _hydrated,
    "b5_hook_search_org": _found_by_search,
    "c1_hook_write_legacy_refused": _refused,
}


def _plan_reasons(plan: dict[str, Any]) -> list[str]:
    try:
        expected = build_plan(str(plan.get("run_id")), str(plan.get("nonce")))
    except ValueError as exc:
        return [str(exc)]
    return [
        f"the plan's {key} is not the kit's for its run id and nonce"
        for key in sorted({*plan, *expected})
        if plan.get(key) != expected.get(key)
    ]


def _step_reasons(step: dict[str, Any], envelope: dict[str, Any], mode: str, run: Run) -> list[str]:
    """Every way one filed call is not the planned call, or its answer not the expected one."""

    reasons = [
        reason
        for name, expected in (
            ("schema", EVIDENCE_SCHEMA),
            ("mode", mode),
            ("run_id", run.run_id),
            ("step", step["step"]),
            ("principal", step["principal"]),
            ("tool", step["tool"]),
        )
        for reason in _differs(f"evidence {name}", envelope.get(name), expected)
    ]
    caller = envelope.get("caller")
    reasons += _filed_caller(step["principal"], caller, run)
    try:
        arguments = fill(step["arguments"], run.values)
    except EvidenceError as exc:
        return [*reasons, str(exc)]
    if envelope.get("arguments") != arguments:
        reasons.append("the filed arguments are not the planned arguments")
    response = envelope.get("response")
    if not isinstance(response, dict):
        return [*reasons, "the evidence carries no response object"]
    if failure := _failure(response):
        return [*reasons, *failure]
    return [
        *reasons,
        *_named_caller(step, caller, response, run),
        *CRITERIA[step["step"]](response, arguments, run),
    ]


def _cross_principal_reasons(run: Run) -> list[str]:
    reasons = [
        f"no evidence names {principal}'s caller"
        for principal in (PRINCIPAL_1, PRINCIPAL_2, HOOK)
        if principal not in run.callers
    ]
    if run.callers.get(PRINCIPAL_1) == run.callers.get(PRINCIPAL_2):
        reasons.append("principal 1 and principal 2 are not two callers")
    if run.writer != run.callers.get(PRINCIPAL_1):
        reasons.append(
            f"the record names writer {run.writer!r}, not principal 1 {run.callers.get(PRINCIPAL_1)!r}"
        )
    return reasons


def validate(plan_path: Path, evidence: Path, mode: str) -> tuple[list[Check], bool]:
    """Every criterion, in plan order, and whether all passed."""

    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    try:
        plan = _load(plan_path)
        plan_reasons = _plan_reasons(plan)
    except EvidenceError as exc:
        return [Check("plan", False, (str(exc),))], False
    checks = [Check("plan", not plan_reasons, tuple(plan_reasons))]
    if plan_reasons:
        return checks, False
    run = Run(run_id=plan["run_id"], nonce=plan["nonce"])
    for step in plan["steps"]:
        run.notes = []
        try:
            reasons = _step_reasons(step, _load(evidence / step["evidence_file"]), mode, run)
        except EvidenceError as exc:
            reasons = [str(exc)]
        checks.append(Check(step["step"], not reasons, tuple(reasons), tuple(run.notes)))
    cross = _cross_principal_reasons(run)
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
            + "".join(f"\n  ~ {n}" for n in check.notes)
            + "\n"
        )
    attested = [
        check.name for check in checks if any(note.startswith(_ATTESTED) for note in check.notes)
    ]
    if attested:
        sys.stdout.write(f"caller attested, not proven, for: {', '.join(attested)}\n")
    sys.stdout.write(f"{'PASS' if passed else 'FAIL'} ADR-111 witness ({args.mode})\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
