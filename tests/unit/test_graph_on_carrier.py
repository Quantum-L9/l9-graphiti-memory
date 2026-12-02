# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_graph_on_carrier.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""G34-A: the graph-enabled production carrier admits exactly two projection
configurations (graph-off rollback and manifest+Neo4j graph-on) and packages
one active Graphiti target with no Zep shadow (v3.4.0 amendment)."""
from __future__ import annotations
import os
import subprocess
from pathlib import Path

from l9_graphite_memory.projections import (
    TargetMode,
    compile_projection,
    load_projection_manifest,
)
from l9_graphite_memory.projections.contracts import ProviderType

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "Dockerfile"
MANIFEST = ROOT / "config" / "projections" / "facts-v9.yaml"

BASE_ENV = {
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
    "L9_MEMORY_STORE_BACKEND": "postgres",
    "L9_MEMORY_POSTGRES_DSN": "postgresql://memory@db/memory",
    "L9_MEMORY_HTTP_AUTH_REQUIRED": "true",
    "L9_MEMORY_HTTP_AUTH_MODE": "oauth",
    "L9_MEMORY_HTTP_OAUTH_ISSUER": "https://tenant.example/",
    "L9_MEMORY_PROJECTION_BACKEND": "none",
    "L9_MEMORY_ACTIVE_BACKEND": "none",
}


def _carrier_script(tmp_path: Path) -> Path:
    text = DOCKERFILE.read_text(encoding="utf-8")
    start = text.index("COPY --chmod=0755 <<'EOF' /usr/local/bin/l9-memory-carrier")
    body = text[start:].split("\n", 1)[1]
    script = body.split("\nEOF\n", 1)[0]
    path = tmp_path / "carrier.sh"
    path.write_text(script + "\n", encoding="utf-8")
    return path


def _run_carrier(tmp_path: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    server = bindir / "l9-memory-server"
    server.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    server.chmod(0o755)
    env = dict(BASE_ENV)
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env.update(overrides)
    return subprocess.run(
        ["/bin/sh", str(_carrier_script(tmp_path))],
        env=env,
        capture_output=True,
        text=True,
    )


def test_facts_v9_has_one_active_graphiti_target_and_no_zep() -> None:
    compiled = compile_projection(load_projection_manifest(MANIFEST))
    assert compiled.version == 9
    assert len(compiled.targets) == 1
    target = compiled.targets[0]
    assert target.provider_id == "graphiti-primary"
    assert target.provider_type == ProviderType.GRAPHITI_MCP
    assert target.mode == TargetMode.ACTIVE
    assert compiled.embedding.dimensions == 3072
    assert compiled.embedding.distance == "cosine"
    assert all(t.provider_type != ProviderType.ZEP for t in compiled.targets)


def test_graph_off_carrier_starts(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="legacy",
        L9_MEMORY_GRAPH_BACKEND="none",
    )
    assert result.returncode == 0, result.stderr


def test_graph_on_carrier_starts_with_manifest_and_neo4j(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="manifest",
        L9_MEMORY_PROJECTION_MANIFEST=str(MANIFEST),
        L9_MEMORY_GRAPH_BACKEND="neo4j",
        L9_MEMORY_GRAPH_NEO4J_URI="neo4j://neo4j:7687",
    )
    assert result.returncode == 0, result.stderr


def test_manifest_runtime_requires_neo4j_backend(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="manifest",
        L9_MEMORY_PROJECTION_MANIFEST=str(MANIFEST),
        L9_MEMORY_GRAPH_BACKEND="none",
    )
    assert result.returncode == 64
    assert "must be neo4j" in result.stderr


def test_manifest_runtime_requires_readable_manifest(tmp_path: Path) -> None:
    missing = tmp_path / "absent.yaml"
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="manifest",
        L9_MEMORY_PROJECTION_MANIFEST=str(missing),
        L9_MEMORY_GRAPH_BACKEND="neo4j",
        L9_MEMORY_GRAPH_NEO4J_URI="neo4j://neo4j:7687",
    )
    assert result.returncode == 64
    assert "readable file" in result.stderr


def test_manifest_runtime_requires_neo4j_uri(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="manifest",
        L9_MEMORY_PROJECTION_MANIFEST=str(MANIFEST),
        L9_MEMORY_GRAPH_BACKEND="neo4j",
    )
    assert result.returncode == 64
    assert "NEO4J_URI" in result.stderr


def test_legacy_runtime_refuses_graph_backend(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="legacy",
        L9_MEMORY_GRAPH_BACKEND="neo4j",
    )
    assert result.returncode == 64
    assert "must be none" in result.stderr


def test_unknown_projection_runtime_is_refused(tmp_path: Path) -> None:
    result = _run_carrier(tmp_path, L9_MEMORY_PROJECTION_RUNTIME="shadow")
    assert result.returncode == 64
    assert "legacy or manifest" in result.stderr


def test_scalar_projection_backend_is_refused(tmp_path: Path) -> None:
    result = _run_carrier(tmp_path, L9_MEMORY_PROJECTION_BACKEND="http")
    assert result.returncode == 64
    assert "PROJECTION_BACKEND must be none" in result.stderr


def test_active_backend_is_refused(tmp_path: Path) -> None:
    result = _run_carrier(tmp_path, L9_MEMORY_ACTIVE_BACKEND="redis")
    assert result.returncode == 64
    assert "ACTIVE_BACKEND must be none" in result.stderr
