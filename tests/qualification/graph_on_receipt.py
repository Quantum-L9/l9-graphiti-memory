# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/graph_on_receipt.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""Bind a GRAPH-ON qualification receipt to its admitted commit and schema (MEM-GQ1).

Operator decision MEM25 requires "canonical evidence binding before
activation". A qualification receipt is evidence only of what it names
(L9-EVIDENCE-001), so it must name exactly one source and one graph:

- ``admitted_commit``: the full 40-hex commit the receipt qualifies, equal to
  the commit the release receipt admits;
- ``profile_sha256``: the SHA-256 of ``.l9/deployment.yaml`` at that commit;
- ``schema_fingerprint``: the fingerprint the live reader reported, equal to
  the value the profile pins in ``L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT``, so
  readiness fails closed if the graph the receipt saw is ever swapped;
- one PASSED proof per operator requirement, each saying whether it is CI or
  live (C1) evidence and, when live, naming the run.

The receipt format is documented in
``docs/graph-intelligence/GRAPH_ON_QUALIFICATION_RECEIPT.md``. This module
checks a receipt; it never writes one, holds no credential, and refuses a
receipt that carries a credential-shaped field. A receipt it accepts is still
not activation: activation is an operator action on C1.

Command (exit 0 only with no violation)::

    python tests/qualification/graph_on_receipt.py RECEIPT.json \\
        --commit <40-hex admitted commit> --profile <deployment.yaml at that commit>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml

SCHEMA = "l9.graph-on-qualification-receipt/v1"

# The operator's five GRAPH-ON requirements (MEM25), in the order stated.
REQUIREMENTS = (
    "production_composition",
    "isolation",
    "restart_recovery",
    "provider_failure",
    "canonical_evidence_binding",
)
EVIDENCE_KINDS = ("ci", "live")

_COMMIT = re.compile(r"[0-9a-f]{40}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
# ``auth`` as a whole word part: NEO4J_AUTH carries user/password
# (tools/ci/c1_graph_ops.sh:166-177), while "author"/"authority" stay allowed.
_SECRET_KEY = re.compile(
    r"password|passwd|token|secret|api[_-]?key|dsn|credential_value"
    r"|(?:^|[_-])auth(?:$|[_-])|authorization",
    re.IGNORECASE,
)
FINGERPRINT_KEY = "L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT"


def profile_environment(profile_text: str) -> dict[str, str]:
    """The runtime environment a deployment profile pins, as strings."""

    profile = yaml.safe_load(profile_text) or {}
    environment = (profile.get("runtime") or {}).get("environment") or {}
    return {str(key): str(value) for key, value in environment.items()}


def _walk_keys(node: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(node, Mapping):
        for key, value in node.items():
            here = f"{path}.{key}" if path else str(key)
            yield here, value
            yield from _walk_keys(value, here)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk_keys(value, f"{path}[{index}]")


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def violations(receipt: Mapping[str, Any], *, admitted_commit: str, profile_text: str) -> list[str]:
    """Every reason ``receipt`` does not bind ``admitted_commit`` and its profile."""

    found: list[str] = []
    if receipt.get("schema") != SCHEMA:
        found.append(f"schema must be {SCHEMA}")

    commit = receipt.get("admitted_commit")
    if not (isinstance(commit, str) and _COMMIT.fullmatch(commit)):
        found.append("admitted_commit must be a full 40-hex lowercase commit")
    elif commit != admitted_commit:
        found.append("admitted_commit is not the commit being admitted")

    profile_digest = hashlib.sha256(profile_text.encode("utf-8")).hexdigest()
    if receipt.get("profile_sha256") != profile_digest:
        found.append("profile_sha256 does not match the deployment profile at the admitted commit")

    environment = profile_environment(profile_text)
    if environment.get("L9_MEMORY_STORE_BACKEND") != "postgres":
        found.append("profile does not keep PostgreSQL as the canonical store")
    if environment.get("L9_MEMORY_GRAPH_BACKEND") != "neo4j":
        found.append("profile is not the GRAPH-ON shape (L9_MEMORY_GRAPH_BACKEND != neo4j)")
    if environment.get("L9_MEMORY_GRAPH_REQUIRED", "false").strip().lower() not in ("", "false"):
        found.append("profile marks the graph required; a graph failure would gate canonical")

    fingerprint = receipt.get("schema_fingerprint")
    pinned = environment.get(FINGERPRINT_KEY, "")
    if not (isinstance(fingerprint, str) and _DIGEST.fullmatch(fingerprint)):
        found.append("schema_fingerprint must be a 64-hex digest reported by the live reader")
    elif not pinned:
        found.append(f"profile pins no {FINGERPRINT_KEY}")
    elif pinned != fingerprint:
        found.append("schema_fingerprint differs from the profile's pinned fingerprint")

    substrate = receipt.get("substrate")
    if not isinstance(substrate, Mapping) or not all(
        _text(substrate.get(key)) for key in ("neo4j_version", "neo4j_edition", "gds_version")
    ):
        found.append("substrate must name neo4j_version, neo4j_edition and gds_version")

    separation = receipt.get("credential_separation")
    if not isinstance(separation, Mapping) or not (
        _text(separation.get("reader_user")) and _text(separation.get("writer_user"))
    ):
        found.append("credential_separation must name reader_user and writer_user")
    elif separation["reader_user"] == separation["writer_user"]:
        # Decision (d) (CTO ANSWER MEM-Q29): the reader has its own user. The
        # shared-credential exception (c) was not chosen, so nothing admits it.
        found.append(
            "the graph reader shares Graphiti's credential (decision (d) requires its own)"
        )

    proofs = receipt.get("proofs")
    by_requirement: dict[str, Mapping[str, Any]] = {}
    if isinstance(proofs, list):
        for proof in proofs:
            if isinstance(proof, Mapping) and isinstance(proof.get("requirement"), str):
                if proof["requirement"] in by_requirement:
                    found.append(f"requirement {proof['requirement']} has more than one proof")
                by_requirement[proof["requirement"]] = proof
    for requirement in REQUIREMENTS:
        proof = by_requirement.get(requirement)
        if proof is None:
            found.append(f"requirement {requirement} has no proof")
            continue
        if proof.get("status") != "PASSED":
            found.append(f"requirement {requirement} is not PASSED")
        if proof.get("kind") not in EVIDENCE_KINDS:
            found.append(f"requirement {requirement} must say whether it is ci or live evidence")
        if not _text(proof.get("evidence")):
            found.append(f"requirement {requirement} names no evidence")
        if not _text(proof.get("run_ref")):
            found.append(f"requirement {requirement} names no run")
    for extra in sorted(set(by_requirement) - set(REQUIREMENTS)):
        found.append(f"unknown requirement {extra}")

    for path, value in _walk_keys(receipt):
        leaf = path.rsplit(".", 1)[-1]
        if _SECRET_KEY.search(leaf) and value not in (None, ""):
            found.append(f"receipt carries a credential-shaped field: {path}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--profile", required=True, type=Path)
    args = parser.parse_args(argv)
    receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
    problems = violations(
        receipt,
        admitted_commit=args.commit,
        profile_text=args.profile.read_text(encoding="utf-8"),
    )
    for problem in problems:
        print(f"VIOLATION: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("GRAPH-ON qualification receipt binds the admitted commit and schema")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
