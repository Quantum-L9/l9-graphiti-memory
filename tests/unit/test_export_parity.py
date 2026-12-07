# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_export_parity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""M-F doors: the CLI with operator credentials and the OAuth MCP tool.

Both converge on ``MemoryService.export_bundle``; the CLI writes the sealed
JSON to a file (or stdout), the MCP door answers the tool call with the same
bundle model. The bundle must verify on both paths.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory import cli
from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.export_bundle import ExportBundle, verify_export_bundle
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.services import MemoryService

PRINCIPAL = MemoryPrincipal(
    principal_id="exporter",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
)


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.SEMANTIC,
            content="exported fact",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    return service


def test_mcp_export_tool_returns_a_verifiable_bundle() -> None:
    app = MCPToolApplication(_service())
    bundle = app.call(PRINCIPAL, "memory.export", {"namespaces": ["repo-a"]})
    assert isinstance(bundle, ExportBundle)
    assert bundle.record_count == 1
    assert verify_export_bundle(bundle)


def test_mcp_export_tool_refuses_an_ungranted_namespace() -> None:
    from l9_graphite_memory.errors import AuthorizationError

    app = MCPToolApplication(_service())
    with pytest.raises(AuthorizationError):
        app.call(PRINCIPAL, "memory.export", {"namespaces": ["repo-b"]})


@pytest.fixture
def sqlite_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in ("L9_MEMORY_CONFIG", "L9_MEMORY_POSTGRES_DSN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("L9_MEMORY_STORE_BACKEND", "sqlite")
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_DATABASE_PATH", str(tmp_path / "data" / "memory.sqlite3"))
    monkeypatch.setenv("L9_MEMORY_PROJECTION_BACKEND", "none")
    monkeypatch.setenv("L9_MEMORY_LOCAL_PRINCIPAL_ID", "operator")
    monkeypatch.setenv("L9_MEMORY_LOCAL_TENANT_ID", "l9")
    monkeypatch.setenv("L9_MEMORY_LOCAL_READ_NAMESPACES", "repo-a")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_cli_export_writes_a_sealed_bundle(sqlite_env: Path) -> None:
    output = sqlite_env / "bundle.json"
    code = cli.main(["export", "--namespace", "repo-a", "--output", str(output)])
    assert code == 0
    payload: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
    bundle = ExportBundle.model_validate(payload)
    assert bundle.record_count == 0  # empty store: a valid, sealed empty selection
    assert verify_export_bundle(bundle)
