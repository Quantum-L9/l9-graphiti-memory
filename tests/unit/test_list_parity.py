"""``memory.list`` parity across the service, MCP, the CLI and the remote client (M-C2).

``list`` is a read operation registered for both transports but deliberately
not a lifecycle operation, so a newer client never refuses an older server
(spec section 4, the ``resolve`` precedent). Hook principals do not get it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import cli
from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    CLI_OPERATION_COMMANDS,
    LIFECYCLE_OPERATIONS,
    MCP_OPERATION_TOOLS,
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
    build_capabilities,
)
from l9_graphite_memory.contracts.listing import (
    LIST_CANONICALIZATION,
    InvalidListCursor,
    MemoryListReceipt,
    MemoryListRequest,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.mcp_tools import (
    _TOOL_INPUT_PROPERTIES,
    MCPToolApplication,
    UnknownToolArgumentsError,
    canonical_tool_names,
    tool_definitions_for,
)
from l9_graphite_memory.remote_client import (
    REMOTE_OPERATION_TOOLS,
    REMOTE_OPTIONAL_OPERATION_TOOLS,
    RemoteFailureKind,
    RemoteMemoryError,
)
from l9_graphite_memory.services import MemoryService
from tests.unit.test_hook_principal import CLIENT_ID as HOOK_CLIENT_ID
from tests.unit.test_hook_principal import NAMESPACE as HOOK_NAMESPACE
from tests.unit.test_hook_principal import _registry
from tests.unit.test_remote_client import (
    ScriptedClient,
    _capabilities,
    initialize,
    result,
)

PRINCIPAL = MemoryPrincipal(
    principal_id="lister",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
)


def _service_with(count: int) -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    for index in range(count):
        service.write(
            PRINCIPAL,
            MemoryWriteRequest(
                namespace="repo-a",
                memory_class=MemoryClass.SEMANTIC,
                content=f"record {index}",
                provenance=Provenance(source="test"),
                evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
                tags=("even",) if index % 2 == 0 else (),
            ),
        )
    return service


# -- registration ----------------------------------------------------------


def test_list_is_registered_for_both_transports_but_is_not_a_lifecycle_operation() -> None:
    assert CLI_OPERATION_COMMANDS["list"] == "list"
    assert MCP_OPERATION_TOOLS["list"] == "memory.list"
    assert "list" not in LIFECYCLE_OPERATIONS
    # A newer client binds an older server on the lifecycle set only.
    assert "list" not in REMOTE_OPERATION_TOOLS
    assert REMOTE_OPTIONAL_OPERATION_TOOLS == {
        "list": "memory.list",
        "export": "memory.export",
    }
    receipt = build_capabilities(
        cli_commands=cli.cli_command_names(), mcp_tools=canonical_tool_names()
    )
    by_transport = {surface.transport: surface.operations for surface in receipt.transports}
    assert by_transport["cli"]["list"] == "list"
    assert by_transport["mcp"]["list"] == "memory.list"
    assert receipt.missing_operations() == {}


def test_a_hook_principal_is_not_offered_or_allowed_list() -> None:
    hook = _registry().principal_for(HOOK_CLIENT_ID)
    assert "memory.list" not in {item["name"] for item in tool_definitions_for(hook)}
    service = _service_with(1)
    with pytest.raises(AuthorizationError, match="not bound to call"):
        MCPToolApplication(service).call(hook, "memory.list", {"namespaces": [HOOK_NAMESPACE]})


# -- service, MCP and CLI agree ------------------------------------------


def _walk_mcp(tools: MCPToolApplication, **arguments: Any) -> list[str]:
    ids: list[str] = []
    cursor: str | None = None
    while True:
        call = {"namespaces": ["repo-a"], "limit": 2, **arguments}
        if cursor is not None:
            call["cursor"] = cursor
        receipt = tools.call(PRINCIPAL, "memory.list", call)
        assert isinstance(receipt, MemoryListReceipt)
        ids.extend(str(record.record_id) for record in receipt.records)
        if receipt.next_cursor is None:
            return ids
        cursor = receipt.next_cursor


def test_mcp_pages_equal_the_service_listing() -> None:
    service = _service_with(5)
    expected = [
        str(record.record_id)
        for record in service.list_page(
            PRINCIPAL, MemoryListRequest(namespaces=("repo-a",), limit=50)
        ).records
    ]
    assert len(expected) == 5
    assert _walk_mcp(MCPToolApplication(service)) == expected
    assert _walk_mcp(MCPToolApplication(service), tags=["even"]) == expected[0::2]


def test_mcp_refuses_an_unknown_list_argument_and_a_foreign_cursor() -> None:
    tools = MCPToolApplication(_service_with(3))
    with pytest.raises(UnknownToolArgumentsError):
        tools.call(PRINCIPAL, "memory.list", {"namespaces": ["repo-a"], "query": "x"})
    first = tools.call(PRINCIPAL, "memory.list", {"namespaces": ["repo-a"], "limit": 1})
    with pytest.raises(InvalidListCursor):
        tools.call(
            PRINCIPAL,
            "memory.list",
            {"namespaces": ["repo-a"], "tags": ["even"], "cursor": first.next_cursor},
        )


@pytest.fixture
def cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_NAMESPACE", "repo-a")
    monkeypatch.setenv("L9_MEMORY_JSON_LOGS", "0")
    for name in ("L9_MEMORY_CONFIG", "GRAPHITI_GROUP_ID", "CURSOR_CONVERSATION_ID"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def _cli(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    code = cli.main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_the_cli_walks_the_same_pages(cli_env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    written = []
    for index in range(3):
        code, receipt = _cli(
            capsys, ["write", f"cli record {index}", "--kind", "semantic", "--tag", "t"]
        )
        assert code == 0, receipt
        written.append(receipt["record_id"])
    listed: list[str] = []
    cursor: list[str] = []
    while True:
        code, page = _cli(capsys, ["list", "--limit", "2", "--tag", "t", *cursor])
        assert code == 0, page
        assert page["list_canonicalization"] == LIST_CANONICALIZATION
        listed.extend(record["record_id"] for record in page["records"])
        if page["next_cursor"] is None:
            break
        cursor = ["--cursor", page["next_cursor"]]
    assert listed == written


# -- remote client ---------------------------------------------------------


def _list_answer(**overrides: Any) -> Any:
    receipt = MemoryListReceipt(namespaces_authorized=("repo-a",), states=(), limit=2).model_dump(
        mode="json"
    )
    receipt.update(overrides)
    return result(receipt)


def _client_for(capabilities: dict[str, Any], *answers: Any) -> ScriptedClient:
    return ScriptedClient(iter([initialize(), 202, result(capabilities), *answers]))


def test_the_remote_client_lists_through_an_advertising_server() -> None:
    client = _client_for(_capabilities(), _list_answer(next_cursor="abc"))
    receipt = client.list_page(
        MemoryListRequest(namespaces=("repo-a",), limit=2, author="agent-x", tags=("t",))
    )
    assert receipt.next_cursor == "abc"
    sent = client.sent[-1]["params"]
    assert sent["name"] == "memory.list"
    assert set(sent["arguments"]) <= _TOOL_INPUT_PROPERTIES["memory.list"]
    assert sent["arguments"]["author"] == "agent-x"


def test_an_older_server_without_list_is_refused_locally() -> None:
    capabilities = _capabilities()
    for surface in capabilities["transports"]:
        surface["operations"].pop("list", None)
    client = _client_for(capabilities)
    client.connect()  # an older server still binds
    sent_before = len(client.sent)
    with pytest.raises(RemoteMemoryError) as caught:
        client.list_page(MemoryListRequest(namespaces=("repo-a",)))
    assert caught.value.kind is RemoteFailureKind.UNSUPPORTED_REMOTELY
    assert len(client.sent) == sent_before


def test_a_list_under_another_canonicalization_is_refused() -> None:
    client = _client_for(_capabilities(), _list_answer(list_canonicalization="memory.list/v0"))
    with pytest.raises(RemoteMemoryError) as caught:
        client.list_page(MemoryListRequest(namespaces=("repo-a",)))
    assert caught.value.kind is RemoteFailureKind.CONTRACT_MISMATCH


#: The operations a 3.1.0 RemoteMemoryClient binds in ``connect()``: the
#: ADR-082 lifecycle set plus the two agent write doors, frozen as released.
_CLIENT_3_1_0_BINDING = {
    "health": "memory.health",
    "capabilities": "memory.capabilities",
    "hydrate": "memory.hydrate",
    "search": "memory.search",
    "get": "memory.get",
    "ingest": "memory.ingest",
    "ingest_governed_candidate": "memory.ingest_governed_candidate",
    "close": "memory.close",
    "conflicts": "memory.conflicts",
    "phase_lock": "memory.phase_lock",
    "verify_phase_lock": "memory.verify_phase_lock",
    "write_agent": "memory.write_agent",
    "write_governed": "memory.write_governed",
}


def test_a_pinned_3_1_0_client_still_connects_to_a_server_offering_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D22/D27: adding ``list`` changes no binding a 3.1.0 client makes."""

    from l9_graphite_memory import remote_client

    assert dict(REMOTE_OPERATION_TOOLS) == _CLIENT_3_1_0_BINDING
    monkeypatch.setattr(remote_client, "REMOTE_OPERATION_TOOLS", dict(_CLIENT_3_1_0_BINDING))
    capabilities = _capabilities()
    mcp = next(t for t in capabilities["transports"] if t["transport"] == "mcp")
    assert mcp["operations"]["list"] == "memory.list"  # the server offers it
    bound = _client_for(capabilities).connect()
    assert bound.contract_version == capabilities["contract_version"]
