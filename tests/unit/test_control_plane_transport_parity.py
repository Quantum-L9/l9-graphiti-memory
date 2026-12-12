# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_control_plane_transport_parity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-09-05

"""ADR-082: every lifecycle operation converges on MemoryService via CLI, MCP, and SDK.

The consumer of these guarantees is Cursor-Governance, which must never
reach a provider directly. The cases here are the ones its runtime binding
and control-plane client depend on: a CLI ``close`` whose exit code is a
canonical verdict, an idempotent close that yields exactly one logical close,
a capability receipt that names the contract instead of leaving the consumer
to infer it from tool presence, and a governed continuation candidate that
round-trips losslessly through the canonical store.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from l9_graphite_memory import cli
from l9_graphite_memory.contracts import (
    LIFECYCLE_OPERATIONS,
    CloseRequest,
    ControlPlaneCapabilities,
    MemorySearchRequest,
    MemoryState,
    OperationStatus,
    PhaseLockRequest,
)
from l9_graphite_memory.contracts.generated_data import (
    GovernedMemoryCandidate,
    MemoryCandidateIngestionStatus,
)
from l9_graphite_memory.mcp_tools import MCPToolApplication, tool_definitions
from l9_graphite_memory.sdk import MemorySDK
from l9_graphite_memory.services import GeneratedDataService
from l9_graphite_memory.version import CONTROL_PLANE_CONTRACT_VERSION

HEAD_SHA = "b" * 40


@pytest.fixture
def cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Isolated sqlite runtime for CLI invocations; namespace is explicit."""

    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_NAMESPACE", "repo-a")
    monkeypatch.setenv("L9_MEMORY_JSON_LOGS", "0")
    for name in (
        "L9_MEMORY_CONFIG",
        "GRAPHITI_GROUP_ID",
        "CURSOR_CONVERSATION_ID",
        "L9_SESSION_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    code = cli.main(argv)
    out = capsys.readouterr().out
    return code, json.loads(out)


def continuation_candidate(*, namespace: str = "repo-a") -> dict[str, Any]:
    capsule = {
        "schema": "cursor.continuation/v2",
        "session_id": "session-42",
        "repository_identity": "Quantum-L9/Cursor-Governance",
        "task_signature": "abc123",
        "objective": "Realign memory control plane",
        "next_action": "Wire runtime binding",
        "active_files": ["ops/memory/runtime_binding.py"],
        "blockers": [],
        "decisions": ["CLI is the hook transport"],
        "unfinished_work": ["egress scanner"],
        "repository_state_digest": HEAD_SHA,
        "producer": "Cursor-Governance",
        "producer_version": "2.0.0",
        "created_at": "2026-09-05T00:00:00+00:00",
    }
    return {
        "schema_version": "1.1.0",
        "kind": "MemoryCandidate",
        "candidate_id": "cursor-continuation:session-42:deadbeef",
        "source": {
            "repository": "Quantum-L9/Cursor-Governance",
            "sha": HEAD_SHA,
            "visibility": "namespace_local",
            "namespace": namespace,
        },
        "knowledge": {
            "primary_class": "session_continuation",
            "statement": "Realign memory control plane | next: Wire runtime binding",
            "confidence": 1.0,
            "invalidation_conditions": [
                {"condition_type": "repository_state_changed", "selector": HEAD_SHA}
            ],
            "payload_schema": "cursor.continuation/v2",
            "structured_payload": capsule,
        },
        "governance": {
            "authority_class": "advisory",
            "route": "memory",
            "promotion_decision": "promote",
            "may_override_repository_state": False,
            "may_override_canonical_authority": False,
        },
        "provenance": {"producer": "Cursor-Governance", "source_agent_id": "cursor"},
    }


# ---------------------------------------------------------------------------
# CLI close
# ---------------------------------------------------------------------------


def test_cli_close_commits_and_exits_zero(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(
        capsys,
        ["close", "--summary", "session finished", "--session-id", "s-1", "--capsule-digest", "d1"],
    )
    assert code == 0
    assert receipt["status"] == "complete"
    assert receipt["namespace"] == "repo-a"
    assert receipt["record_id"] is not None
    assert receipt["replayed"] is False
    assert receipt["graphiti_accepted"] is False


def test_cli_close_dry_run_is_not_reported_committed(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(capsys, ["close", "--summary", "dry", "--dry-run"])
    assert code == 3
    assert receipt["status"] == "partial"
    assert receipt["record_id"] is None


def test_cli_close_rejected_namespace_exits_nonzero(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # ``main`` is a forbidden namespace: resolution yields no write grant, the
    # write is rejected, and the close must not claim success.
    code, receipt = _run(capsys, ["close", "--summary", "nope", "--group-id", "main"])
    assert code == 2
    assert receipt["status"] == "failed"
    assert receipt["record_id"] is None


def test_cli_close_replay_yields_exactly_one_logical_close(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["close", "--summary", "same close", "--idempotency-key", "close:s-2"]
    first_code, first = _run(capsys, argv)
    second_code, second = _run(capsys, argv)
    assert (first_code, second_code) == (0, 0)
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["record_id"] == first["record_id"]

    # The store holds one close record, not two.
    search_code, hits = _run(capsys, ["search", "same close", "--memory-class", "meta"])
    assert search_code == 0
    assert len(hits["hits"]) == 1


def test_cli_close_without_key_creates_distinct_closes(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, first = _run(capsys, ["close", "--summary", "distinct"])
    _, second = _run(capsys, ["close", "--summary", "distinct"])
    assert first["record_id"] != second["record_id"]
    assert second["replayed"] is False


# ---------------------------------------------------------------------------
# Capability receipt
# ---------------------------------------------------------------------------


def test_cli_capabilities_names_contract_and_every_operation(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, payload = _run(capsys, ["capabilities"])
    assert code == 0
    receipt = ControlPlaneCapabilities.model_validate(payload)
    assert receipt.contract_version == CONTROL_PLANE_CONTRACT_VERSION
    assert receipt.missing_operations() == {}
    by_transport = {surface.transport: surface.operations for surface in receipt.transports}
    assert by_transport["cli"]["close"] == "close"
    assert by_transport["cli"]["resolve"] == "resolve"
    assert by_transport["mcp"]["close"] == "memory.close"
    assert "session_continuation" in receipt.generated_data_classes
    assert "namespace_local" in receipt.candidate_visibilities
    assert receipt.exit_codes["committed"] == 0
    assert receipt.exit_codes["dry_run_not_committed"] == 3


#: The capability receipt fields a pre-M-0 (3.0.x) client binds with
#: ``extra="forbid"``. A field added here breaks every pinned client at
#: ``connect()``, so none ships before M-0 itself is released (D22).
_PRE_M0_CAPABILITY_FIELDS = frozenset(
    {
        "package",
        "package_version",
        "schema_version",
        "contract_version",
        "mcp_protocol_version",
        "http_mcp_protocol_versions",
        "remote_mcp_contract_version",
        "lifecycle_operations",
        "transports",
        "exit_codes",
        "generated_data_classes",
        "candidate_visibilities",
    }
)
_PRE_M0_TRANSPORT_FIELDS = frozenset({"transport", "operations"})


def _pre_m0_capabilities_model() -> type[Any]:
    """The strict main-branch receipt model, as a 3.0.x client validates it."""

    from pydantic import ConfigDict, create_model

    strict = ConfigDict(extra="forbid")
    transport = create_model(
        "PreM0TransportSurface",
        __config__=strict,
        **{name: (Any, ...) for name in _PRE_M0_TRANSPORT_FIELDS},
    )
    fields: dict[str, Any] = {name: (Any, ...) for name in _PRE_M0_CAPABILITY_FIELDS}
    fields["transports"] = (list[transport], ...)  # type: ignore[valid-type]
    return create_model("PreM0ControlPlaneCapabilities", __config__=strict, **fields)


#: Capability fields added after M-0 (3.1.0). Pre-M-0 clients refuse them.
_POST_M0_CAPABILITY_FIELDS = frozenset({"search_selector_canonicalization"})


def test_pre_m0_clients_are_unsupported_against_3_2_0_capability_receipts(
    cli_env: Path, capsys: pytest.CaptureFixture[str], memory_service, principal
) -> None:
    """D31: pre-M-0 (3.0.x) clients are unsupported against a >=3.2.0 server.

    Supersedes the #208 guard that kept the receipt to the pre-M-0 field set
    (auditor F1 on #208): 3.2.0 adds ``search_selector_canonicalization``
    (D22). A pre-M-0 client validates the receipt with ``extra="forbid"`` and
    refuses exactly that field; nothing it knows was removed or changed. The
    C1 deploy precondition (RUNBOOK) is that every consumer pins >=3.1.0, whose
    M-0 parsing drops the field (tests/unit/test_remote_client.py).
    """

    from pydantic import ValidationError

    model = _pre_m0_capabilities_model()
    code, cli_payload = _run(capsys, ["capabilities"])
    assert code == 0
    mcp_payload = (
        MCPToolApplication(memory_service)
        .call(principal, "memory.capabilities", {})
        .model_dump(mode="json")
    )
    for payload in (cli_payload, mcp_payload):
        # Every pre-M-0 field is still there; only the post-M-0 field is added.
        assert set(payload) == _PRE_M0_CAPABILITY_FIELDS | _POST_M0_CAPABILITY_FIELDS
        with pytest.raises(ValidationError) as refused:
            model.model_validate(payload)
        assert {
            error["loc"][0]
            for error in refused.value.errors()
            if error["type"] == "extra_forbidden"
        } == set(_POST_M0_CAPABILITY_FIELDS)
        assert all(error["type"] == "extra_forbidden" for error in refused.value.errors())
        # Without the post-M-0 field, the pre-M-0 shape still validates.
        model.model_validate(
            {key: value for key, value in payload.items() if key not in _POST_M0_CAPABILITY_FIELDS}
        )
    assert set(ControlPlaneCapabilities.model_fields) == (
        _PRE_M0_CAPABILITY_FIELDS | _POST_M0_CAPABILITY_FIELDS
    )


def test_search_canonicalization_is_already_on_the_pre_m0_search_receipt(
    memory_service, principal
) -> None:
    """The client's canonicalization check reads only what a 3.1.0 server sends."""

    from l9_graphite_memory.contracts import SEARCH_SELECTOR_CANONICALIZATION_V1, SearchReceipt

    receipt = MCPToolApplication(memory_service).call(
        principal, "memory.search", {"query": "x", "namespaces": ["repo-a"]}
    )
    assert isinstance(receipt, SearchReceipt)
    # A search using only the 3.1.0 selectors is answered under v1 (D27).
    assert receipt.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1


def test_the_remote_client_sends_only_advertised_arguments() -> None:
    """The server now refuses undeclared arguments, so the client must never send one."""

    from uuid import UUID

    from l9_graphite_memory.contracts import HydrationRequest
    from l9_graphite_memory.mcp_tools import _TOOL_INPUT_PROPERTIES
    from l9_graphite_memory.remote_client import AgentCredentials, RemoteMemoryClient

    sent: list[tuple[str, dict[str, Any]]] = []

    class _Recorder(RemoteMemoryClient):
        def connect(self) -> Any:
            return None

        def _tool_payload(self, tool_name: str, arguments: dict[str, Any]) -> Any:
            sent.append((tool_name, arguments))
            raise _Stop

    class _Stop(Exception):
        pass

    credentials = AgentCredentials(
        agent_assertion=f"cursor.{2_000_000_000}.{'ab' * 16}.{'cd' * 32}",
        identity_assertion={"assertion_digest": "sha256:" + "e" * 64},
        identity_assertion_hmac="f" * 64,
    )
    client = _Recorder("https://memory.example", credentials)
    calls = [
        lambda: client.health(),
        lambda: client.search(MemorySearchRequest(query="q", namespaces=("repo-a",), tags=("t",))),
        lambda: client.hydrate(HydrationRequest(task="t", namespaces=("repo-a",))),
        lambda: client.get(UUID(int=1)),
        lambda: client.conflicts("repo-a"),
        lambda: client.phase_lock(
            PhaseLockRequest(namespace="repo-a", task_signature="signature-1")
        ),
        lambda: client.verify_phase_lock("repo-a", "signature-1"),
        lambda: client.close(CloseRequest(namespace="repo-a", summary="s")),
        lambda: client.ingest_governed_candidate({"candidate_id": "x"}),
    ]
    for call in calls:
        with pytest.raises(_Stop):
            call()
    assert len(sent) == len(calls)
    for tool_name, arguments in sent:
        undeclared = set(arguments) - _TOOL_INPUT_PROPERTIES[tool_name]
        assert not undeclared, (tool_name, sorted(undeclared))


def test_capabilities_receipt_cannot_claim_absent_surfaces() -> None:
    from l9_graphite_memory.contracts import build_capabilities

    receipt = build_capabilities(cli_commands=["health"], mcp_tools=["memory.health"])
    missing = receipt.missing_operations()
    assert "close" in missing["cli"]
    assert "close" in missing["mcp"]


def test_health_report_carries_contract_version(memory_service) -> None:
    assert memory_service.health().contract_version == CONTROL_PLANE_CONTRACT_VERSION


# ---------------------------------------------------------------------------
# MCP parity
# ---------------------------------------------------------------------------


def test_mcp_exposes_capabilities_and_idempotent_close(memory_service, principal) -> None:
    names = {item["name"] for item in tool_definitions()}
    assert "memory.capabilities" in names
    app = MCPToolApplication(memory_service)
    capabilities = app.call(principal, "memory.capabilities", {})
    assert capabilities.contract_version == CONTROL_PLANE_CONTRACT_VERSION
    assert capabilities.missing_operations() == {}

    args = {
        "namespace": "repo-a",
        "repository": "Quantum-L9/l9-graphiti-memory",
        "summary": "mcp close",
        "idempotency_key": "close:mcp-1",
    }
    first = app.call(principal, "memory.close", args)
    second = app.call(principal, "memory.close", args)
    assert first.status is OperationStatus.COMPLETE and first.replayed is False
    assert second.status is OperationStatus.COMPLETE and second.replayed is True
    assert second.record_id == first.record_id


def test_every_lifecycle_operation_has_a_cli_command_and_mcp_tool() -> None:
    from l9_graphite_memory.contracts import CLI_OPERATION_COMMANDS, MCP_OPERATION_TOOLS

    commands = set(cli.cli_command_names())
    tools = {item["name"] for item in tool_definitions()}
    for operation in LIFECYCLE_OPERATIONS:
        assert CLI_OPERATION_COMMANDS[operation] in commands, operation
        assert MCP_OPERATION_TOOLS[operation] in tools, operation


# ---------------------------------------------------------------------------
# SDK parity
# ---------------------------------------------------------------------------


def test_sdk_exposes_close_conflicts_verify_and_health(memory_service, principal) -> None:
    sdk = MemorySDK(memory_service, principal)
    assert sdk.health().status is OperationStatus.COMPLETE
    assert sdk.conflicts("repo-a").has_conflicts is False
    lock = sdk.phase_lock(PhaseLockRequest(namespace="repo-a", task_signature="sdk-parity-lock"))
    assert lock.granted is True
    assert sdk.verify_phase_lock("repo-a", "sdk-parity-lock").valid is True
    close = sdk.close(CloseRequest(namespace="repo-a", summary="sdk close"))
    assert close.status is OperationStatus.COMPLETE
    result = sdk.ingest_governed_candidate(continuation_candidate())
    assert result.status is MemoryCandidateIngestionStatus.ADMITTED


# ---------------------------------------------------------------------------
# Continuation candidate contract
# ---------------------------------------------------------------------------


def test_continuation_candidate_round_trips_losslessly(memory_service, principal) -> None:
    payload = continuation_candidate()
    result = GeneratedDataService(memory_service).ingest_governed_candidate(principal, payload)
    assert result.status is MemoryCandidateIngestionStatus.ADMITTED
    assert result.namespace == "repo-a"
    record = memory_service.get(principal, result.record_id)
    assert record is not None
    assert record.metadata["payload_schema"] == "cursor.continuation/v2"
    assert record.metadata["structured_payload"] == payload["knowledge"]["structured_payload"]
    assert record.metadata["producer"] == "Cursor-Governance"
    assert "session_continuation" in record.tags

    # The capsule is retrievable through the same canonical search hydration uses.
    receipt = memory_service.search(
        principal, MemorySearchRequest(query="Realign memory control plane", namespaces=("repo-a",))
    )
    assert any(hit.record.record_id == result.record_id for hit in receipt.hits)


def test_continuation_candidate_replay_is_duplicate_not_second_record(
    memory_service, principal
) -> None:
    service = GeneratedDataService(memory_service)
    first = service.ingest_governed_candidate(principal, continuation_candidate())
    second = service.ingest_governed_candidate(principal, continuation_candidate())
    assert second.status is MemoryCandidateIngestionStatus.DUPLICATE
    assert second.record_id == first.record_id


def test_namespace_local_is_a_request_not_a_grant(memory_service, principal) -> None:
    result = GeneratedDataService(memory_service).ingest_governed_candidate(
        principal, continuation_candidate(namespace="repo-b")
    )
    assert result.status is MemoryCandidateIngestionStatus.REJECTED
    assert result.record_id is None


def test_structured_payload_requires_its_schema() -> None:
    payload = continuation_candidate()
    del payload["knowledge"]["payload_schema"]
    with pytest.raises(ValidationError, match="payload_schema"):
        GovernedMemoryCandidate.model_validate(payload)


def test_namespace_local_requires_namespace() -> None:
    payload = continuation_candidate()
    del payload["source"]["namespace"]
    with pytest.raises(ValueError, match="namespace"):
        GovernedMemoryCandidate.model_validate(payload).namespace()


# ---------------------------------------------------------------------------
# Continuation refinement supersedes the prior record (audit P1-03)
# ---------------------------------------------------------------------------


def _maintainer(principal):
    """The caller with MAINTAIN on its namespace: superseding retires records (ADR-007)."""

    return principal.model_copy(update={"maintain_namespaces": ("repo-a",)})


def _refined_candidate(prior_record_id: str) -> dict[str, Any]:
    refined = continuation_candidate()
    refined["candidate_id"] = "cursor-continuation:session-42:refined01"
    refined["knowledge"]["statement"] = (
        "Realign memory control plane | next: Wire runtime binding, then prove it"
    )
    refined["knowledge"]["structured_payload"]["next_action"] = (
        "Wire runtime binding, then prove it"
    )
    refined["supersedes"] = [prior_record_id]
    return refined


def test_refined_continuation_supersedes_the_prior_record(memory_service, principal) -> None:
    """Phase A then Phase B leaves exactly one ACTIVE continuation."""

    service = GeneratedDataService(memory_service)
    first = service.ingest_governed_candidate(principal, continuation_candidate())
    assert first.status is MemoryCandidateIngestionStatus.ADMITTED
    second = service.ingest_governed_candidate(
        _maintainer(principal), _refined_candidate(str(first.record_id))
    )
    assert second.status is MemoryCandidateIngestionStatus.ADMITTED
    assert second.record_id != first.record_id
    assert second.superseded_record_ids == [first.record_id]

    prior = memory_service.get(principal, first.record_id)
    refined = memory_service.get(principal, second.record_id)
    assert prior is not None and prior.state is MemoryState.SUPERSEDED
    assert refined is not None and refined.state is MemoryState.ACTIVE

    # The tag-selected retrieval hydration uses sees the refinement only.
    receipt = memory_service.search(
        principal,
        MemorySearchRequest(
            query="Realign memory control plane",
            namespaces=("repo-a",),
            tags=("session_continuation",),
        ),
    )
    visible = {hit.record.record_id for hit in receipt.hits}
    assert second.record_id in visible
    assert first.record_id not in visible


def test_refused_supersession_rejects_the_refinement_and_keeps_the_prior_active(
    memory_service, principal
) -> None:
    """A refinement naming a target memory cannot supersede changes nothing."""

    service = GeneratedDataService(memory_service)
    first = service.ingest_governed_candidate(principal, continuation_candidate())
    refused = service.ingest_governed_candidate(
        _maintainer(principal), _refined_candidate(str(uuid4()))
    )
    assert refused.status is MemoryCandidateIngestionStatus.REJECTED
    assert refused.record_id is None and refused.storage_committed is False
    assert refused.reason and refused.reason.startswith("supersession refused")
    prior = memory_service.get(principal, first.record_id)
    assert prior is not None and prior.state is MemoryState.ACTIVE


def test_cli_ingest_governed_candidate_carries_supersedes(cli_env, capsys) -> None:
    first_path = cli_env / "first.json"
    first_path.write_text(json.dumps(continuation_candidate()), encoding="utf-8")
    code, first = _run(capsys, ["ingest-governed-candidate", "--file", str(first_path)])
    assert code == 0 and first["status"] == "admitted"
    refined_path = cli_env / "refined.json"
    refined_path.write_text(json.dumps(_refined_candidate(first["record_id"])), encoding="utf-8")
    code, refined = _run(capsys, ["ingest-governed-candidate", "--file", str(refined_path)])
    assert code == 0 and refined["status"] == "admitted"
    assert refined["superseded_record_ids"] == [first["record_id"]]
    code, got = _run(capsys, ["get", first["record_id"], "--group-id", "repo-a"])
    assert code == 0 and got["state"] == "superseded"


# ---------------------------------------------------------------------------
# Close replay forensics (audit P2-01)
# ---------------------------------------------------------------------------


def test_close_replay_reports_whether_the_payload_matched(memory_service, principal) -> None:
    request = CloseRequest(namespace="repo-a", summary="session s close A", idempotency_key="k-a")
    first = memory_service.close(principal, request)
    assert first.status is OperationStatus.COMPLETE and first.replayed is False
    assert first.replay_payload_matched is None and first.warnings == ()

    same = memory_service.close(principal, request)
    assert same.replayed is True and same.record_id == first.record_id
    assert same.replay_payload_matched is True
    assert same.stored_digest == same.replay_digest
    assert same.warnings == ()

    drifted = memory_service.close(
        principal,
        CloseRequest(
            namespace="repo-a",
            summary="session s close_retry: retry of interrupted close",
            idempotency_key="k-a",
        ),
    )
    assert drifted.status is OperationStatus.COMPLETE and drifted.replayed is True
    assert drifted.record_id == first.record_id, "the first close stays authoritative"
    assert drifted.replay_payload_matched is False
    assert drifted.stored_digest != drifted.replay_digest
    assert any("replay payload differs" in warning for warning in drifted.warnings)


# ---------------------------------------------------------------------------
# M-G hydrate extension parity
# ---------------------------------------------------------------------------


def test_m_g_hydrate_options_are_on_every_surface(memory_service, principal) -> None:
    """``sections`` and ``deadline_ms`` reach the service the same way over MCP
    and the CLI parser, and the MCP result carries the M-G response fields."""

    from l9_graphite_memory.cli import build_parser
    from l9_graphite_memory.contracts import MemoryClass, MemoryWriteRequest, Provenance

    hydrate_schema = next(
        item["inputSchema"] for item in tool_definitions() if item["name"] == "memory.hydrate"
    )
    assert {"sections", "deadline_ms"} <= set(hydrate_schema["properties"])

    args = build_parser().parse_args(
        [
            "hydrate",
            "task",
            "--section",
            "decision",
            "--section",
            "constraint",
            "--deadline-ms",
            "250",
        ]
    )
    assert args.section == [MemoryClass.DECISION, MemoryClass.CONSTRAINT]
    assert args.deadline_ms == 250

    memory_service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            content="parity decision",
            memory_class=MemoryClass.DECISION,
            provenance=Provenance(source="parity", source_agent_id="agent-p"),
        ),
    )
    app = MCPToolApplication(memory_service)
    result = app.call(
        principal,
        "memory.hydrate",
        {
            "task": "parity",
            "namespaces": ["repo-a"],
            "sections": ["decision", "constraint"],
            "deadline_ms": 60_000,
        },
    )
    assert result.status is OperationStatus.COMPLETE
    assert result.deadline_ms == 60_000
    by_class = {section.memory_class: section for section in result.sections}
    assert set(by_class) == {MemoryClass.DECISION, MemoryClass.CONSTRAINT}
    assert by_class[MemoryClass.DECISION].attributions[0].author == "agent-p"


def test_cli_hydrate_exit_code_names_a_deferred_result() -> None:
    from uuid import uuid4

    from l9_graphite_memory.contracts import HydrationResult

    def result(status: OperationStatus) -> HydrationResult:
        return HydrationResult(
            status=status,
            task="t",
            token_budget=128,
            tokens_used=0,
            search_receipt_id=uuid4(),
            result_digest="sha256:" + "0" * 64,
        )

    assert cli._hydrate_exit_code(result(OperationStatus.COMPLETE)) == 0
    assert cli._hydrate_exit_code(result(OperationStatus.PARTIAL)) == 0
    assert cli._hydrate_exit_code(result(OperationStatus.FAILED)) == 1
    assert cli._hydrate_exit_code(result(OperationStatus.DEFERRED)) == 2
