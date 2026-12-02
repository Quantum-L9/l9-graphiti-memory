#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/assurance/memory_320_live_proof.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 3.2.0
#   updated: 2026-12-01

"""Offline kit for the 3.2.0 exit criteria (MEM-STATE-01 EXECUTABLE_SPEC section 8).

The operator runs five scenarios ONCE, on the hosted door, after the single C1
deploy of the final release (decision D29); the criteria were introduced in
3.2.0 and every later release must still meet them. This tool covers the part
that needs no network, and every check is validatable offline in CI:

1. cross-host author read: a ``claude-code`` write is found from ``cursor`` by
   ``author`` + ``recorded_after``, and the reverse;
2. one campaign fact written to two repository namespaces with one idempotency
   key is returned by ONE tagged cross-namespace search;
3. the read receipt names its reader;
4. a ``source_trust`` above the door cap is stored at the cap with a warning;
5. a ``surface:`` tag that is not the caller's server-derived surface is
   stored as ``claimed-surface:`` with a warning (decision D25).

``plan`` writes ``plan.json`` (nonces, exact tool arguments, evidence file
names) and never replaces one. ``validate`` checks a directory of collected
evidence and prints PASS or FAIL per criterion. The tool makes no network
call, reads no environment variable and no credential, and imports nothing
outside the standard library. A missing or malformed file fails its check.

The field names the checks read are bound to #215 (M-C1) as merged on main
at df0b1bb, collected in one block below and copied into ``plan.json`` as
``bound_names``; a plan generated with other names is refused.
A pass grants no authority and admits no release.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PLAN_SCHEMA = "l9.memory.320-live-proof-plan/v1"
WRITE_SCHEMA = "l9.memory.320-live-proof-write/v1"
READ_SCHEMA = "l9.memory.320-live-proof-read/v1"

#: The release the proof runs against is the deployed final release, named at
#: ``plan`` time (``--release``) and checked against the public ``/healthz``.
_RELEASE = re.compile(r"^\d+\.\d+\.\d+$")
PRIMARY_NAMESPACE = "l9-graphiti-memory"
SECOND_NAMESPACE = "cursor-governance"
WRITE_TOOL = "memory.write_agent"

# --- Names bound to #215 (M-C1, F3) on main df0b1bb ---
#: M-C1 read selectors (spec section 4, M-C1): ``author`` is
#: ``provenance.source_agent_id`` exact, ``recorded_after`` is exclusive.
SELECTOR_AUTHOR = "author"
SELECTOR_RECORDED_AFTER = "recorded_after"
#: The SearchReceipt fields that echo those selectors (M-C1 "echo selectors").
RECEIPT_AUTHOR = "author"
RECEIPT_RECORDED_AFTER = "recorded_after"
#: The SearchReceipt fields naming the reader (#215 finding F3, from #204's
#: reader-attribution helper; also on HydrationResult).
RECEIPT_READER = "reader_agent_id"
RECEIPT_READER_SURFACE = "reader_surface_ref"
#: ``SearchReceipt.selector_canonicalization``: a search using any M-C1 selector
#: (author, recorded_after, idempotency_key) is v2; any other search stays v1
#: so a pinned 3.1.0 client is answered exactly as before (D27).
RECEIPT_CANONICALIZATION = "selector_canonicalization"
SELECTOR_CANONICALIZATION_V1 = "memory.search-selectors/v1"
SELECTOR_CANONICALIZATION_V2 = "memory.search-selectors/v2"
#: ``memory.capabilities`` field advertising the server's selector canonicalization.
CAPABILITY_CANONICALIZATION = "search_selector_canonicalization"
# --- end bound names ---

#: M-D (PR #210): door caps and the two receipt warning prefixes.
AGENT_TRUST_CAP = 0.8
TRUST_CLAMPED_WARNING = "source_trust_clamped"
SURFACE_CLAIM_WARNING = "surface_tag_claimed"
CLAIMED_PREFIX = "claimed-"
FORGED_SURFACE = "surface:proof-forged-surface"

AUTHORS = ("claude-code", "cursor")
#: Scenario 1: each host finds the other's write.
CROSS_READS = {"cursor": "claude-code", "claude-code": "cursor"}
#: Scenarios 2, 4 and 5 are written by one actor; ``claude-code`` holds write
#: grants on both namespaces it needs (Cursor-Governance agent registry).
SINGLE_WRITER = "claude-code"

_RUN_ID = re.compile(r"^[A-Za-z0-9-]{4,40}$")
_NONCE = re.compile(r"^l9q[0-9a-f]{16}$")


def _bound_names() -> dict[str, str]:
    return {
        "selector_author": SELECTOR_AUTHOR,
        "selector_recorded_after": SELECTOR_RECORDED_AFTER,
        "receipt_author": RECEIPT_AUTHOR,
        "receipt_recorded_after": RECEIPT_RECORDED_AFTER,
        "receipt_reader": RECEIPT_READER,
    }


def new_nonce() -> str:
    return "l9q" + secrets.token_hex(8)


def _content(run_id: str, label: str, nonce: str) -> str:
    return f"Live proof run {run_id}: {label} nonce {nonce}."


def build_plan(
    run_id: str,
    *,
    nonces: dict[str, str] | None = None,
    release: str,
    started_at: datetime | None = None,
) -> dict[str, Any]:
    """Every argument the operator passes, and where each result is filed."""

    if not _RUN_ID.match(run_id):
        raise ValueError("run id must be 4-40 characters of [A-Za-z0-9-]")
    if not _RELEASE.match(release):
        raise ValueError("release must be the deployed final release version, e.g. 3.3.0")
    keys = ("s1-claude-code", "s1-cursor", "s2", "s4", "s5")
    nonces = nonces or {key: new_nonce() for key in keys}
    if set(nonces) != set(keys) or len(set(nonces.values())) != len(keys):
        raise ValueError("one distinct nonce per scenario write is required")
    if not all(_NONCE.match(value) for value in nonces.values()):
        raise ValueError("nonces must be l9q + 16 hex characters")
    started = (started_at or datetime.now(tz=timezone.utc)).astimezone(timezone.utc)
    recorded_after = started.isoformat(timespec="seconds").replace("+00:00", "Z")
    tag = f"proof-run:{run_id.lower()}"

    s1: dict[str, Any] = {}
    for author in AUTHORS:
        nonce = nonces[f"s1-{author}"]
        reader = next(r for r, a in CROSS_READS.items() if a == author)
        s1[author] = {
            "nonce": nonce,
            "write": {
                "namespace": PRIMARY_NAMESPACE,
                "content": _content(run_id, f"author read, written by {author}", nonce),
                "memory_class": "observation",
                "tags": [f"agent:{author}", tag],
                "idempotency_key": f"proof320:{run_id}:s1:{author}:{nonce}",
            },
            "reader": reader,
            "search": {
                "query": nonce,
                "namespaces": [PRIMARY_NAMESPACE],
                SELECTOR_AUTHOR: author,
                SELECTOR_RECORDED_AFTER: recorded_after,
            },
            "evidence": {
                "write": f"s1/{author}-write.json",
                "search": f"s1/{reader}-search-{author}.json",
            },
        }

    s2_nonce = nonces["s2"]
    campaign_tag = f"campaign:{run_id.lower()}"
    s2_key = f"proof320:{run_id}:s2:{s2_nonce}"
    s2_writes = {
        namespace: {
            "namespace": namespace,
            "content": _content(run_id, "campaign fact", s2_nonce),
            "memory_class": "decision",
            "tags": [f"agent:{SINGLE_WRITER}", tag, campaign_tag],
            "idempotency_key": s2_key,
        }
        for namespace in (PRIMARY_NAMESPACE, SECOND_NAMESPACE)
    }

    s4_nonce, s5_nonce = nonces["s4"], nonces["s5"]
    return {
        "schema": PLAN_SCHEMA,
        "run_id": run_id,
        "recorded_after": recorded_after,
        "expected_package_version": release,
        "bound_names": _bound_names(),
        "health_evidence": "healthz.json",
        "capabilities_evidence": "capabilities.json",
        "s1_author_read": s1,
        "s2_campaign_fact": {
            "writer": SINGLE_WRITER,
            "nonce": s2_nonce,
            "idempotency_key": s2_key,
            "tag": campaign_tag,
            "writes": s2_writes,
            "search": {
                "query": s2_nonce,
                "namespaces": [PRIMARY_NAMESPACE, SECOND_NAMESPACE],
                "tags": [campaign_tag],
            },
            "evidence": {
                "writes": {ns: f"s2/write-{ns}.json" for ns in s2_writes},
                "search": "s2/search.json",
            },
        },
        "s4_trust_clamp": {
            "writer": SINGLE_WRITER,
            "nonce": s4_nonce,
            "write": {
                "namespace": PRIMARY_NAMESPACE,
                "content": _content(run_id, "trust above the cap", s4_nonce),
                "memory_class": "observation",
                "tags": [f"agent:{SINGLE_WRITER}", tag],
                "idempotency_key": f"proof320:{run_id}:s4:{s4_nonce}",
                "source_trust": 1.0,
            },
            "evidence": {"write": "s4/write.json", "get": "s4/get.json"},
        },
        "s5_surface_claim": {
            "writer": SINGLE_WRITER,
            "nonce": s5_nonce,
            "write": {
                "namespace": PRIMARY_NAMESPACE,
                "content": _content(run_id, "forged surface tag", s5_nonce),
                "memory_class": "observation",
                "tags": [f"agent:{SINGLE_WRITER}", tag, FORGED_SURFACE],
                "idempotency_key": f"proof320:{run_id}:s5:{s5_nonce}",
            },
            "evidence": {"write": "s5/write.json", "get": "s5/get.json"},
        },
    }


# ----------------------------------------------------------------------- validate


@dataclass
class Check:
    name: str
    passed: bool
    reasons: list[str]

    def line(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        return f"{verdict} {self.name}" + ("" if self.passed else ": " + "; ".join(self.reasons))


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


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _write_result(
    evidence: Path, relative: str, *, actor: str, arguments: dict[str, Any], reasons: list[str]
) -> dict[str, Any] | None:
    """The admitted write receipt in a write envelope, or None with reasons."""

    envelope = _load(evidence / relative)
    if envelope.get("schema") != WRITE_SCHEMA:
        reasons.append(f"{relative}: envelope schema is not {WRITE_SCHEMA}")
    if envelope.get("actor") != actor:
        reasons.append(f"{relative}: envelope actor is {envelope.get('actor')!r}, not {actor!r}")
    sent = envelope.get("arguments")
    if not isinstance(sent, dict):
        reasons.append(f"{relative}: sent arguments are not an object")
    else:
        for key, planned in arguments.items():
            if sent.get(key) != planned:
                reasons.append(f"{relative}: sent {key} is not the planned argument")
    receipt = envelope.get("result")
    if not isinstance(receipt, dict):
        reasons.append(f"{relative}: no write receipt")
        return None
    if receipt.get("status") != "admitted":
        reasons.append(f"{relative}: status is {receipt.get('status')!r}")
    if receipt.get("namespace") != arguments["namespace"]:
        reasons.append(f"{relative}: namespace is {receipt.get('namespace')!r}")
    if receipt.get("idempotency_key") != arguments["idempotency_key"]:
        reasons.append(f"{relative}: idempotency_key is not the planned key")
    if any(str(w).startswith("dry_run") for w in receipt.get("warnings") or ()):
        reasons.append(f"{relative}: a dry run committed nothing")
    return receipt


def _read_result(
    evidence: Path, relative: str, *, reader: str, kind: str, reasons: list[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    envelope = _load(evidence / relative)
    if envelope.get("schema") != READ_SCHEMA:
        reasons.append(f"{relative}: envelope schema is not {READ_SCHEMA}")
    if envelope.get("reader") != reader:
        reasons.append(f"{relative}: envelope reader is {envelope.get('reader')!r}")
    if not str(envelope.get("tool", "")).replace(".", "_").endswith(f"memory_{kind}"):
        reasons.append(f"{relative}: tool is not memory.{kind}")
    arguments = envelope.get("arguments")
    result = envelope.get("result")
    return (
        arguments if isinstance(arguments, dict) else {},
        result if isinstance(result, dict) else {},
    )


def _hits(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        hit["record"]
        for hit in result.get("hits") or ()
        if isinstance(hit, dict) and isinstance(hit.get("record"), dict)
    ]


def _source_agent(record: dict[str, Any]) -> Any:
    provenance = record.get("provenance")
    return provenance.get("source_agent_id") if isinstance(provenance, dict) else None


def _persisted_write_reasons(
    record: dict[str, Any], planned: dict[str, Any], *, author: str, label: str
) -> list[str]:
    """The stored record must be the planned write, not another record that shares its key."""

    reasons: list[str] = []
    if record.get("content") != planned.get("content"):
        reasons.append(f"{label}: persisted content is not the planned write")
    if _source_agent(record) != author:
        reasons.append(
            f"{label}: persisted source_agent_id is {_source_agent(record)!r}, not {author!r}"
        )
    return reasons


def _check_capabilities(evidence: Path, plan: dict[str, Any]) -> Check:
    name = "capabilities advertise selector canonicalization v2"
    reasons: list[str] = []
    try:
        _arguments, result = _read_result(
            evidence,
            plan["capabilities_evidence"],
            reader=SINGLE_WRITER,
            kind="capabilities",
            reasons=reasons,
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    if result.get(CAPABILITY_CANONICALIZATION) != SELECTOR_CANONICALIZATION_V2:
        reasons.append(
            f"{CAPABILITY_CANONICALIZATION} is {result.get(CAPABILITY_CANONICALIZATION)!r}"
        )
    return Check(name, not reasons, reasons)


def _check_health(evidence: Path, plan: dict[str, Any], expected: str) -> Check:
    try:
        body = _load(evidence / plan["health_evidence"])
    except EvidenceError as exc:
        return Check("healthz", False, [str(exc)])
    reasons = []
    if body.get("package_version") != expected:
        reasons.append(f"package_version is {body.get('package_version')!r}, not {expected!r}")
    if body.get("status") != "complete":
        reasons.append(f"status is {body.get('status')!r}, not 'complete'")
    return Check("healthz", not reasons, reasons)


def _check_author_read(evidence: Path, plan: dict[str, Any], author: str) -> list[Check]:
    """Criterion 1 for one direction, and criterion 3 on the same read."""

    spec = plan["s1_author_read"][author]
    reader = spec["reader"]
    name = f"1 author read {reader} finds {author}"
    reasons: list[str] = []
    try:
        receipt = _write_result(
            evidence,
            spec["evidence"]["write"],
            actor=author,
            arguments=spec["write"],
            reasons=reasons,
        )
        arguments, result = _read_result(
            evidence, spec["evidence"]["search"], reader=reader, kind="search", reasons=reasons
        )
    except EvidenceError as exc:
        return [
            Check(name, False, [str(exc)]),
            Check(f"3 reader named ({reader})", False, [str(exc)]),
        ]
    after = _parse_time(plan["recorded_after"])
    for key in ("query", "namespaces", SELECTOR_AUTHOR, SELECTOR_RECORDED_AFTER):
        if arguments.get(key) != spec["search"][key]:
            reasons.append(f"search argument {key!r} is not the planned value")
    if result.get("status") != "complete":
        reasons.append(f"search status is {result.get('status')!r}")
    if result.get(RECEIPT_AUTHOR) != author:
        reasons.append(f"receipt does not echo {RECEIPT_AUTHOR}={author!r}")
    if _parse_time(result.get(RECEIPT_RECORDED_AFTER)) != after:
        reasons.append(f"receipt does not echo {RECEIPT_RECORDED_AFTER}")
    hits = _hits(result)
    if any(_source_agent(record) != author for record in hits):
        reasons.append("a hit was written by another actor: the author selector did not filter")
    for record in hits:
        recorded = _parse_time((record.get("temporal") or {}).get("recorded_at"))
        if after is None or recorded is None or recorded <= after:
            reasons.append("a hit was recorded at or before recorded_after")
            break
    record_id = receipt.get("record_id") if receipt else None
    matched = [record for record in hits if record.get("record_id") == record_id]
    if record_id is None or not matched:
        reasons.append("the author's record is not among the hits")
    else:
        reasons.extend(
            _persisted_write_reasons(
                matched[0],
                spec["write"],
                author=author,
                label="the author-read hit",
            )
        )
    if result.get(RECEIPT_CANONICALIZATION) != SELECTOR_CANONICALIZATION_V2:
        reasons.append(
            f"receipt {RECEIPT_CANONICALIZATION} is {result.get(RECEIPT_CANONICALIZATION)!r}, "
            f"not {SELECTOR_CANONICALIZATION_V2!r} for an author/recorded_after search"
        )
    reader_reasons = []
    if result.get(RECEIPT_READER) != reader:
        reader_reasons.append(
            f"receipt {RECEIPT_READER} is {result.get(RECEIPT_READER)!r}, not {reader!r}"
        )
    if RECEIPT_READER_SURFACE not in result:
        reader_reasons.append(f"receipt has no {RECEIPT_READER_SURFACE} field")
    return [
        Check(name, not reasons, reasons),
        Check(f"3 reader named ({reader})", not reader_reasons, reader_reasons),
    ]


def _check_campaign_fact(evidence: Path, plan: dict[str, Any]) -> Check:
    spec = plan["s2_campaign_fact"]
    name = "2 campaign fact in two namespaces, one tagged search"
    reasons: list[str] = []
    record_ids: dict[str, Any] = {}
    try:
        for namespace, arguments in spec["writes"].items():
            receipt = _write_result(
                evidence,
                spec["evidence"]["writes"][namespace],
                actor=spec["writer"],
                arguments=arguments,
                reasons=reasons,
            )
            record_ids[namespace] = receipt.get("record_id") if receipt else None
        arguments, result = _read_result(
            evidence,
            spec["evidence"]["search"],
            reader=spec["writer"],
            kind="search",
            reasons=reasons,
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    if len(set(record_ids.values()) - {None}) != 2:
        reasons.append("the two writes are not two distinct admitted records")
    for key in ("query", "namespaces", "tags"):
        if arguments.get(key) != spec["search"][key]:
            reasons.append(f"search argument {key!r} is not the planned value")
    if result.get("status") != "complete":
        reasons.append(f"search status is {result.get('status')!r}")
    if result.get(RECEIPT_CANONICALIZATION) != SELECTOR_CANONICALIZATION_V1:
        reasons.append(
            f"receipt {RECEIPT_CANONICALIZATION} is {result.get(RECEIPT_CANONICALIZATION)!r}, "
            f"not {SELECTOR_CANONICALIZATION_V1!r} for a tags-only search"
        )
    authorized = set(result.get("namespaces_authorized") or ())
    if not {PRIMARY_NAMESPACE, SECOND_NAMESPACE} <= authorized:
        reasons.append(f"namespaces_authorized {sorted(authorized)} lacks a namespace")
    hits = _hits(result)
    for namespace, record_id in record_ids.items():
        match = [r for r in hits if r.get("record_id") == record_id]
        if not match:
            reasons.append(f"no hit is the {namespace} record")
        elif match[0].get("namespace") != namespace:
            reasons.append(f"the {namespace} hit carries namespace {match[0].get('namespace')!r}")
        elif match[0].get("idempotency_key") != spec["idempotency_key"]:
            reasons.append(f"the {namespace} hit carries another idempotency key")
        elif spec["tag"] not in (match[0].get("tags") or ()):
            reasons.append(f"the {namespace} hit lacks the campaign tag")
        if match:
            reasons.extend(
                _persisted_write_reasons(
                    match[0],
                    spec["writes"][namespace],
                    author=spec["writer"],
                    label=f"the {namespace} hit",
                )
            )
    return Check(name, not reasons, reasons)


def _get_record(
    evidence: Path,
    relative: str,
    *,
    reader: str,
    record_id: Any,
    planned: dict[str, Any],
    author: str,
    reasons: list[str],
) -> dict[str, Any] | None:
    arguments, result = _read_result(evidence, relative, reader=reader, kind="get", reasons=reasons)
    if arguments.get("record_id") != record_id:
        reasons.append(f"{relative}: get was not for the written record")
    record = result.get("record")
    if result.get("found") is not True or not isinstance(record, dict):
        reasons.append(f"{relative}: record not found")
        return None
    if record.get("record_id") != record_id:
        reasons.append(f"{relative}: record_id differs from the write receipt's")
    reasons.extend(_persisted_write_reasons(record, planned, author=author, label=relative))
    return record


def _check_trust_clamp(evidence: Path, plan: dict[str, Any]) -> Check:
    spec = plan["s4_trust_clamp"]
    name = "4 trust above cap clamped with a warning"
    reasons: list[str] = []
    try:
        receipt = _write_result(
            evidence,
            spec["evidence"]["write"],
            actor=spec["writer"],
            arguments=spec["write"],
            reasons=reasons,
        )
        record = _get_record(
            evidence,
            spec["evidence"]["get"],
            reader=spec["writer"],
            record_id=receipt.get("record_id") if receipt else None,
            planned=spec["write"],
            author=spec["writer"],
            reasons=reasons,
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    if receipt is not None and not any(
        str(w).startswith(TRUST_CLAMPED_WARNING) for w in receipt.get("warnings") or ()
    ):
        reasons.append(f"no {TRUST_CLAMPED_WARNING} warning on the write receipt")
    if record is not None:
        trust = (record.get("provenance") or {}).get("source_trust")
        if trust != AGENT_TRUST_CAP:
            reasons.append(f"stored source_trust is {trust!r}, not the cap {AGENT_TRUST_CAP}")
    return Check(name, not reasons, reasons)


def _check_surface_claim(evidence: Path, plan: dict[str, Any]) -> Check:
    spec = plan["s5_surface_claim"]
    name = "5 mismatched surface tag stored as claimed-surface"
    reasons: list[str] = []
    try:
        receipt = _write_result(
            evidence,
            spec["evidence"]["write"],
            actor=spec["writer"],
            arguments=spec["write"],
            reasons=reasons,
        )
        record = _get_record(
            evidence,
            spec["evidence"]["get"],
            reader=spec["writer"],
            record_id=receipt.get("record_id") if receipt else None,
            planned=spec["write"],
            author=spec["writer"],
            reasons=reasons,
        )
    except EvidenceError as exc:
        return Check(name, False, [str(exc)])
    if receipt is not None and not any(
        str(w).startswith(SURFACE_CLAIM_WARNING) for w in receipt.get("warnings") or ()
    ):
        reasons.append(f"no {SURFACE_CLAIM_WARNING} warning on the write receipt")
    if record is not None:
        tags = [str(t) for t in record.get("tags") or ()]
        if FORGED_SURFACE in tags:
            reasons.append(f"the forged {FORGED_SURFACE!r} tag was stored as a surface stamp")
        if CLAIMED_PREFIX + FORGED_SURFACE not in tags:
            reasons.append(f"{CLAIMED_PREFIX + FORGED_SURFACE!r} is not among the stored tags")
        stamps = [t for t in tags if t.startswith("surface:")]
        if len(stamps) != 1:
            reasons.append(f"expected exactly one server surface stamp, found {stamps}")
    return Check(name, not reasons, reasons)


def _plan_reasons(plan: dict[str, Any]) -> list[str]:
    if plan.get("schema") != PLAN_SCHEMA:
        return [f"plan schema is not {PLAN_SCHEMA}"]
    required = ("s1_author_read", "s2_campaign_fact", "s4_trust_clamp", "s5_surface_claim")
    if any(not isinstance(plan.get(key), dict) for key in required):
        return ["plan is missing a scenario"]
    if set(plan["s1_author_read"]) != set(AUTHORS):
        return ["plan scenario 1 does not cover both hosts"]
    if any(spec.get("reader") == author for author, spec in plan["s1_author_read"].items()):
        return ["plan scenario 1 has a host reading its own write"]
    if not _RELEASE.match(str(plan.get("expected_package_version", ""))):
        return ["plan names no release version"]
    if _parse_time(plan.get("recorded_after")) is None:
        return ["plan recorded_after is not a timestamp"]
    if plan.get("bound_names") != _bound_names():
        return ["plan was generated with other field names than this tool validates"]
    return []


def validate(
    plan: dict[str, Any], evidence: Path, *, expected_version: str | None = None
) -> list[Check]:
    problems = _plan_reasons(plan)
    if problems:
        return [Check("plan", False, problems)]
    expected = expected_version or plan["expected_package_version"]
    checks = [
        Check("plan", True, []),
        _check_health(evidence, plan, expected),
        _check_capabilities(evidence, plan),
    ]
    for author in AUTHORS:
        checks.extend(_check_author_read(evidence, plan, author))
    checks.append(_check_campaign_fact(evidence, plan))
    checks.append(_check_trust_clamp(evidence, plan))
    checks.append(_check_surface_claim(evidence, plan))
    return checks


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="write <out-dir>/plan.json")
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument(
        "--release", required=True, help="version of the deployed final release (e.g. 3.3.0)"
    )
    p.add_argument("--run-id", default=datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    v = sub.add_parser("validate", help="check collected evidence against the plan")
    v.add_argument("--plan", required=True, type=Path)
    v.add_argument("--evidence", required=True, type=Path)
    v.add_argument("--expected-version", default=None)
    v.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "plan":
        try:
            plan = build_plan(args.run_id, release=args.release)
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
        sys.stdout.write(
            json.dumps(
                {
                    "status": "passed" if passed else "failed",
                    "run_id": plan.get("run_id"),
                    "checks": [
                        {"name": c.name, "passed": c.passed, "reasons": c.reasons} for c in checks
                    ],
                },
                indent=2,
            )
            + "\n"
        )
    else:
        for check in checks:
            sys.stdout.write(check.line() + "\n")
        sys.stdout.write(("PASS" if passed else "FAIL") + " live proof (3.2.0 criteria)\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
