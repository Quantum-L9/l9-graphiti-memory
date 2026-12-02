"""The offline 3.2.0 live-proof kit: plan generation and evidence validation.

Fixture evidence is shaped like the real tool results (WriteReceipt,
``memory.get``, SearchReceipt with the M-C1 selector echo, public /healthz).
Nothing touches a network.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import socket
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = ROOT / "tools" / "assurance" / "memory_320_live_proof.py"


def _load_tool() -> Any:
    spec = importlib.util.spec_from_file_location("memory_320_live_proof", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load_tool()
RUN_ID = "20261202T090000Z"
STARTED = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
NONCES = {
    key: f"l9q{index:016x}"
    for index, key in enumerate(("s1-claude-code", "s1-cursor", "s2", "s4", "s5"), start=1)
}
RELEASE = "3.3.0"
LATER = (STARTED + timedelta(minutes=5)).isoformat()


@pytest.fixture
def plan() -> dict[str, Any]:
    return tool.build_plan(RUN_ID, nonces=NONCES, started_at=STARTED, release=RELEASE)


def _put(root: Path, relative: str, data: dict[str, Any]) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _record(arguments: dict[str, Any], author: str, record_id: str, **extra: Any) -> dict[str, Any]:
    record = {
        "record_id": record_id,
        "namespace": arguments["namespace"],
        "content": arguments["content"],
        "idempotency_key": arguments["idempotency_key"],
        "tags": sorted(t.lower() for t in arguments["tags"]),
        "temporal": {"recorded_at": LATER},
        "provenance": {
            "source_agent_id": author,
            "tool": "memory.write_agent",
            "source_trust": 0.8,
        },
        "state": "active",
    }
    record.update(extra)
    return record


def _write(root: Path, relative: str, actor: str, arguments: dict[str, Any], warnings=()) -> str:
    record_id = str(uuid.uuid4())
    _put(
        root,
        relative,
        {
            "schema": tool.WRITE_SCHEMA,
            "actor": actor,
            "tool": "memory.write_agent",
            "arguments": arguments,
            "result": {
                "status": "admitted",
                "record_id": record_id,
                "namespace": arguments["namespace"],
                "idempotency_key": arguments["idempotency_key"],
                "warnings": list(warnings),
            },
        },
    )
    return record_id


def _read(root: Path, relative: str, reader: str, tool_name: str, arguments, result) -> None:
    _put(
        root,
        relative,
        {
            "schema": tool.READ_SCHEMA,
            "reader": reader,
            "tool": tool_name,
            "arguments": arguments,
            "result": result,
        },
    )


def _evidence(plan: dict[str, Any], root: Path) -> Path:
    _put(root, "healthz.json", {"status": "complete", "package_version": RELEASE})
    _read(
        root,
        "capabilities.json",
        tool.SINGLE_WRITER,
        "memory.capabilities",
        {},
        {tool.CAPABILITY_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V2},
    )
    for author, spec in plan["s1_author_read"].items():
        record_id = _write(root, spec["evidence"]["write"], author, spec["write"])
        _read(
            root,
            spec["evidence"]["search"],
            spec["reader"],
            "memory.search",
            spec["search"],
            {
                "status": "complete",
                "query": spec["nonce"],
                tool.RECEIPT_AUTHOR: author,
                tool.RECEIPT_RECORDED_AFTER: plan["recorded_after"],
                tool.RECEIPT_READER: spec["reader"],
                tool.RECEIPT_READER_SURFACE: "l9.surface-registry/global@1#cursor-ide",
                tool.RECEIPT_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V2,
                "hits": [{"record": _record(spec["write"], author, record_id), "score": 0.9}],
            },
        )
    s2 = plan["s2_campaign_fact"]
    hits = []
    for namespace, arguments in s2["writes"].items():
        record_id = _write(root, s2["evidence"]["writes"][namespace], s2["writer"], arguments)
        hits.append({"record": _record(arguments, s2["writer"], record_id), "score": 0.5})
    _read(
        root,
        s2["evidence"]["search"],
        s2["writer"],
        "mcp__claude_ai_L9-Memory__memory_search",
        s2["search"],
        {
            "status": "complete",
            "namespaces_authorized": [tool.PRIMARY_NAMESPACE, tool.SECOND_NAMESPACE],
            tool.RECEIPT_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V1,
            "hits": hits,
        },
    )
    s4 = plan["s4_trust_clamp"]
    record_id = _write(
        root,
        s4["evidence"]["write"],
        s4["writer"],
        s4["write"],
        warnings=[f"{tool.TRUST_CLAMPED_WARNING}: source_trust 1.0 exceeds the cap 0.8"],
    )
    _read(
        root,
        s4["evidence"]["get"],
        s4["writer"],
        "memory.get",
        {"record_id": record_id},
        {"found": True, "record": _record(s4["write"], s4["writer"], record_id)},
    )
    s5 = plan["s5_surface_claim"]
    record_id = _write(
        root,
        s5["evidence"]["write"],
        s5["writer"],
        s5["write"],
        warnings=[f"{tool.SURFACE_CLAIM_WARNING}: caller tag is not this principal's surface"],
    )
    stored = [t for t in s5["write"]["tags"] if t != tool.FORGED_SURFACE]
    stored += [tool.CLAIMED_PREFIX + tool.FORGED_SURFACE, "surface:claude-code-web"]
    _read(
        root,
        s5["evidence"]["get"],
        s5["writer"],
        "memory.get",
        {"record_id": record_id},
        {
            "found": True,
            "record": _record(s5["write"], s5["writer"], record_id, tags=sorted(stored)),
        },
    )
    return root


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _by_name(checks: list[Any]) -> dict[str, Any]:
    return {check.name: check for check in checks}


def _failed(checks: list[Any]) -> list[str]:
    return [check.name for check in checks if not check.passed]


# ---------------------------------------------------------------------------- plan


def test_plan_covers_the_five_criteria(plan: dict[str, Any]) -> None:
    s1 = plan["s1_author_read"]
    assert {author: spec["reader"] for author, spec in s1.items()} == {
        "claude-code": "cursor",
        "cursor": "claude-code",
    }
    for author, spec in s1.items():
        assert spec["search"][tool.SELECTOR_AUTHOR] == author
        assert spec["search"][tool.SELECTOR_RECORDED_AFTER] == "2026-12-02T09:00:00Z"
    s2 = plan["s2_campaign_fact"]
    keys = {args["idempotency_key"] for args in s2["writes"].values()}
    assert keys == {s2["idempotency_key"]}
    assert set(s2["writes"]) == {"l9-graphiti-memory", "cursor-governance"}
    assert s2["search"]["namespaces"] == ["l9-graphiti-memory", "cursor-governance"]
    assert s2["search"]["tags"] == [s2["tag"]]
    assert plan["s4_trust_clamp"]["write"]["source_trust"] == 1.0
    assert tool.FORGED_SURFACE in plan["s5_surface_claim"]["write"]["tags"]


def test_plan_refuses_bad_input_and_never_overwrites(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        tool.build_plan("no spaces allowed", release=RELEASE)
    with pytest.raises(ValueError):
        tool.build_plan(RUN_ID, release="latest")
    with pytest.raises(ValueError):
        tool.build_plan(RUN_ID, nonces={key: "l9q" + "0" * 16 for key in NONCES}, release=RELEASE)
    assert (
        tool.main(["plan", "--out-dir", str(tmp_path), "--run-id", RUN_ID, "--release", RELEASE])
        == 0
    )
    assert (
        tool.main(["plan", "--out-dir", str(tmp_path), "--run-id", RUN_ID, "--release", RELEASE])
        == 2
    )


# ------------------------------------------------------------------------ validate


def test_complete_evidence_passes_offline(
    plan: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence = _evidence(plan, tmp_path)

    def no_network(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("the validator opened a socket")

    monkeypatch.setattr(socket, "socket", no_network)
    checks = tool.validate(plan, evidence)
    assert _failed(checks) == []
    # plan, healthz, capabilities, 2 x (author read + reader named), campaign, trust, surface
    assert len(checks) == 10


def test_main_exit_codes(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path / "evidence")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    argv = ["validate", "--plan", str(plan_path), "--evidence", str(evidence)]
    assert tool.main(argv) == 0
    (evidence / "s4" / "get.json").unlink()
    assert tool.main(argv) == 1


def test_empty_evidence_fails_every_criterion(plan: dict[str, Any], tmp_path: Path) -> None:
    assert [c.name for c in tool.validate(plan, tmp_path) if c.passed] == ["plan"]


def test_author_selector_that_did_not_filter_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["claude-code"]
    stranger = _record(plan["s1_author_read"]["cursor"]["write"], "cursor", str(uuid.uuid4()))
    _edit(
        evidence / spec["evidence"]["search"],
        lambda d: d["result"]["hits"].append({"record": stranger, "score": 0.1}),
    )
    assert _failed(tool.validate(plan, evidence)) == ["1 author read cursor finds claude-code"]


def test_write_envelope_with_unplanned_payload_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    """A receipt that names the planned key is not proof the planned body was sent."""

    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["cursor"]
    _edit(
        evidence / spec["evidence"]["write"],
        lambda d: d["arguments"].update(content="payload that was not in the plan"),
    )
    check = _by_name(tool.validate(plan, evidence))["1 author read claude-code finds cursor"]
    assert not check.passed
    assert any("sent content" in reason for reason in check.reasons)


def test_author_read_hit_with_other_content_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    """The author selector's hit must be the nonce-bearing write, not another record."""

    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["claude-code"]
    _edit(
        evidence / spec["evidence"]["search"],
        lambda d: d["result"]["hits"][0]["record"].update(
            content="stale evidence from an earlier proof run"
        ),
    )
    check = _by_name(tool.validate(plan, evidence))["1 author read cursor finds claude-code"]
    assert not check.passed
    assert any("content" in reason for reason in check.reasons)


def test_hit_recorded_before_the_window_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["cursor"]
    early = (STARTED - timedelta(minutes=1)).isoformat()
    _edit(
        evidence / spec["evidence"]["search"],
        lambda d: d["result"]["hits"][0]["record"]["temporal"].update(recorded_at=early),
    )
    assert _failed(tool.validate(plan, evidence)) == ["1 author read claude-code finds cursor"]


def test_receipt_without_the_reader_fails_only_criterion_three(
    plan: dict[str, Any], tmp_path: Path
) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["claude-code"]
    _edit(evidence / spec["evidence"]["search"], lambda d: d["result"].pop(tool.RECEIPT_READER))
    assert _failed(tool.validate(plan, evidence)) == ["3 reader named (cursor)"]


def test_campaign_search_must_return_both_namespaces(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    path = evidence / plan["s2_campaign_fact"]["evidence"]["search"]
    _edit(path, lambda d: d["result"].update(hits=d["result"]["hits"][:1]))
    assert _failed(tool.validate(plan, evidence)) == [
        "2 campaign fact in two namespaces, one tagged search"
    ]


def test_campaign_hit_with_substituted_content_and_author_fails(
    plan: dict[str, Any], tmp_path: Path
) -> None:
    """Same record id, namespace, key and tag is not the planned fact."""

    evidence = _evidence(plan, tmp_path)
    s2 = plan["s2_campaign_fact"]
    path = evidence / s2["evidence"]["search"]

    def substitute(data: dict[str, Any]) -> None:
        record = data["result"]["hits"][0]["record"]
        record["content"] = "a different fact that shares the key and the tag"
        record["provenance"]["source_agent_id"] = "cursor"

    _edit(path, substitute)
    check = _by_name(tool.validate(plan, evidence))[
        "2 campaign fact in two namespaces, one tagged search"
    ]
    assert not check.passed
    assert any("content" in reason for reason in check.reasons)
    assert any("source_agent_id" in reason for reason in check.reasons)


def test_get_of_a_different_body_is_not_the_planned_write(
    plan: dict[str, Any], tmp_path: Path
) -> None:
    """record_id agreement does not prove the stored body or its author."""

    evidence = _evidence(plan, tmp_path)
    s4 = plan["s4_trust_clamp"]
    _edit(
        evidence / s4["evidence"]["get"],
        lambda d: d["result"]["record"].update(
            content="stale body filed under the planned record id",
            provenance={
                **d["result"]["record"]["provenance"],
                "source_agent_id": "cursor",
            },
        ),
    )
    check = _by_name(tool.validate(plan, evidence))["4 trust above cap clamped with a warning"]
    assert not check.passed
    assert any("content" in reason for reason in check.reasons)
    assert any("source_agent_id" in reason for reason in check.reasons)


def test_unclamped_trust_or_missing_warning_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    s4 = plan["s4_trust_clamp"]["evidence"]
    _edit(
        evidence / s4["get"],
        lambda d: d["result"]["record"]["provenance"].update(source_trust=1.0),
    )
    check = _by_name(tool.validate(plan, evidence))["4 trust above cap clamped with a warning"]
    assert not check.passed and "stored source_trust" in check.reasons[0]
    _edit(evidence / s4["write"], lambda d: d["result"].update(warnings=[]))
    check = _by_name(tool.validate(plan, evidence))["4 trust above cap clamped with a warning"]
    assert any(tool.TRUST_CLAMPED_WARNING in reason for reason in check.reasons)


def test_forged_surface_stored_verbatim_fails(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    s5 = plan["s5_surface_claim"]["evidence"]
    _edit(
        evidence / s5["get"],
        lambda d: d["result"]["record"].update(tags=[tool.FORGED_SURFACE]),
    )
    check = _by_name(tool.validate(plan, evidence))[
        "5 mismatched surface tag stored as claimed-surface"
    ]
    assert not check.passed
    assert any("forged" in reason for reason in check.reasons)


def test_plan_built_for_other_field_names_is_refused(plan: dict[str, Any], tmp_path: Path) -> None:
    stale = copy.deepcopy(plan)
    stale["bound_names"]["receipt_reader"] = "reader"
    checks = tool.validate(stale, _evidence(plan, tmp_path))
    assert len(checks) == 1 and not checks[0].passed


def test_healthz_must_be_the_deployed_final_release(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    _edit(evidence / "healthz.json", lambda d: d.update(package_version="3.2.0"))
    assert _failed(tool.validate(plan, evidence)) == ["healthz"]
    unversioned = copy.deepcopy(plan)
    unversioned.pop("expected_package_version")
    assert not tool.validate(unversioned, evidence)[0].passed


def test_bound_names_match_the_merged_contracts() -> None:
    """The kit reads the names #215 merged (main df0b1bb), not its own guesses."""

    from l9_graphite_memory.contracts import (
        SEARCH_SELECTOR_CANONICALIZATION_V1,
        SEARCH_SELECTOR_CANONICALIZATION_V2,
    )
    from l9_graphite_memory.contracts.capabilities import ControlPlaneCapabilities
    from l9_graphite_memory.contracts.receipts import HydrationResult, SearchReceipt
    from l9_graphite_memory.contracts.requests import MemorySearchRequest

    assert tool.SELECTOR_CANONICALIZATION_V1 == SEARCH_SELECTOR_CANONICALIZATION_V1
    assert tool.SELECTOR_CANONICALIZATION_V2 == SEARCH_SELECTOR_CANONICALIZATION_V2
    for field in (tool.SELECTOR_AUTHOR, tool.SELECTOR_RECORDED_AFTER):
        assert field in MemorySearchRequest.model_fields
    for field in (
        tool.RECEIPT_AUTHOR,
        tool.RECEIPT_RECORDED_AFTER,
        tool.RECEIPT_READER,
        tool.RECEIPT_READER_SURFACE,
        tool.RECEIPT_CANONICALIZATION,
    ):
        assert field in SearchReceipt.model_fields
    for field in (tool.RECEIPT_READER, tool.RECEIPT_READER_SURFACE):
        assert field in HydrationResult.model_fields
    assert tool.CAPABILITY_CANONICALIZATION in ControlPlaneCapabilities.model_fields


def test_canonicalization_versions_are_enforced(plan: dict[str, Any], tmp_path: Path) -> None:
    evidence = _evidence(plan, tmp_path)
    spec = plan["s1_author_read"]["cursor"]
    _edit(
        evidence / spec["evidence"]["search"],
        lambda d: d["result"].update(
            {tool.RECEIPT_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V1}
        ),
    )
    s2 = plan["s2_campaign_fact"]["evidence"]["search"]
    _edit(
        evidence / s2,
        lambda d: d["result"].update(
            {tool.RECEIPT_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V2}
        ),
    )
    _edit(
        evidence / "capabilities.json",
        lambda d: d["result"].update(
            {tool.CAPABILITY_CANONICALIZATION: tool.SELECTOR_CANONICALIZATION_V1}
        ),
    )
    assert _failed(tool.validate(plan, evidence)) == [
        "capabilities advertise selector canonicalization v2",
        "1 author read claude-code finds cursor",
        "2 campaign fact in two namespaces, one tagged search",
    ]


def test_m_d_warning_names_match_the_merged_code() -> None:
    from l9_graphite_memory import mcp_tools
    from l9_graphite_memory.services import memory_service

    assert tool.TRUST_CLAMPED_WARNING == memory_service.TRUST_CLAMPED_WARNING
    assert tool.SURFACE_CLAIM_WARNING == mcp_tools.SURFACE_CLAIM_WARNING
    assert tool.AGENT_TRUST_CAP == memory_service.AGENT_TRUST_CAP
