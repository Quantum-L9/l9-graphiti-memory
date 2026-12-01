"""The offline five-actor proof kit: plan generation and evidence validation.

Evidence here is fixture JSON shaped like the real tool results
(``WriteReceipt``, ``memory.get``, ``SearchReceipt``, public ``/healthz``,
``l9.memory.oauth-pkce-receipt/v1``). Nothing touches a network.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import socket
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import version

ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = ROOT / "tools" / "assurance" / "memory_five_actor_proof.py"


def _load_tool() -> Any:
    spec = importlib.util.spec_from_file_location("memory_five_actor_proof", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load_tool()
RUN_ID = "20261201T180000Z"
NONCES = {actor: f"l9p{index:016x}" for index, actor in enumerate(tool.ACTORS, start=1)}
DIGEST = "a" * 64


@pytest.fixture
def plan() -> dict[str, Any]:
    return tool.build_plan(RUN_ID, NONCES)


def _record(plan: dict[str, Any], actor: str, record_id: str) -> dict[str, Any]:
    arguments = plan["actors"][actor]["write_arguments"]
    return {
        "record_id": record_id,
        "namespace": tool.NAMESPACE,
        "memory_class": "observation",
        "content": arguments["content"],
        "provenance": {
            "source": "mcp",
            "source_agent_id": actor,
            "tool": "memory.write_agent",
            "extraction_method": "direct-mcp/v1",
        },
        "state": "active",
        "tags": sorted(arguments["tags"]),
        "normalized_digest": DIGEST,
        "original_digest": DIGEST,
        "idempotency_key": arguments["idempotency_key"],
        "created_by": "tenant:subject",
    }


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _evidence(plan: dict[str, Any], root: Path) -> Path:
    """A complete, passing evidence directory for ``plan``."""

    _write(
        root / "healthz.json",
        {"status": "complete", "package_version": tool.EXPECTED_PACKAGE_VERSION},
    )
    for actor in tool.ACTORS:
        spec = plan["actors"][actor]
        record_id = str(uuid.uuid4())
        record = _record(plan, actor, record_id)
        _write(
            root / spec["evidence"]["write"],
            {
                "schema": tool.WRITE_SCHEMA,
                "actor": actor,
                "tool": "memory.write_agent",
                "arguments": spec["write_arguments"],
                "result": {
                    "status": "admitted",
                    "record_id": record_id,
                    "namespace": tool.NAMESPACE,
                    "normalized_digest": DIGEST,
                    "idempotency_key": spec["write_arguments"]["idempotency_key"],
                    "idempotency_key_supplied": True,
                    "authorization": {"allowed": True, "namespace": tool.NAMESPACE},
                    "warnings": [],
                },
            },
        )
        reader = spec["read_by"]
        _write(
            root / spec["evidence"]["get"],
            {
                "schema": tool.READ_SCHEMA,
                "reader": reader,
                "tool": "memory.get",
                "arguments": {"record_id": record_id},
                "result": {"found": True, "record": record},
            },
        )
        _write(
            root / spec["evidence"]["search"],
            {
                "schema": tool.READ_SCHEMA,
                "reader": reader,
                "tool": "mcp__claude_ai_L9-Memory__memory_search",
                "arguments": {"query": spec["nonce"], "namespaces": [tool.NAMESPACE]},
                "result": {
                    "status": "complete",
                    "query": spec["nonce"],
                    "namespaces_authorized": [tool.NAMESPACE],
                    "hits": [{"record": record, "score": 0.9}],
                },
            },
        )
        client = tool.client_for(actor)
        _write(
            root / spec["evidence"]["login"],
            {
                "schema": tool.PKCE_RECEIPT_SCHEMA,
                "status": "passed",
                "failed_checks": [],
                "subject": {
                    "resource": tool.MEMORY_RESOURCE_IDENTIFIER,
                    "client_id_sha256": tool.sha256(client.client_id),
                },
                "receipt_sha256": "sha256:" + "b" * 64,
            },
        )
    return root


def _by_name(checks: list[Any]) -> dict[str, Any]:
    return {check.name: check for check in checks}


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# ----------------------------------------------------------------------- constants


def test_constants_match_the_package() -> None:
    assert tool.MEMORY_RESOURCE_IDENTIFIER == version.MEMORY_RESOURCE_IDENTIFIER
    assert tool.EXPECTED_PACKAGE_VERSION == version.PACKAGE_VERSION


def test_five_actors_on_five_distinct_clients() -> None:
    assert tool.ACTORS == ("claude-code", "cursor", "manus", "codex", "gemini")
    assert len({client.client_id for client in tool.CLIENTS}) == 5


# ---------------------------------------------------------------------------- plan


def test_read_matrix_reads_every_record_once_and_never_its_own() -> None:
    matrix = tool.READ_MATRIX
    assert all(reader != author for reader, author in matrix.items())
    assert sorted(matrix) == sorted(tool.ACTORS)
    assert sorted(matrix.values()) == sorted(tool.ACTORS)


def test_plan_payloads_carry_a_unique_nonce_per_actor(plan: dict[str, Any]) -> None:
    for actor, spec in plan["actors"].items():
        arguments = spec["write_arguments"]
        assert arguments["namespace"] == "l9-graphiti-memory"
        assert spec["nonce"] in arguments["content"]
        assert spec["nonce"] in arguments["idempotency_key"]
        assert f"agent:{actor}" in arguments["tags"]
        assert spec["reads"] != actor and spec["read_by"] != actor
        assert "--idempotency-key " + arguments["idempotency_key"] in spec["agent_write_build"]
    generated = tool.build_plan(RUN_ID)
    nonces = [spec["nonce"] for spec in generated["actors"].values()]
    assert len(set(nonces)) == 5
    assert all(tool._NONCE.match(nonce) for nonce in nonces)


def test_plan_refuses_a_bad_run_id_and_shared_nonces() -> None:
    with pytest.raises(ValueError):
        tool.build_plan("bad id!")
    with pytest.raises(ValueError):
        tool.build_plan(RUN_ID, {actor: "l9p" + "0" * 16 for actor in tool.ACTORS})


def test_plan_command_never_replaces_a_plan(tmp_path: Path) -> None:
    assert tool.main(["plan", "--out-dir", str(tmp_path), "--run-id", RUN_ID]) == 0
    first = (tmp_path / "plan.json").read_text(encoding="utf-8")
    assert tool.main(["plan", "--out-dir", str(tmp_path), "--run-id", RUN_ID]) == 2
    assert (tmp_path / "plan.json").read_text(encoding="utf-8") == first


# ------------------------------------------------------------------------ validate


def test_complete_evidence_passes_every_check(
    plan: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence = _evidence(plan, tmp_path)

    def no_network(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("the validator opened a socket")

    monkeypatch.setattr(socket, "socket", no_network)
    checks = tool.validate(plan, evidence)
    assert [c.name for c in checks if not c.passed] == []
    # plan + health + 5 writes + 10 cross-reads + 5 logins
    assert len(checks) == 22


def test_main_exit_codes(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path / "evidence")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    argv = ["validate", "--plan", str(plan_path), "--evidence", str(evidence)]
    assert tool.main(argv) == 0
    (evidence / "healthz.json").unlink()
    assert tool.main(argv) == 1
    assert tool.main(["validate", "--plan", str(tmp_path / "none.json"), "--evidence", "x"]) == 2


def test_empty_evidence_fails_every_evidence_check(plan: dict[str, Any], tmp_path: Path) -> None:
    checks = tool.validate(plan, tmp_path)
    assert [c.name for c in checks if c.passed] == ["plan"]


def test_write_by_another_actor_fails_write_and_reads(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["actors"]["codex"]

    def spoof(data: dict[str, Any]) -> None:
        data["result"]["record"]["provenance"]["source_agent_id"] = "cursor"

    _edit(evidence / spec["evidence"]["get"], spoof)
    checks = _by_name(tool.validate(plan, evidence))
    reader = spec["read_by"]
    failed = checks[f"cross-read get {reader} -> codex"]
    assert not failed.passed
    assert any("source_agent_id" in reason for reason in failed.reasons)


def test_dry_run_or_rejected_write_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    gemini = evidence / plan["actors"]["gemini"]["evidence"]["write"]
    _edit(gemini, lambda d: d["result"].update(warnings=["dry_run: evaluated only"]))
    manus = evidence / plan["actors"]["manus"]["evidence"]["write"]
    _edit(manus, lambda d: d["result"].update(status="quarantined"))
    checks = _by_name(tool.validate(plan, evidence))
    assert not checks["write gemini"].passed
    assert not checks["write manus"].passed
    # A read cannot pass for a write that did not.
    assert not checks[f"cross-read get {plan['actors']['manus']['read_by']} -> manus"].passed


def test_search_must_return_the_record_completely(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    cursor = plan["actors"]["cursor"]
    _edit(evidence / cursor["evidence"]["search"], lambda d: d["result"].update(hits=[]))
    claude = plan["actors"]["claude-code"]
    _edit(evidence / claude["evidence"]["search"], lambda d: d["result"].update(status="partial"))
    checks = _by_name(tool.validate(plan, evidence))
    assert not checks[f"cross-read search {cursor['read_by']} -> cursor"].passed
    assert not checks[f"cross-read search {claude['read_by']} -> claude-code"].passed


def test_read_filed_under_the_wrong_reader_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["actors"]["cursor"]
    _edit(evidence / spec["evidence"]["get"], lambda d: d.update(reader="cursor"))
    checks = _by_name(tool.validate(plan, evidence))
    assert not checks[f"cross-read get {spec['read_by']} -> cursor"].passed


def test_self_reading_plan_is_refused(plan: dict[str, Any], tmp_path: Path) -> None:
    bad = copy.deepcopy(plan)
    bad["read_matrix"]["cursor"] = "cursor"
    checks = tool.validate(bad, _evidence(plan, tmp_path))
    assert len(checks) == 1 and not checks[0].passed


def test_healthz_must_name_the_release(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    _edit(evidence / "healthz.json", lambda d: d.update(package_version="3.0.0"))
    assert not _by_name(tool.validate(plan, evidence))["healthz"].passed
    assert _by_name(tool.validate(plan, evidence, expected_version="3.0.0"))["healthz"].passed


def test_pkce_receipt_for_another_client_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    path = evidence / plan["actors"]["codex"]["evidence"]["login"]
    other = tool.client_for("cursor").client_id
    _edit(path, lambda d: d["subject"].update(client_id_sha256=tool.sha256(other)))
    checks = _by_name(tool.validate(plan, evidence))
    assert not checks["login codex-native"].passed


def test_host_login_evidence_is_accepted_when_complete(
    plan: dict[str, Any], tmp_path: Path
) -> None:
    evidence = _evidence(plan, tmp_path)
    client = tool.client_for("manus")
    host = {
        "schema": tool.HOST_LOGIN_SCHEMA,
        "client": client.key,
        "client_id_sha256": tool.sha256(client.client_id),
        "resource": tool.MEMORY_RESOURCE_IDENTIFIER,
        "connected": True,
        "tools_listed": ["memory.write_agent", "memory.get", "memory.search"],
        "observed_at": "2026-12-02T10:00:00Z",
        "observation": "Manus connector shows Connected after the Auth0 login",
    }
    path = evidence / plan["actors"]["manus"]["evidence"]["login"]
    path.write_text(json.dumps(host), encoding="utf-8")
    assert _by_name(tool.validate(plan, evidence))["login manus-native"].passed
    host["connected"] = False
    path.write_text(json.dumps(host), encoding="utf-8")
    assert not _by_name(tool.validate(plan, evidence))["login manus-native"].passed


def test_malformed_json_fails_closed(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    (evidence / plan["actors"]["gemini"]["evidence"]["write"]).write_text("{", encoding="utf-8")
    check = _by_name(tool.validate(plan, evidence))["write gemini"]
    assert not check.passed and "not JSON" in check.reasons[0]
