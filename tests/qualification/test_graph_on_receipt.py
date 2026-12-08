# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/test_graph_on_receipt.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""The GRAPH-ON qualification receipt binds one commit, one profile and one graph (MEM-GQ1).

Offline: needs no Neo4j, no network and no credential. The profiles below are
synthesized from the deployed profile's own environment so the binder is
exercised against the real key names, never a parallel vocabulary.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from tests.qualification.graph_on_receipt import (
    FINGERPRINT_KEY,
    REQUIREMENTS,
    SCHEMA,
    main,
    profile_environment,
    violations,
)

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".l9" / "deployment.yaml"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
FINGERPRINT = "ab" * 32


def _profile(**environment_overrides: str | None) -> str:
    profile = yaml.safe_load(PROFILE.read_text(encoding="utf-8"))
    environment = profile["runtime"]["environment"]
    environment[FINGERPRINT_KEY] = FINGERPRINT
    for key, value in environment_overrides.items():
        if value is None:
            environment.pop(key, None)
        else:
            environment[key] = value
    return yaml.safe_dump(profile, sort_keys=False)


def _receipt(profile_text: str) -> dict:
    return {
        "schema": SCHEMA,
        "admitted_commit": COMMIT,
        "profile_sha256": hashlib.sha256(profile_text.encode("utf-8")).hexdigest(),
        "schema_fingerprint": FINGERPRINT,
        "substrate": {
            "neo4j_version": "5.26.31",
            "neo4j_edition": "community",
            "gds_version": "2.13.13",
        },
        "credential_separation": {"reader_user": "l9_graph_reader", "writer_user": "graphiti"},
        "proofs": [
            {
                "requirement": requirement,
                "status": "PASSED",
                "kind": "live",
                "evidence": f"procedure step for {requirement}",
                "run_ref": "c1-qualification-run-1",
            }
            for requirement in REQUIREMENTS
        ],
    }


def test_the_deployed_profile_is_read_by_its_own_key_names() -> None:
    environment = profile_environment(PROFILE.read_text(encoding="utf-8"))
    assert environment["L9_MEMORY_GRAPH_BACKEND"] == "neo4j"
    assert environment["L9_MEMORY_STORE_BACKEND"] == "postgres"


def test_a_complete_receipt_binds() -> None:
    profile_text = _profile()
    assert (
        violations(_receipt(profile_text), admitted_commit=COMMIT, profile_text=profile_text) == []
    )


def _mutated(mutate, profile_text: str | None = None) -> list[str]:
    profile_text = profile_text or _profile()
    receipt = _receipt(profile_text)
    mutate(receipt)
    return violations(receipt, admitted_commit=COMMIT, profile_text=profile_text)


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda r: r.update(schema="other"), "schema must be"),
        (lambda r: r.update(admitted_commit=COMMIT[:12]), "full 40-hex"),
        (lambda r: r.update(admitted_commit="f" * 40), "not the commit being admitted"),
        (lambda r: r.update(profile_sha256="0" * 64), "profile_sha256 does not match"),
        (lambda r: r.update(schema_fingerprint="cd" * 32), "differs from the profile's pinned"),
        (lambda r: r.update(schema_fingerprint="short"), "64-hex digest"),
        (lambda r: r["substrate"].pop("gds_version"), "substrate must name"),
        (
            lambda r: r["credential_separation"].update(writer_user="l9_graph_reader"),
            "shares Graphiti's credential",
        ),
        (lambda r: r["proofs"].pop(), "has no proof"),
        (lambda r: r["proofs"][0].update(status="FAILED"), "is not PASSED"),
        (lambda r: r["proofs"][1].update(kind="assumed"), "ci or live"),
        (lambda r: r["proofs"][2].update(run_ref=""), "names no run"),
        (lambda r: r["proofs"].append(copy.deepcopy(r["proofs"][0])), "more than one proof"),
        (lambda r: r["substrate"].update(neo4j_password="x"), "credential-shaped field"),
    ],
)
def test_every_unbound_receipt_is_refused(mutate, expected) -> None:
    found = _mutated(mutate)
    assert any(expected in item for item in found), found


def test_a_recorded_exception_never_admits_a_shared_credential() -> None:
    """Decision (d) (CTO ANSWER MEM-Q29, lane spec section 1) did not choose the
    shared-credential exception (c): an exception_ref must not bind a receipt whose
    reader shares Graphiti's credential (auditor, memory#300)."""

    def shared(receipt: dict) -> None:
        receipt["credential_separation"].update(
            writer_user="l9_graph_reader", exception_ref="docs/graph-intelligence/NEO4J_BINDING.md"
        )

    assert _mutated(shared), "a shared reader/writer credential bound despite decision (d)"


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({FINGERPRINT_KEY: None}, f"profile pins no {FINGERPRINT_KEY}"),
        ({"L9_MEMORY_GRAPH_REQUIRED": "true"}, "marks the graph required"),
        ({"L9_MEMORY_STORE_BACKEND": "sqlite"}, "PostgreSQL as the canonical store"),
        ({"L9_MEMORY_GRAPH_BACKEND": "none"}, "not the GRAPH-ON shape"),
    ],
)
def test_the_profile_itself_must_keep_the_graph_derived_and_pinned(overrides, expected) -> None:
    profile_text = _profile(**overrides)
    found = violations(_receipt(profile_text), admitted_commit=COMMIT, profile_text=profile_text)
    assert any(expected in item for item in found), found


def test_the_command_exits_nonzero_on_a_violation(tmp_path, capsys) -> None:
    profile_text = _profile()
    profile = tmp_path / "deployment.yaml"
    profile.write_text(profile_text, encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(_receipt(profile_text)), encoding="utf-8")
    assert main([str(receipt), "--commit", COMMIT, "--profile", str(profile)]) == 0
    assert main([str(receipt), "--commit", "e" * 40, "--profile", str(profile)]) == 1
    assert "not the commit being admitted" in capsys.readouterr().err


# --- Auditor findings (memory#300 @60febf6, CTO MEM-A42) ---------------------
# Criteria: the binder accepts only separated credentials and no credential
# field. Every value below is a scanner-safe sentinel, never credential-shaped.


def test_audit_mem_gq1_a_shared_credential_is_refused_even_with_an_exception_ref() -> None:
    """``graph_on_receipt.py:139-144`` binds reader_user == writer_user whenever
    ``exception_ref`` is any non-empty string, so a receipt for the rejected
    option (c) binds and can gate activation."""

    def shared(receipt: dict) -> None:
        receipt["credential_separation"] = {
            "reader_user": "neo4j",
            "writer_user": "neo4j",
            "exception_ref": "docs/graph-intelligence/NEO4J_BINDING.md",
        }

    assert _mutated(shared), "a shared reader/writer credential bound despite decision (d)"


# ``NEO4J_AUTH`` carries the substrate's credential
# (``tools/ci/c1_graph_ops.sh:166-177``); the credential-field pattern
# (``graph_on_receipt.py:65-67`` at 60febf6) had no ``auth`` term, so a receipt
# carrying it bound. The value is a redaction sentinel: the field name is the
# finding. One named test per placement.
AUTH_FIELD = "neo4j_auth"
REDACTED = "redacted-sentinel"


def _refuses_auth_field(carry) -> None:
    found = _mutated(carry)
    assert any("credential-shaped field" in item for item in found), found


def test_audit_mem_gq1_an_auth_field_in_substrate_is_refused() -> None:
    def carry(receipt: dict) -> None:
        receipt["substrate"][AUTH_FIELD] = REDACTED

    _refuses_auth_field(carry)


def test_audit_mem_gq1_an_auth_field_in_credential_separation_is_refused() -> None:
    def carry(receipt: dict) -> None:
        receipt["credential_separation"][AUTH_FIELD] = REDACTED

    _refuses_auth_field(carry)


def test_audit_mem_gq1_an_upper_case_auth_field_at_top_level_is_refused() -> None:
    def carry(receipt: dict) -> None:
        receipt[AUTH_FIELD.upper()] = REDACTED

    _refuses_auth_field(carry)
