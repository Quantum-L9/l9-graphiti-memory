# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_graph_on_carrier.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""G34-A/B: the graph-enabled production carrier admits exactly two projection
configurations (graph-off rollback and manifest+Neo4j graph-on), packages one
active Graphiti target with no Zep shadow, and supervises the continuous
projection worker beside the server in the same container (v3.4.0 amendment)."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from l9_graphite_memory.config import load_settings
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

GRAPH_ON = {
    "L9_MEMORY_PROJECTION_RUNTIME": "manifest",
    "L9_MEMORY_PROJECTION_MANIFEST": str(MANIFEST),
    "L9_MEMORY_GRAPH_BACKEND": "neo4j",
    "L9_MEMORY_GRAPH_NEO4J_URI": "neo4j://neo4j:7687",
    # The established configuration name: config/loader.py maps exactly this
    # key to settings.graphiti_mcp_url. The carrier guard must admit it, or the
    # profile's environment would pass the loader and still refuse to start.
    "GRAPHITI_MCP_URL": "http://graphiti-mcp:8000/mcp",
}


def _carrier_script(tmp_path: Path) -> Path:
    text = DOCKERFILE.read_text(encoding="utf-8")
    start = text.index("COPY --chmod=0755 <<'EOF' /usr/local/bin/l9-memory-carrier")
    body = text[start:].split("\n", 1)[1]
    script = body.split("\nEOF\n", 1)[0]
    path = tmp_path / "carrier.sh"
    path.write_text(script + "\n", encoding="utf-8")
    return path


def _run_carrier(
    tmp_path: Path,
    *,
    server: str = "exit 0",
    worker: str = "exit 0",
    timeout: float = 20,
    **overrides: str,
) -> subprocess.CompletedProcess[str]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    marker = tmp_path / "calls"
    for name, body in (("l9-memory-server", server), ("l9-memory-worker", worker)):
        stub = bindir / name
        stub.write_text(
            "#!/bin/sh\necho \"" + name + "\" >> \"$MARKER\"\n" + body + "\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
    env = dict(BASE_ENV)
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["MARKER"] = str(marker)
    env.update(overrides)
    return subprocess.run(
        ["/bin/sh", str(_carrier_script(tmp_path))],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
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


def test_graph_off_carrier_starts_the_server_only(tmp_path: Path) -> None:
    result = _run_carrier(
        tmp_path,
        L9_MEMORY_PROJECTION_RUNTIME="legacy",
        L9_MEMORY_GRAPH_BACKEND="none",
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "calls").read_text(encoding="utf-8").split() == ["l9-memory-server"]


def test_graph_on_carrier_runs_worker_beside_the_server(tmp_path: Path) -> None:
    # A live graph-on carrier runs the projection worker beside the server in
    # the same container. The stub server exits at once, so the supervisor must
    # report the server exit, stop the still-running worker and exit non-zero
    # so the restart policy acts; both processes must have been launched.
    result = _run_carrier(
        tmp_path,
        server="exit 0",
        worker="exec sleep 30",
        **GRAPH_ON,
    )
    calls = (tmp_path / "calls").read_text(encoding="utf-8").split()
    assert sorted(calls) == ["l9-memory-server", "l9-memory-worker"]
    assert result.returncode == 1
    assert "server exited; stopping the projection worker" in result.stderr


def test_worker_exit_stops_the_server_and_the_carrier(tmp_path: Path) -> None:
    # A worker that dies under a healthy server would strand outbox duties, so
    # the supervisor must stop the server and exit rather than keep serving.
    started = time.monotonic()
    result = _run_carrier(
        tmp_path,
        server="exec sleep 30",
        worker="exit 7",
        timeout=15,
        **GRAPH_ON,
    )
    elapsed = time.monotonic() - started
    assert result.returncode == 1
    assert "projection worker exited; stopping the server" in result.stderr
    assert elapsed < 10


def test_graph_on_worker_holds_the_same_graph_binding(tmp_path: Path) -> None:
    # Same container, same environment: the worker sees the exact binding the
    # server does, never a second configuration.
    result = _run_carrier(
        tmp_path,
        server="exec sleep 30",
        worker='echo "$L9_MEMORY_GRAPH_NEO4J_URI" >> "$MARKER"; exit 1',
        timeout=15,
        **GRAPH_ON,
    )
    assert result.returncode == 1
    assert "neo4j://neo4j:7687" in (tmp_path / "calls").read_text(encoding="utf-8")


def test_the_baked_manifest_stays_reachable_by_the_runtime_user() -> None:
    """COPY --chmod also sets the mode of the parent directories it creates.

    --chmod=0444 onto /etc/l9-memory/projections/ left /etc/l9-memory
    dr--r--r--, so the non-root runtime user could not traverse to the manifest
    and the carrier refused to start (v3.4.2 release-container carrier smoke,
    run 47191010233). The manifest is copied plainly and only the file is made
    read-only.
    """

    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "COPY --chmod=0444 config/projections/facts-v9.yaml" not in text
    copy = "COPY config/projections/facts-v9.yaml /etc/l9-memory/projections/facts-v9.yaml"
    chmod = "RUN chmod 0444 /etc/l9-memory/projections/facts-v9.yaml"
    assert copy in text and chmod in text
    assert text.index(copy) < text.index(chmod) < text.index("USER 10001:10001")
    for line in text.splitlines():
        if line.startswith("COPY --chmod=") and "/etc/l9-memory/" in line:
            raise AssertionError(f"COPY --chmod into a created directory: {line}")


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


def test_manifest_runtime_requires_graphiti_mcp_url(tmp_path: Path) -> None:
    env = dict(GRAPH_ON)
    del env["GRAPHITI_MCP_URL"]
    result = _run_carrier(tmp_path, **env)
    assert result.returncode == 64
    assert "GRAPHITI_MCP_URL" in result.stderr


def test_the_graph_on_environment_means_the_same_thing_to_carrier_and_loader(
    tmp_path: Path, monkeypatch
) -> None:
    """The guard and the application settings loader must accept one environment.

    A prefixed variable that only the guard read would let every carrier test
    pass against stubs while the real server refuses to start. This runs the
    same graph-on environment through both: the carrier admits it (it reaches
    the supervisor rather than exiting 64) and ``load_settings`` resolves every
    field the manifest runtime needs from those exact keys.
    """
    profile_env = dict(BASE_ENV)
    profile_env.update(GRAPH_ON)
    result = _run_carrier(
        tmp_path,
        server="exec sleep 30",
        worker="exit 7",
        timeout=15,
        # The base environment is already applied by _run_carrier; passing it
        # here would overwrite the PATH that holds the server/worker stubs.
        **GRAPH_ON,
    )
    assert result.returncode != 64, result.stderr
    assert "projection worker exited" in result.stderr

    for key, value in profile_env.items():
        if key.startswith(("L9_MEMORY_", "GRAPHITI_")):
            monkeypatch.setenv(key, value)
    settings = load_settings()
    assert settings.projection_runtime == "manifest"
    assert str(settings.projection_manifest) == str(MANIFEST)
    assert settings.graph_intelligence_backend == "neo4j"
    assert settings.graph_neo4j_uri == "neo4j://neo4j:7687"
    assert settings.graphiti_mcp_url == "http://graphiti-mcp:8000/mcp"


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
