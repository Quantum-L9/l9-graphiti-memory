# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l2_x_distill_ingest_root.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""Layer 2 lane X, S-01 / D4: memory.distill reads only its ingest root."""

from __future__ import annotations

from pathlib import Path

import pytest

from l9_graphite_memory.config import MemorySettings, load_settings
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.services import MemoryService

# OAuth is absent: an OAuth grant is never an admin grant, so it never reaches
# the handler (MCPToolApplication.call refuses it first).
REMOTE_AUTH_METHODS = ("bearer", "http-agent-assertion", "http-auth-disabled")


def _admin(auth_method: str = "local") -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="admin",
        tenant_id="tenant-a",
        read_namespaces=("*",),
        write_namespaces=("*",),
        promote_namespaces=("*",),
        is_admin=True,
        auth_method=auth_method,
    )


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "ingest"
    root.mkdir()
    (root / "inside.md").write_text("Workers require receipts.", encoding="utf-8")
    outside = tmp_path / "secret.md"
    outside.write_text("Server secrets live here.", encoding="utf-8")
    return root, outside


def _distill(app: MCPToolApplication, principal: MemoryPrincipal, path: Path | str):
    return app.call(principal, "memory.distill", {"path": str(path), "namespace": "repo-a"})


def test_l2_s01_path_inside_root_is_distilled(
    sqlite_service: MemoryService, layout: tuple[Path, Path]
) -> None:
    root, _ = layout
    app = MCPToolApplication(sqlite_service, distill_ingest_root=root)
    for principal in (_admin(), _admin("bearer")):
        receipt = _distill(app, principal, root / "inside.md")
        assert receipt.candidate_count == 1
    relative = _distill(app, _admin("bearer"), "inside.md")
    assert relative.source_id == str((root / "inside.md").resolve())


def test_l2_s01_path_outside_root_is_refused(
    sqlite_service: MemoryService, layout: tuple[Path, Path]
) -> None:
    root, outside = layout
    app = MCPToolApplication(sqlite_service, distill_ingest_root=root)
    for path in (outside, root / ".." / outside.name, "../secret.md"):
        with pytest.raises(AuthorizationError, match="path outside ingest root"):
            _distill(app, _admin(), path)
    assert sqlite_service.store.list_records("tenant-a", "repo-a") == []


def test_l2_s01_symlink_escaping_root_is_refused(
    sqlite_service: MemoryService, layout: tuple[Path, Path]
) -> None:
    root, outside = layout
    link = root / "link.md"
    link.symlink_to(outside)
    (root / "dir").symlink_to(outside.parent, target_is_directory=True)
    app = MCPToolApplication(sqlite_service, distill_ingest_root=root)
    for path in (link, root / "dir" / outside.name):
        with pytest.raises(AuthorizationError, match="path outside ingest root"):
            _distill(app, _admin("bearer"), path)
    assert sqlite_service.store.list_records("tenant-a", "repo-a") == []


@pytest.mark.parametrize("auth_method", REMOTE_AUTH_METHODS)
def test_l2_s01_remote_principal_without_root_is_disabled(
    sqlite_service: MemoryService, layout: tuple[Path, Path], auth_method: str
) -> None:
    root, _ = layout
    app = MCPToolApplication(sqlite_service)
    with pytest.raises(AuthorizationError, match="disabled: no ingest root"):
        _distill(app, _admin(auth_method), root / "inside.md")


@pytest.mark.parametrize("auth_method", ("local", "stdio-local", "stdio-human-door"))
def test_l2_s01_local_stdio_principal_without_root_still_distills(
    sqlite_service: MemoryService, layout: tuple[Path, Path], auth_method: str
) -> None:
    _, outside = layout
    app = MCPToolApplication(sqlite_service)
    assert _distill(app, _admin(auth_method), outside).candidate_count == 1


def test_l2_s01_ingest_root_setting_loads_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("L9_MEMORY_DISTILL_INGEST_ROOT", str(tmp_path / "ingest"))
    assert load_settings(None).distill_ingest_root == tmp_path / "ingest"
    assert MemorySettings().distill_ingest_root is None
