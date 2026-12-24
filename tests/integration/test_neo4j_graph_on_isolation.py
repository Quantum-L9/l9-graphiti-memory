# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/integration/test_neo4j_graph_on_isolation.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""GRAPH-ON isolation and provider failure, composed from the deployed profile (MEM-GQ1).

Operator decision MEM25: PostgreSQL stays canonical, Graphiti and Neo4j stay
derived, and a graph failure must not take canonical Memory offline. This
module proves the composition-level half of that claim offline, on every pull
request, from the exact graph pins of ``.l9/deployment.yaml``:

- ``build_runtime()`` composes the GRAPH-ON runtime from the profile's own
  ``L9_MEMORY_*`` / ``GRAPHITI_*`` environment;
- the Neo4j reader is the only party that sees the graph credential, and it
  never sees the canonical store's credential;
- canonical write, search and hydrate open no Neo4j session at all;
- with the reader down (``ServiceUnavailable``) or refused (``AuthError``,
  the failure a separated or rotated reader credential produces), ``/readyz``
  stays 200 with a truthful ``graph`` block, ``/healthz`` stays 200, graph
  operations answer ``FAILED`` with a typed failure, and canonical memory keeps
  working;
- neither probe body carries the graph password.

Offline substitutions, stated rather than hidden: the canonical store is
SQLite (the PostgreSQL store is proven in ``full-capability-live`` and the
store conformance matrix, not here), the projection manifest is the
repository's ``config/projections/facts-v9.yaml`` (the image bakes the same
file at the profile's ``/etc`` path), HTTP auth is off (the probes are
unauthenticated in both modes), and the Neo4j driver is the real package with
``GraphDatabase.driver`` replaced by a recorder whose sessions raise the
driver's own exceptions. The live server's behaviour under a real outage is
``test_neo4j_restart_outage_live.py`` (nightly ``graph-live``).

This module deliberately binds no live Neo4j fixture or test-server
variable: it needs no server and runs in the PR lane. (CI's ``graph-live``
job lists every file that does; keep it that way.)
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import neo4j
import pytest
import yaml

from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.graph.contracts import (
    GraphAnchor,
    GraphIntelligenceRequest,
    GraphOperation,
    GraphReceiptStatus,
)
from l9_graphite_memory.runtime import MemoryRuntime, build_runtime

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".l9" / "deployment.yaml"
MANIFEST = ROOT / "config" / "projections" / "facts-v9.yaml"

# Sentinels, not credentials: each is asserted to stay on its own side.
GRAPH_PASSWORD = f"graph-reader-sentinel-{uuid.uuid4().hex}"
# Host and database only: a userinfo part would be a credential-shaped literal.
CANONICAL_DSN = "postgresql://canonical-sentinel-93ad.invalid:5432/canonical_sentinel_db"
NAMESPACE = "graph-on-isolation"


def _profile_environment() -> dict[str, str]:
    profile = yaml.safe_load(PROFILE.read_text(encoding="utf-8"))
    return {str(key): str(value) for key, value in profile["runtime"]["environment"].items()}


class _Recorder:
    """Stands in for ``neo4j.GraphDatabase.driver``; records every construction."""

    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.constructions: list[dict[str, Any]] = []
        self.sessions = 0

    def __call__(self, uri: str, **kwargs: Any) -> _Driver:
        self.constructions.append({"uri": uri, **kwargs})
        return _Driver(self)


class _Driver:
    def __init__(self, recorder: _Recorder) -> None:
        self._recorder = recorder

    def session(self, **_kwargs: Any) -> Any:
        self._recorder.sessions += 1
        raise self._recorder.failure

    def close(self) -> None:
        return None


def _principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="graph-on-agent",
        tenant_id="tenant-graph-on",
        read_namespaces=(NAMESPACE,),
        write_namespaces=(NAMESPACE,),
        maintain_namespaces=(NAMESPACE,),
    )


FAILURES = {
    "reader-down": lambda: neo4j.exceptions.ServiceUnavailable("connection refused"),
    "reader-refused": lambda: neo4j.exceptions.AuthError("authentication failure"),
}


@pytest.fixture(params=sorted(FAILURES))
def graph_on(request, monkeypatch, tmp_path):
    environment = _profile_environment()
    # The profile is the subject: it must still be the GRAPH-ON shape, with
    # the graph optional. If it changes, this module must be re-read.
    assert environment["L9_MEMORY_STORE_BACKEND"] == "postgres"
    assert environment["L9_MEMORY_GRAPH_BACKEND"] == "neo4j"
    assert environment["L9_MEMORY_PROJECTION_RUNTIME"] == "manifest"
    assert environment.get("L9_MEMORY_GRAPH_REQUIRED", "false").lower() == "false"
    assert "L9_MEMORY_GRAPH_NEO4J_PASSWORD" not in environment

    for key, value in environment.items():
        if key.startswith(("L9_MEMORY_", "GRAPHITI_")):
            monkeypatch.setenv(key, value)
    # Offline substitutions named in the module docstring.
    monkeypatch.setenv("L9_MEMORY_STORE_BACKEND", "sqlite")
    monkeypatch.setenv("L9_MEMORY_DATABASE_PATH", str(tmp_path / "canonical.sqlite3"))
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_PROJECTION_MANIFEST", str(MANIFEST))
    monkeypatch.setenv("L9_MEMORY_HTTP_AUTH_REQUIRED", "false")
    monkeypatch.delenv("L9_MEMORY_HTTP_AUTH_MODE", raising=False)
    monkeypatch.delenv("L9_MEMORY_HTTP_OAUTH_ISSUER", raising=False)
    # The secrets the rendered runtime.env carries, as sentinels.
    monkeypatch.setenv("L9_MEMORY_GRAPH_NEO4J_PASSWORD", GRAPH_PASSWORD)
    monkeypatch.setenv("L9_MEMORY_POSTGRES_DSN", CANONICAL_DSN)

    recorder = _Recorder(FAILURES[request.param]())
    monkeypatch.setattr(neo4j.GraphDatabase, "driver", recorder)
    runtime = build_runtime()
    try:
        yield runtime, recorder, environment
    finally:
        runtime.close()


def _canonical_round_trip(runtime: MemoryRuntime) -> str:
    principal = _principal()
    written = runtime.service.write(
        principal,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            content="osprey ledger reconciles nightly",
            provenance=Provenance(source="graph-on-isolation"),
        ),
    )
    found = runtime.service.search(
        principal, MemorySearchRequest(namespaces=(NAMESPACE,), query="osprey ledger")
    )
    assert written.record_id in {hit.record.record_id for hit in found.hits}
    hydrated = runtime.service.hydrate(
        principal, HydrationRequest(task="osprey ledger", namespaces=(NAMESPACE,))
    )
    assert str(written.record_id) in json.dumps(hydrated.model_dump(mode="json"))
    return written.record_id


def test_the_profile_composes_the_graph_on_runtime(graph_on) -> None:
    runtime, _recorder, environment = graph_on
    assert runtime.settings.graph_intelligence_backend == "neo4j"
    assert runtime.settings.graph_intelligence_required is False
    assert runtime.settings.graph_neo4j_uri == environment["L9_MEMORY_GRAPH_NEO4J_URI"]
    assert runtime.settings.projection_runtime == "manifest"
    assert runtime.graph_service is not None


def test_canonical_memory_opens_no_graph_session(graph_on) -> None:
    runtime, recorder, _environment = graph_on
    _canonical_round_trip(runtime)
    # Composition is lazy and canonical operations never touch the reader.
    assert recorder.constructions == []
    assert recorder.sessions == 0


def test_only_the_reader_sees_the_graph_credential_and_never_the_canonical_one(graph_on) -> None:
    runtime, recorder, environment = graph_on
    runtime.graph_service.health(refresh=True)
    assert len(recorder.constructions) == 1
    construction = recorder.constructions[0]
    assert construction["uri"] == environment["L9_MEMORY_GRAPH_NEO4J_URI"]
    assert construction["auth"] == (environment["L9_MEMORY_GRAPH_NEO4J_USER"], GRAPH_PASSWORD)
    flattened = json.dumps(construction, default=str)
    assert "canonical-sentinel" not in flattened
    assert "canonical_sentinel_db" not in flattened


def test_graph_failure_degrades_truthfully_and_canonical_stays_online(graph_on) -> None:
    from fastapi.testclient import TestClient

    from l9_graphite_memory.server import create_http_app

    runtime, recorder, _environment = graph_on
    client = TestClient(create_http_app(runtime))

    ready = client.get("/readyz")
    assert ready.status_code == 200, ready.text
    graph = ready.json()["graph"]
    assert graph == {"enabled": True, "healthy": False, "required": False, "ready": True}
    assert recorder.sessions >= 1

    live = client.get("/healthz")
    assert live.status_code == 200, live.text

    for body in (ready.text, live.text):
        assert GRAPH_PASSWORD not in body
        assert "canonical-sentinel" not in body

    record_id = _canonical_round_trip(runtime)

    receipt = runtime.graph_service.execute(
        _principal(),
        GraphIntelligenceRequest(
            operation=GraphOperation.NEIGHBORHOOD,
            namespaces=(NAMESPACE,),
            anchor=GraphAnchor(record_id=record_id),
        ),
    )
    assert receipt.status is GraphReceiptStatus.FAILED
    assert receipt.results == ()
    assert receipt.failures
    assert GRAPH_PASSWORD not in json.dumps(receipt.model_dump(mode="json"), default=str)
