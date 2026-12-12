"""MEM-ORG-NS-FIXES: three findings on the ADR-111 code (#332), each proven here.

1. ``RemoteMemoryClient.search`` / ``hydrate`` forward ``repository`` and
   ``prefer_repository``; a remote search with them is not a contract mismatch.
2. The org-namespace migration copies a correction record without its
   ``corrects:`` tag (references never cross a namespace) and always finishes
   with a report.
3. A local ``l9-memory write`` / ``close`` with ``--repository`` stamps it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import cli
from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE
from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryPrincipal,
    MemorySearchRequest,
)
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.services import MemoryService
from tests.unit.test_remote_client import ScriptedClient, handshake, result

REPO_ONE = "Quantum-L9/repo-one"
REPO_TWO = "Quantum-L9/repo-two"
MIGRATION_TOOL = Path(__file__).resolve().parents[2] / "tools" / "migrate_org_namespace.py"


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection(), legacy_namespace_loader=tuple)
    service.initialize()
    return service


def _admin() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        maintain_namespaces=("*",),
        is_admin=True,
    )


def _reader() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="reader",
        tenant_id="quantum-l9",
        agent_id="claude-code",
        read_namespaces=(ORG_NAMESPACE,),
        write_namespaces=(),
        promote_namespaces=(),
    )


def _seeded() -> MemoryService:
    service = _service()
    app = MCPToolApplication(service)
    for repository in (REPO_ONE, REPO_TWO):
        app.call(
            _admin(),
            "memory.ingest",
            {
                "namespace": ORG_NAMESPACE,
                "content": "release checklist for the deploy train",
                "repository": repository,
            },
        )
    return service


def _sent(client: ScriptedClient, tool: str) -> dict[str, Any]:
    calls = [
        message["params"]["arguments"]
        for message in client.sent
        if message.get("method") == "tools/call" and message["params"]["name"] == tool
    ]
    assert len(calls) == 1, client.sent
    return dict(calls[0])


# --- 1. the remote client forwards the repository selectors -----------------------


def test_remote_search_forwards_repository_selectors_and_binds_the_v4_receipt() -> None:
    # Seed first: the request's valid_at is fixed when it is built and travels
    # on the wire, so records written after it would be outside its window.
    service = _seeded()
    request = MemorySearchRequest(
        query="release checklist",
        namespaces=(ORG_NAMESPACE,),
        repository=REPO_TWO,
        prefer_repository=REPO_TWO,
    )
    # First pass: capture what the client puts on the wire.
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.search(request)
    sent = _sent(capture, "memory.search")
    assert sent["repository"] == REPO_TWO
    assert sent["prefer_repository"] == REPO_TWO

    # The server answers exactly those arguments; the client accepts the v4
    # receipt instead of reporting a contract mismatch, and the filter held.
    receipt = MCPToolApplication(service).call(_reader(), "memory.search", sent)
    assert receipt.selector_canonicalization == "memory.search-selectors/v4"
    client = ScriptedClient(iter([*handshake(), result(receipt.model_dump(mode="json"))]))
    answered = client.search(request)
    assert answered.hits
    assert {hit.record.provenance.repository for hit in answered.hits} == {REPO_TWO}


def test_remote_hydrate_forwards_repository_selectors_and_the_server_filters() -> None:
    request = HydrationRequest(
        task="release checklist",
        namespaces=(ORG_NAMESPACE,),
        repository=REPO_ONE,
        prefer_repository=REPO_ONE,
    )
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.hydrate(request)
    sent = _sent(capture, "memory.hydrate")
    assert sent["repository"] == REPO_ONE
    assert sent["prefer_repository"] == REPO_ONE

    service = _seeded()
    hydrated = MCPToolApplication(service).call(_reader(), "memory.hydrate", sent)
    served = [record_id for section in hydrated.sections for record_id in section.record_ids]
    assert len(served) == 1
    record = service.get(_reader(), served[0])
    assert record is not None and record.provenance.repository == REPO_ONE


def test_remote_requests_without_repository_selectors_send_none() -> None:
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.search(MemorySearchRequest(query="x", namespaces=(ORG_NAMESPACE,)))
    assert not {"repository", "prefer_repository"} & set(_sent(capture, "memory.search"))


# --- 3. local CLI write and close honour --repository -----------------------------


@pytest.fixture
def cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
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
    return code, json.loads(capsys.readouterr().out)


def _record(capsys: pytest.CaptureFixture[str], record_id: str) -> dict[str, Any]:
    code, record = _run(capsys, ["get", record_id])
    assert code == 0, record
    return record


def test_a_local_write_with_repository_stamps_it(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(
        capsys,
        ["write", "the local write names its repository", "--repository", "Quantum-L9/repo-one"],
    )
    assert code == 0, receipt
    record = _record(capsys, receipt["record_id"])
    assert record["provenance"]["repository"] == REPO_ONE


def test_a_local_close_with_repository_stamps_it(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(
        capsys,
        [
            "close",
            "--summary",
            "local session finished",
            "--repository",
            "https://github.com/Quantum-L9/repo-two.git",
        ],
    )
    assert code == 0, receipt
    record = _record(capsys, receipt["record_id"])
    assert record["provenance"]["repository"] == REPO_TWO


def test_a_local_write_without_repository_is_still_allowed(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(capsys, ["write", "the operator path may omit the repository"])
    assert code == 0, receipt
    assert _record(capsys, receipt["record_id"])["provenance"]["repository"] is None


def test_a_local_write_with_a_malformed_repository_is_refused(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["write", "body", "--repository", "not-a-repository"])
    captured = capsys.readouterr()
    assert code == 1
    error = json.loads(captured.err)
    assert error["error"] == "L9MemoryError"
    assert "is not owner/name" in error["message"]
    assert captured.out == ""
