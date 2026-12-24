#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/assurance/memory_five_actor_proof.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-12-01

"""Offline kit for the five-actor Memory proof (campaign Memory Last Mile, DONE item 4).

Five actors each write one record into one namespace on the hosted door, and
each record is read back by a different actor. This tool covers the part that
needs no network:

``plan``
    Generates one nonce per actor, the exact ``memory.write_agent`` arguments,
    the cross-read assignments and the evidence file names. It writes
    ``plan.json`` and never replaces an existing one.

``validate``
    Reads a directory of evidence JSON the operator collected (write receipts,
    ``memory.get`` and ``memory.search`` results, the public ``/healthz`` body
    and one login receipt per client). It checks that evidence against the
    acceptance criteria and prints PASS or FAIL for each actor, each cross-read,
    each client login and the health check.

The tool makes no network call, reads no environment variable and no
credential, and imports nothing outside the standard library. Every criterion
is evaluated or reported as FAIL with its reason. A missing or malformed file
fails its check; it never passes by default.

Limits: a ``memory.get`` or ``memory.search`` result does not name its caller,
so which actor performed a read is attested by the operator who filed it (the
``reader`` and ``tool`` fields of the read envelope). A passing validation
grants no authority and admits no release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PLAN_SCHEMA = "l9.memory.five-actor-proof-plan/v1"
WRITE_SCHEMA = "l9.memory.five-actor-proof-write/v1"
READ_SCHEMA = "l9.memory.five-actor-proof-read/v1"
HOST_LOGIN_SCHEMA = "l9.memory.host-login-evidence/v1"
PKCE_RECEIPT_SCHEMA = "l9.memory.oauth-pkce-receipt/v1"

#: ``MEMORY_RESOURCE_IDENTIFIER`` in ``l9_graphite_memory.version``; a unit test
#: holds these two constants to the package so this tool stays import-free.
MEMORY_RESOURCE_IDENTIFIER = "https://memory.quantumaipartners.com/mcp"
#: The release the proof runs against (``PACKAGE_VERSION``); overridable with
#: ``--expected-version``.
EXPECTED_PACKAGE_VERSION = "3.4.13"

NAMESPACE = "l9-graphiti-memory"
MEMORY_CLASS = "observation"
TOPIC_TAG = "five-actor-proof"
WRITE_TOOL = "memory.write_agent"
DRY_RUN_WARNING_PREFIX = "dry_run"

_RUN_ID = re.compile(r"^[A-Za-z0-9-]{4,40}$")
_NONCE = re.compile(r"^l9p[0-9a-f]{16}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class Client:
    """One public OAuth client and the actor the server binds it to."""

    key: str
    actor: str
    client_id: str
    #: Whether ``oauth_pkce_receipt.py`` can run for this client: its loopback
    #: listener is ``http://127.0.0.1:<port>/callback``, which must be one of
    #: the client's registered redirect URIs.
    pkce_tool_port: int | None


CLIENTS: tuple[Client, ...] = (
    Client("claude-account-connector", "claude-code", "vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ", None),
    Client("cursor-native", "cursor", "nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6", 8765),
    Client("manus-native", "manus", "lIY0hERvmh34BZK0veLKtEtZm4qf9Beb", None),
    Client("codex-native", "codex", "tI2dDg828EDKuPBfM04HkzyQENJobXvq", 8788),
    Client("gemini-native", "gemini", "DZOerXde4V7RP9KMQkeJKEAwN069emRd", None),
)
ACTORS: tuple[str, ...] = tuple(client.actor for client in CLIENTS)

#: Who reads whom: each actor reads the record of the actor before it in the
#: ring, so every record is read by exactly one other actor and every actor
#: reads exactly once.
READ_MATRIX: dict[str, str] = {
    reader: ACTORS[(index - 1) % len(ACTORS)] for index, reader in enumerate(ACTORS)
}


def client_for(actor: str) -> Client:
    return next(client for client in CLIENTS if client.actor == actor)


def sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- plan


def new_nonce() -> str:
    """An alphanumeric nonce: one token for a lexical index, unique per actor."""

    return "l9p" + secrets.token_hex(8)


def write_arguments(run_id: str, actor: str, nonce: str) -> dict[str, Any]:
    """The exact ``memory.write_agent`` arguments for one actor.

    The ``agent:`` tag is the caller's declaration only; the server derives
    ``provenance.source_agent_id`` from the token's actor binding. The
    idempotency key carries the nonce, so a replay is a duplicate, not a second
    record.
    """

    return {
        "namespace": NAMESPACE,
        "content": (
            f"Five-actor proof run {run_id}: actor {actor} wrote nonce {nonce} "
            f"to namespace {NAMESPACE}."
        ),
        "memory_class": MEMORY_CLASS,
        "tags": [f"agent:{actor}", TOPIC_TAG, f"proof-run:{run_id.lower()}"],
        "idempotency_key": f"proof:{run_id}:{actor}:{nonce}",
    }


def build_plan(run_id: str, nonces: dict[str, str] | None = None) -> dict[str, Any]:
    if not _RUN_ID.match(run_id):
        raise ValueError("run id must be 4-40 characters of [A-Za-z0-9-]")
    nonces = nonces or {actor: new_nonce() for actor in ACTORS}
    if set(nonces) != set(ACTORS) or len(set(nonces.values())) != len(ACTORS):
        raise ValueError("one distinct nonce per actor is required")
    actors: dict[str, Any] = {}
    for actor in ACTORS:
        client = client_for(actor)
        nonce = nonces[actor]
        if not _NONCE.match(nonce):
            raise ValueError(f"nonce for {actor} is not l9p + 16 hex characters")
        arguments = write_arguments(run_id, actor, nonce)
        reader = next(r for r, author in READ_MATRIX.items() if author == actor)
        actors[actor] = {
            "client": client.key,
            "client_id_sha256": sha256(client.client_id),
            "nonce": nonce,
            "write_tool": WRITE_TOOL,
            "write_arguments": arguments,
            "agent_write_build": (
                "python -m ops.memory.agent_write build "
                f"--namespace {NAMESPACE} --class {MEMORY_CLASS} "
                f"--content {json.dumps(arguments['content'])} "
                f"--tag {TOPIC_TAG} --tag proof-run:{run_id.lower()} "
                f"--idempotency-key {arguments['idempotency_key']}"
            ),
            "read_by": reader,
            "reads": READ_MATRIX[actor],
            "evidence": {
                "write": f"writes/{actor}.json",
                "get": f"reads/{reader}-get-{actor}.json",
                "search": f"reads/{reader}-search-{actor}.json",
                "login": f"logins/{client.key}.json",
            },
        }
    return {
        "schema": PLAN_SCHEMA,
        "run_id": run_id,
        "namespace": NAMESPACE,
        "resource": MEMORY_RESOURCE_IDENTIFIER,
        "generated_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "read_matrix": dict(READ_MATRIX),
        "actors": actors,
        "health_evidence": "healthz.json",
    }


# ----------------------------------------------------------------------- validate


@dataclass
class Check:
    name: str
    passed: bool
    reasons: list[str]

    def line(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        detail = "" if self.passed else ": " + "; ".join(self.reasons)
        return f"{verdict} {self.name}{detail}"


class EvidenceError(Exception):
    """A required evidence file is absent or unreadable."""


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise EvidenceError(f"missing {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise EvidenceError(f"{path.name} is not JSON: {type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise EvidenceError(f"{path.name} is not a JSON object")
    return data


def _record_reasons(record: Any, *, author: str, nonce: str, record_id: str | None) -> list[str]:
    """What is wrong with a record that should be the author's proof record."""

    if not isinstance(record, dict):
        return ["no record object"]
    reasons: list[str] = []
    provenance = record.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    if provenance.get("source_agent_id") != author:
        reasons.append(
            f"provenance.source_agent_id is {provenance.get('source_agent_id')!r}, not {author!r}"
        )
    if provenance.get("tool") != WRITE_TOOL:
        reasons.append(f"provenance.tool is {provenance.get('tool')!r}, not {WRITE_TOOL!r}")
    if record.get("namespace") != NAMESPACE:
        reasons.append(f"namespace is {record.get('namespace')!r}")
    if nonce not in str(record.get("content", "")):
        reasons.append("content does not carry the actor's nonce")
    if record_id is not None and record.get("record_id") != record_id:
        reasons.append("record_id differs from the write receipt's")
    if record.get("state") != "active":
        reasons.append(f"state is {record.get('state')!r}")
    declared = [t for t in record.get("tags", ()) if str(t).startswith("agent:")]
    if any(tag != f"agent:{author}" for tag in declared):
        reasons.append(f"declared agent tags {declared} name another actor")
    return reasons


def _check_write(
    evidence: Path, actor: str, spec: dict[str, Any]
) -> tuple[Check, dict[str, Any] | None]:
    name = f"write {actor}"
    try:
        envelope = _load(evidence / spec["evidence"]["write"])
    except EvidenceError as exc:
        return Check(name, False, [str(exc)]), None
    reasons: list[str] = []
    if envelope.get("schema") != WRITE_SCHEMA:
        reasons.append(f"envelope schema is not {WRITE_SCHEMA}")
    if envelope.get("actor") != actor:
        reasons.append(f"envelope actor is {envelope.get('actor')!r}")
    receipt = envelope.get("result")
    if not isinstance(receipt, dict):
        return Check(name, False, [*reasons, "no write receipt in result"]), None
    expected = spec["write_arguments"]
    if receipt.get("status") != "admitted":
        reasons.append(f"status is {receipt.get('status')!r}, not 'admitted'")
    if receipt.get("namespace") != NAMESPACE:
        reasons.append(f"namespace is {receipt.get('namespace')!r}")
    if not _UUID.match(str(receipt.get("record_id", ""))):
        reasons.append("record_id is not a UUID")
    if receipt.get("idempotency_key") != expected["idempotency_key"]:
        reasons.append("idempotency_key is not the planned key")
    if receipt.get("idempotency_key_supplied") is not True:
        reasons.append("idempotency_key_supplied is not true")
    authorization = receipt.get("authorization")
    if not isinstance(authorization, dict) or authorization.get("allowed") is not True:
        reasons.append("authorization.allowed is not true")
    elif authorization.get("namespace") != NAMESPACE:
        reasons.append("authorization.namespace differs")
    warnings = receipt.get("warnings") or []
    if any(str(item).startswith(DRY_RUN_WARNING_PREFIX) for item in warnings):
        reasons.append("receipt is a dry run; nothing was committed")
    return Check(name, not reasons, reasons), (receipt if not reasons else None)


def _read_envelope(path: Path, *, reader: str, kind: str) -> tuple[dict[str, Any], list[str]]:
    envelope = _load(path)
    reasons: list[str] = []
    if envelope.get("schema") != READ_SCHEMA:
        reasons.append(f"envelope schema is not {READ_SCHEMA}")
    if envelope.get("reader") != reader:
        reasons.append(f"envelope reader is {envelope.get('reader')!r}, not {reader!r}")
    tool = str(envelope.get("tool", ""))
    if not tool.replace(".", "_").endswith(f"memory_{kind}"):
        reasons.append(f"tool {tool!r} is not memory.{kind}")
    return envelope, reasons


def _check_get(
    evidence: Path, author: str, spec: dict[str, Any], receipt: dict[str, Any] | None
) -> Check:
    reader = spec["read_by"]
    name = f"cross-read get {reader} -> {author}"
    if reader == author:
        return Check(name, False, ["reader is the author"])
    try:
        envelope, reasons = _read_envelope(
            evidence / spec["evidence"]["get"], reader=reader, kind="get"
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    if receipt is None:
        reasons.append("the author's write did not pass, so there is no record id to match")
    arguments = envelope.get("arguments")
    record_id = receipt.get("record_id") if receipt else None
    if not isinstance(arguments, dict) or arguments.get("record_id") != record_id:
        reasons.append("arguments.record_id is not the author's record id")
    result = envelope.get("result")
    if not isinstance(result, dict) or result.get("found") is not True:
        reasons.append("result.found is not true")
    else:
        record = result.get("record")
        reasons.extend(
            _record_reasons(record, author=author, nonce=spec["nonce"], record_id=record_id)
        )
        if (
            receipt
            and isinstance(record, dict)
            and record.get("normalized_digest") != receipt.get("normalized_digest")
        ):
            reasons.append("normalized_digest differs from the write receipt's")
    return Check(name, not reasons, reasons)


def _check_search(
    evidence: Path, author: str, spec: dict[str, Any], receipt: dict[str, Any] | None
) -> Check:
    reader = spec["read_by"]
    name = f"cross-read search {reader} -> {author}"
    if reader == author:
        return Check(name, False, ["reader is the author"])
    try:
        envelope, reasons = _read_envelope(
            evidence / spec["evidence"]["search"], reader=reader, kind="search"
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    nonce = spec["nonce"]
    arguments = envelope.get("arguments")
    if not isinstance(arguments, dict) or arguments.get("query") != nonce:
        reasons.append("arguments.query is not the author's nonce")
    elif arguments.get("namespaces") != [NAMESPACE]:
        reasons.append(f"arguments.namespaces is not [{NAMESPACE!r}]")
    result = envelope.get("result")
    if not isinstance(result, dict):
        return Check(name, False, [*reasons, "no search receipt in result"])
    if result.get("status") != "complete":
        reasons.append(f"search status is {result.get('status')!r}, not 'complete'")
    if result.get("query") != nonce:
        reasons.append("receipt query is not the nonce")
    if NAMESPACE not in (result.get("namespaces_authorized") or []):
        reasons.append(f"{NAMESPACE} is not among namespaces_authorized")
    record_id = receipt.get("record_id") if receipt else None
    if record_id is None:
        reasons.append("the author's write did not pass, so there is no record id to match")
    hits = [h for h in result.get("hits") or [] if isinstance(h, dict)]
    matching = [
        h["record"]
        for h in hits
        if isinstance(h.get("record"), dict) and h["record"].get("record_id") == record_id
    ]
    if record_id is not None and not matching:
        reasons.append("no hit is the author's record")
    elif matching:
        reasons.extend(
            _record_reasons(matching[0], author=author, nonce=nonce, record_id=record_id)
        )
    return Check(name, not reasons, reasons)


def _check_login(evidence: Path, client: Client, spec: dict[str, Any]) -> Check:
    name = f"login {client.key}"
    try:
        receipt = _load(evidence / spec["evidence"]["login"])
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    reasons: list[str] = []
    schema = receipt.get("schema")
    if schema == PKCE_RECEIPT_SCHEMA:
        subject = receipt.get("subject")
        subject = subject if isinstance(subject, dict) else {}
        if receipt.get("status") != "passed":
            reasons.append(f"PKCE receipt status is {receipt.get('status')!r}")
        if receipt.get("failed_checks"):
            reasons.append(f"PKCE receipt failed checks {receipt.get('failed_checks')}")
        if subject.get("resource") != MEMORY_RESOURCE_IDENTIFIER:
            reasons.append("PKCE receipt names another resource")
        if subject.get("client_id_sha256") != sha256(client.client_id):
            reasons.append("PKCE receipt was produced for another client")
        if not str(receipt.get("receipt_sha256", "")).startswith("sha256:"):
            reasons.append("PKCE receipt carries no receipt_sha256")
    elif schema == HOST_LOGIN_SCHEMA:
        if receipt.get("client") != client.key:
            reasons.append(f"host login evidence names client {receipt.get('client')!r}")
        if receipt.get("client_id_sha256") != sha256(client.client_id):
            reasons.append("host login evidence names another client id")
        if receipt.get("resource") != MEMORY_RESOURCE_IDENTIFIER:
            reasons.append("host login evidence names another resource")
        if receipt.get("connected") is not True:
            reasons.append("host did not report the connector connected")
        tools = receipt.get("tools_listed")
        if not isinstance(tools, list) or not any(
            str(tool).replace(".", "_").endswith("memory_write_agent") for tool in tools
        ):
            reasons.append("host listed no write_agent tool")
        if not receipt.get("observed_at") or not receipt.get("observation"):
            reasons.append("host login evidence has no observed_at or observation")
    else:
        reasons.append(
            f"login schema {schema!r} is neither {PKCE_RECEIPT_SCHEMA} nor {HOST_LOGIN_SCHEMA}"
        )
    return Check(name, not reasons, reasons)


def _check_health(evidence: Path, plan: dict[str, Any], expected_version: str) -> Check:
    name = "healthz"
    try:
        body = _load(evidence / plan["health_evidence"])
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    reasons: list[str] = []
    if body.get("package_version") != expected_version:
        reasons.append(
            f"package_version is {body.get('package_version')!r}, not {expected_version!r}"
        )
    if body.get("status") != "complete":
        reasons.append(f"status is {body.get('status')!r}, not 'complete'")
    return Check(name, not reasons, reasons)


def _plan_reasons(plan: dict[str, Any]) -> list[str]:
    if plan.get("schema") != PLAN_SCHEMA:
        return [f"plan schema is not {PLAN_SCHEMA}"]
    actors = plan.get("actors")
    if not isinstance(actors, dict) or set(actors) != set(ACTORS):
        return ["plan does not name exactly the five actors"]
    reasons = []
    nonces = [spec.get("nonce") for spec in actors.values()]
    if len(set(nonces)) != len(ACTORS) or not all(_NONCE.match(str(n)) for n in nonces):
        reasons.append("plan nonces are not five distinct l9p nonces")
    for reader, author in (plan.get("read_matrix") or {}).items():
        if reader == author:
            reasons.append(f"plan has {reader} reading its own record")
    if sorted((plan.get("read_matrix") or {}).values()) != sorted(ACTORS):
        reasons.append("plan read matrix does not read every actor once")
    return reasons


def validate(
    plan: dict[str, Any], evidence: Path, *, expected_version: str = EXPECTED_PACKAGE_VERSION
) -> list[Check]:
    """Every check, in a fixed order. The proof passes only if all pass."""

    problems = _plan_reasons(plan)
    if problems:
        return [Check("plan", False, problems)]
    checks = [Check("plan", True, []), _check_health(evidence, plan, expected_version)]
    receipts: dict[str, dict[str, Any] | None] = {}
    for actor in ACTORS:
        spec = plan["actors"][actor]
        check, receipts[actor] = _check_write(evidence, actor, spec)
        checks.append(check)
    for actor in ACTORS:
        spec = plan["actors"][actor]
        checks.append(_check_get(evidence, actor, spec, receipts[actor]))
        checks.append(_check_search(evidence, actor, spec, receipts[actor]))
    for client in CLIENTS:
        checks.append(_check_login(evidence, client, plan["actors"][client.actor]))
    return checks


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="generate nonces and payloads; write <out-dir>/plan.json")
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument(
        "--run-id",
        default=datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        help="default: the UTC time now",
    )
    v = sub.add_parser("validate", help="check collected evidence against the plan")
    v.add_argument("--plan", required=True, type=Path)
    v.add_argument("--evidence", required=True, type=Path)
    v.add_argument("--expected-version", default=EXPECTED_PACKAGE_VERSION)
    v.add_argument("--json", action="store_true", help="print a JSON summary instead of lines")
    args = parser.parse_args(argv)

    if args.command == "plan":
        try:
            plan = build_plan(args.run_id)
        except ValueError as exc:
            sys.stderr.write(f"FAIL: {exc}\n")
            return 2
        args.out_dir.mkdir(parents=True, exist_ok=True)
        target = args.out_dir / "plan.json"
        try:
            with target.open("x", encoding="utf-8") as handle:
                handle.write(json.dumps(plan, indent=2, sort_keys=True) + "\n")
        except FileExistsError:
            sys.stderr.write(f"FAIL: {target} already exists; a plan is never replaced\n")
            return 2
        sys.stdout.write(json.dumps(plan, indent=2, sort_keys=True) + "\n")
        return 0

    try:
        plan = _load(args.plan)
    except EvidenceError as exc:
        sys.stderr.write(f"FAIL: plan: {exc}\n")
        return 2
    checks = validate(plan, args.evidence, expected_version=args.expected_version)
    passed = all(check.passed for check in checks)
    if args.json:
        summary = {
            "status": "passed" if passed else "failed",
            "run_id": plan.get("run_id"),
            "checks": [{"name": c.name, "passed": c.passed, "reasons": c.reasons} for c in checks],
            "reader_identity": "operator_attested",
        }
        sys.stdout.write(json.dumps(summary, indent=2) + "\n")
    else:
        for check in checks:
            sys.stdout.write(check.line() + "\n")
        sys.stdout.write(("PASS" if passed else "FAIL") + " five-actor proof\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
