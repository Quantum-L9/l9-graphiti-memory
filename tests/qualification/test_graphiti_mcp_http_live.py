# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/test_graphiti_mcp_http_live.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""G34-D live qualification against the actual pinned Graphiti MCP HTTP server.

The in-process suite (``test_graphiti_live_qualification.py``) calls
graphiti-core through a substitute transport. This module exercises the real
deployment seam instead: ``HttpMcpTransport`` against the official Graphiti
MCP server over Streamable HTTP, with the intended model stack and the fresh
Neo4j/GDS substrate. It is the executable half of G34-02/G34-04/G34-D.

It never falls back and never guesses: without ``L9_QUAL_GRAPHITI_MCP_URL``
the module skips, and a configured but unreachable server fails. Synthetic,
namespace-isolated records only; every written record is retired at the end
of its test, so the fresh graph is left empty. The scoped fact checks accept
an empty list (extraction is not deterministic); the positive check requires
at least one returned fact to cite the provider episode that carries the
canonical record under test, so a silent empty answer fails.

Environment:
- ``L9_QUAL_GRAPHITI_MCP_URL`` (required to run): server base URL; the
  transport appends ``/mcp`` unless already present.
- ``L9_QUAL_GRAPHITI_MCP_TOKEN`` (optional): bearer token for the server.
- ``L9_QUAL_MCP_SDK_VERSION`` (default ``1.27.2``): expected
  ``serverInfo.version`` from the MCP handshake. The pinned Graphiti server
  constructs ``FastMCP('Graphiti Agent Memory')`` without a version, so the
  SDK reports the installed ``mcp`` package version (``1.27.2`` in the
  pinned ``mcp_server/uv.lock``), not the Graphiti core version. The Graphiti
  core identity (``0.30.2``) is proven separately from the image: its digest
  and ``/app/mcp/.graphiti-core-version`` file are recorded in the
  qualification receipt; the handshake cannot and must not assert it.
- ``L9_QUAL_INGEST_TIMEOUT_SECONDS`` (default 180): how long a queued episode
  may take to appear in ``get_episodes`` before the test fails. A queued ack
  is not confirmed ingestion (G34-04).
- ``L9_QUAL_NEO4J_URI`` / ``L9_QUAL_NEO4J_USER`` / ``L9_QUAL_NEO4J_PASSWORD``
  / ``L9_QUAL_NEO4J_DATABASE`` (optional): enables the vector-index dimension
  and similarity check. Skipped, not failed, when absent.

Process restart and hard provider failure are not simulated here: they need
control of the server process and its egress, so they are executed as the C1
procedure recorded in ``docs/graph-intelligence/QUALIFICATION.md`` (stop the
server, confirm the client reports it unavailable, restart it, confirm the
same session recovers and the episode is still confirmed). The transport's
session-expiry re-handshake is covered by the unit wire tests.
"""
from __future__ import annotations

import os
import time
import uuid
from types import SimpleNamespace

import pytest

from l9_graphite_memory.adapters import GraphitiProjection, SQLiteRecordStore
from l9_graphite_memory.adapters.graphiti_projection import episode_name, episode_name_locator
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.graph import graph_group_id
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.outbox_worker import OutboxWorker
from l9_graphite_memory.transport import HttpMcpTransport

_MCP_URL = os.environ.get("L9_QUAL_GRAPHITI_MCP_URL", "").strip()

#: The pinned server names its FastMCP instance exactly this, and the pinned
#: lockfile resolves ``mcp`` 1.27.2. A successor is a reviewed environment
#: change, never a silent default.
_MCP_SERVER_NAME = "Graphiti Agent Memory"
_MCP_SDK_VERSION = (os.environ.get("L9_QUAL_MCP_SDK_VERSION") or "1.27.2").strip()

pytestmark = [
    pytest.mark.skipif(
        not _MCP_URL,
        reason="G34-D live HTTP qualification needs L9_QUAL_GRAPHITI_MCP_URL",
    ),
    pytest.mark.filterwarnings("ignore::DeprecationWarning"),
]

# The core surface the projection and graph-intelligence paths require. Other
# tools may be enabled by the server's group configuration; the census
# (docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md) records their dispositions.
_REQUIRED_TOOLS = frozenset(
    {
        "add_memory",
        "delete_episode",
        "get_episodes",
        "search_memory_facts",
        "search_nodes",
    }
)


def _timeout_seconds() -> float:
    raw = os.environ.get("L9_QUAL_INGEST_TIMEOUT_SECONDS", "180").strip()
    try:
        value = float(raw)
    except ValueError:
        pytest.fail(f"L9_QUAL_INGEST_TIMEOUT_SECONDS={raw!r} is not a number")
    if value <= 0:
        pytest.fail("L9_QUAL_INGEST_TIMEOUT_SECONDS must be positive")
    return value


def _wait_until(predicate, *, description: str, timeout: float | None = None) -> None:
    deadline = time.monotonic() + (timeout if timeout is not None else _timeout_seconds())
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
            last_error = None
        except ProjectionError as exc:  # transient listing failure: retry
            last_error = exc
        time.sleep(3)
    detail = f" (last error: {last_error})" if last_error else ""
    pytest.fail(f"timed out waiting for {description}{detail}")


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    transport = HttpMcpTransport(
        url=_MCP_URL,
        token=os.environ.get("L9_QUAL_GRAPHITI_MCP_TOKEN") or None,
        timeout_seconds=120,
    )
    store = SQLiteRecordStore(tmp_path_factory.mktemp("g34d-http") / "qualification.sqlite3")
    projection = GraphitiProjection(transport)
    memory = MemoryService(store, projection)
    memory.initialize()
    worker = OutboxWorker(store, projection, MemorySettings(), worker_id="g34d-http")
    ns = f"g34d-{uuid.uuid4().hex[:10]}"
    return SimpleNamespace(
        transport=transport,
        projection=projection,
        memory=memory,
        worker=worker,
        ns=ns,
        created=[],
    )


def _principal(tenant: str, ns: str) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id=f"{tenant}-agent",
        tenant_id=tenant,
        read_namespaces=(ns,),
        write_namespaces=(ns,),
        maintain_namespaces=(ns,),
    )


def _write(world, tenant: str, marker: str) -> uuid.UUID:
    receipt = world.memory.write(
        _principal(tenant, world.ns),
        MemoryWriteRequest(
            namespace=world.ns,
            content=(
                f"Qualification marker {marker}: the synthetic zephyr deployment "
                "uses a cobalt ledger for isolated G34-D evidence."
            ),
            provenance=Provenance(source="qualification"),
        ),
    )
    assert receipt.record_id is not None
    world.created.append((tenant, receipt.record_id))
    return receipt.record_id


def _drain(world) -> dict[str, int]:
    totals = {"delivered": 0, "retried": 0, "dead": 0}
    for _ in range(10):
        result = world.worker.run_once()
        for key in totals:
            totals[key] += result[key]
        if result["claimed"] == 0:
            break
    return totals


def _confirm(world, tenant: str, record_id: uuid.UUID) -> None:
    def listed() -> bool:
        return record_id in world.projection.confirmed_records(tenant, world.ns)

    _wait_until(listed, description=f"episode for record {record_id} to be confirmed")


def _facts(result: object) -> list[dict]:
    """The ``facts`` list of a FactSearchResponse, refusing any other shape."""

    assert isinstance(result, dict), result
    assert "error" not in result, result
    facts = result.get("facts")
    assert isinstance(facts, list), result
    return facts


def _known_episode_uuids(world, group_id: str) -> set[str]:
    listing = world.transport.call_tool(
        "get_episodes", {"group_ids": [group_id], "max_episodes": 100}
    )
    assert isinstance(listing, dict) and "error" not in listing, listing
    episodes = listing.get("episodes")
    assert isinstance(episodes, list), listing
    return {
        str(item["uuid"])
        for item in episodes
        if isinstance(item, dict) and item.get("uuid")
    }


def assert_scoped_facts(
    facts: list[dict], *, group_id: str, known_episodes: set[str], limit: int
) -> None:
    """Every returned fact must stay inside the requested scope and cite support.

    An empty list is valid (real extraction is not deterministic). The
    counterexample this rejects is a search that answers with facts from
    another group, exceeds ``max_facts``, or drops the episode that produced
    the fact.
    """

    assert len(facts) <= limit, f"{len(facts)} facts exceed max_facts={limit}"
    for fact in facts:
        assert fact.get("group_id") == group_id, fact
        assert isinstance(fact.get("uuid"), str) and fact["uuid"], fact
        assert fact.get("source_node_uuid"), fact
        assert fact.get("target_node_uuid"), fact
        supporting = fact.get("episodes") or []
        assert supporting, f"fact has no episode support: {fact!r}"
        assert set(map(str, supporting)) <= known_episodes, (
            f"fact cites episodes outside the requested group: {fact!r}"
        )


def assert_evidence_linked(facts: list[dict], *, episode_uuid: str) -> None:
    """At least one returned fact must cite the episode that produced the record.

    This is the positive half of the retrieval contract. The scoped check above
    accepts an empty list because real extraction is not deterministic; this
    check refuses an empty list and refuses a result whose facts are not tied
    to the confirmed provider episode for the canonical record under test.
    """

    assert facts, "graph retrieval returned no facts for a confirmed episode"
    linked = [
        fact
        for fact in facts
        if episode_uuid in {str(item) for item in fact.get("episodes") or []}
    ]
    assert linked, (
        f"none of {len(facts)} returned facts cite the confirmed episode "
        f"{episode_uuid}: {facts!r}"
    )


def _episode_uuid_for_record(
    world, group_id: str, record_id: uuid.UUID
) -> str:
    """The one provider episode whose name carries this canonical record id."""

    listing = world.transport.call_tool(
        "get_episodes", {"group_ids": [group_id], "max_episodes": 100}
    )
    assert isinstance(listing, dict) and "error" not in listing, listing
    episodes = listing.get("episodes")
    assert isinstance(episodes, list), listing
    matches = [
        str(item["uuid"])
        for item in episodes
        if isinstance(item, dict)
        and item.get("uuid")
        and item.get("name") == episode_name(record_id)
    ]
    assert len(matches) == 1, (
        f"expected exactly one episode named {episode_name(record_id)!r} in "
        f"{group_id!r}, found {matches!r}"
    )
    return matches[0]


def _retire_created(world) -> None:
    for tenant, record_id in world.created:
        group_id = graph_group_id(tenant, world.ns)
        try:
            world.projection.retire(
                record_id,
                world.ns,
                locator=episode_name_locator(group_id, record_id),
                reason="G34-D qualification cleanup",
            )
        except ProjectionError:
            # Cleanup is best effort; the substrate is synthetic and fresh.
            pass


def test_actual_server_identity_and_pinned_tool_surface(world) -> None:
    tools = set(world.transport.list_tools())
    assert world.transport.server_info, (
        "the actual Graphiti MCP server did not report serverInfo in initialize; "
        "the pinned identity cannot be proven"
    )
    assert world.transport.server_info.get("name") == _MCP_SERVER_NAME, world.transport.server_info
    assert world.transport.server_info.get("version") == _MCP_SDK_VERSION, (
        f"server reported {world.transport.server_info!r}; the pinned FastMCP "
        f"instance reports the MCP SDK version {_MCP_SDK_VERSION!r}, while "
        "Graphiti core identity is proven from the image, not the handshake"
    )
    missing = _REQUIRED_TOOLS - tools
    assert not missing, f"server is missing required tools {sorted(missing)}; saw {sorted(tools)}"


def test_canonical_outbox_delivers_a_confirmed_episode_over_http(world) -> None:
    marker = f"zephyr-{uuid.uuid4().hex}"
    record_id = _write(world, "tenant-a", marker)
    totals = _drain(world)
    assert totals["delivered"] >= 1, totals
    assert totals["dead"] == 0, totals
    # A queued add_memory acknowledgement proves acceptance, not ingestion;
    # confirmation comes from the episode listing.
    _confirm(world, "tenant-a", record_id)
    group_id = graph_group_id("tenant-a", world.ns)
    retired = world.projection.retire(
        record_id,
        world.ns,
        locator=episode_name_locator(group_id, record_id),
        reason="G34-D qualification cleanup",
    )
    assert retired["retired"] is True
    assert retired["erased"] is False
    world.created.remove(("tenant-a", record_id))

    def gone() -> bool:
        return record_id not in world.projection.confirmed_records("tenant-a", world.ns)

    _wait_until(gone, description=f"retired episode {record_id} to leave the graph")


def test_tenant_groups_do_not_cross_on_the_actual_server(world) -> None:
    marker = f"zephyr-{uuid.uuid4().hex}"
    record_id = _write(world, "tenant-a", marker)
    assert _drain(world)["delivered"] >= 1
    _confirm(world, "tenant-a", record_id)

    other_tenant = "tenant-b"
    assert record_id not in world.projection.confirmed_records(other_tenant, world.ns), (
        "a record projected for tenant-a is visible in tenant-b's provider group"
    )
    group_b = graph_group_id(other_tenant, world.ns)
    result = world.transport.call_tool(
        "search_memory_facts",
        {"query": "cobalt ledger", "group_ids": [group_b], "max_facts": 10},
    )
    # Tenant-b has no episode in this namespace, so the only valid answer is
    # an empty fact list. A marker-absence check would accept facts from any
    # other wrong scope that happened not to repeat this marker.
    facts = _facts(result)
    assert facts == [], (
        f"tenant-b fact search returned {len(facts)} facts from another scope: {facts!r}"
    )
    _retire_created(world)


def test_fact_search_returns_bounded_canonical_scope(world) -> None:
    marker = f"zephyr-{uuid.uuid4().hex}"
    record_id = _write(world, "tenant-a", marker)
    assert _drain(world)["delivered"] >= 1
    _confirm(world, "tenant-a", record_id)
    group_a = graph_group_id("tenant-a", world.ns)
    result = world.transport.call_tool(
        "search_memory_facts",
        {"query": "cobalt ledger", "group_ids": [group_a], "max_facts": 5},
    )
    facts = _facts(result)
    # Real extraction is not deterministic, so an empty result is valid. Every
    # returned fact, however, must stay inside the requested tenant group, be
    # bounded by max_facts, and cite the episode that produced it: a fact
    # cannot be served without its provider-level support.
    known = _known_episode_uuids(world, group_a)
    assert_scoped_facts(facts, group_id=group_a, known_episodes=known, limit=5)
    _retire_created(world)


def test_graph_retrieval_returns_evidence_linked_facts(world) -> None:
    """Positive retrieval: a confirmed episode must surface as a linked fact.

    The tenant-isolation and bounded-scope tests above accept an empty fact
    list because extraction is not deterministic. This test is the positive
    half: after the episode is confirmed, a scoped fact search must return at
    least one fact, and that fact must cite the provider episode that carries
    this canonical record. A silent empty answer, or facts with no link to
    the confirmed episode, fails rather than skips.
    """

    marker = f"zephyr-{uuid.uuid4().hex}"
    record_id = _write(world, "tenant-a", marker)
    assert _drain(world)["delivered"] >= 1
    _confirm(world, "tenant-a", record_id)
    group_a = graph_group_id("tenant-a", world.ns)
    episode_uuid = _episode_uuid_for_record(world, group_a, record_id)
    facts: list[dict] = []

    def retrieved() -> bool:
        result = world.transport.call_tool(
            "search_memory_facts",
            {"query": "cobalt ledger", "group_ids": [group_a], "max_facts": 5},
        )
        facts[:] = _facts(result)
        return bool(facts)

    _wait_until(retrieved, description=f"a fact linked to episode {episode_uuid}")
    known = _known_episode_uuids(world, group_a)
    assert_scoped_facts(facts, group_id=group_a, known_episodes=known, limit=5)
    assert_evidence_linked(facts, episode_uuid=episode_uuid)
    _retire_created(world)


def test_unknown_tool_is_an_error_not_silent_success(world) -> None:
    with pytest.raises(ProjectionError):
        world.transport.call_tool("l9_memory_nonexistent_tool", {})


def test_stored_embeddings_match_the_manifest(world) -> None:
    """The embeddings the actual server stores honour the 3072/cosine contract.

    graphiti-core 0.30.2 on Neo4j creates no VECTOR index: it ranks with
    ``vector.similarity.cosine`` over the ``name_embedding`` / ``fact_embedding``
    properties it stores (``graph_queries.get_vector_cosine_func_query``). An
    earlier form of this test required at least one VECTOR index and so could
    never pass against the pinned server (first live run, C1 2026-12-03). The
    contract is the manifest's ``text-embedding-3-large`` at 3072 dimensions,
    so this test writes and confirms its own episode, then requires that the
    group's stored embeddings exist and are all 3072-dimensional, and that any
    VECTOR index present is 3072/cosine.
    """

    uri = os.environ.get("L9_QUAL_NEO4J_URI", "").strip()
    if not uri:
        pytest.skip("set L9_QUAL_NEO4J_* to check the actual stored embeddings")
    neo4j = pytest.importorskip("neo4j", reason="embedding check needs the neo4j driver")
    marker = f"vector-{uuid.uuid4().hex}"
    record_id = _write(world, "tenant-a", marker)
    assert _drain(world)["delivered"] >= 1
    _confirm(world, "tenant-a", record_id)
    group_a = graph_group_id("tenant-a", world.ns)
    user = os.environ.get("L9_QUAL_NEO4J_USER", "").strip()
    password = os.environ.get("L9_QUAL_NEO4J_PASSWORD", "")
    database = os.environ.get("L9_QUAL_NEO4J_DATABASE", "neo4j").strip() or "neo4j"
    driver = neo4j.GraphDatabase.driver(uri, auth=(user, password))
    sizes: list[int] = []
    try:

        def embedded() -> bool:
            records, _, _ = driver.execute_query(
                "MATCH (n:Entity {group_id: $g}) WHERE n.name_embedding IS NOT NULL "
                "RETURN size(n.name_embedding) AS size "
                "UNION ALL "
                "MATCH ()-[e:RELATES_TO {group_id: $g}]->() WHERE e.fact_embedding IS NOT NULL "
                "RETURN size(e.fact_embedding) AS size",
                g=group_a,
                database_=database,
            )
            sizes[:] = [int(record["size"]) for record in records]
            return bool(sizes)

        _wait_until(embedded, description=f"stored embeddings in group {group_a}")
        indexes, _, _ = driver.execute_query(
            "SHOW INDEXES YIELD name, type, options WHERE type = 'VECTOR' "
            "RETURN name, options ORDER BY name",
            database_=database,
        )
    finally:
        driver.close()
    assert sizes and all(size == 3072 for size in sizes), (
        f"stored embeddings are not all 3072-dimensional: {sorted(set(sizes))}"
    )
    mismatched: list[str] = []
    for row in (record.data() for record in indexes):
        config = (row.get("options") or {}).get("indexConfig") or {}
        dimensions = config.get("vector.dimensions")
        similarity = config.get("vector.similarity_function")
        try:
            dimensions_ok = int(dimensions) == 3072
        except (TypeError, ValueError):
            dimensions_ok = False
        if not dimensions_ok or str(similarity).lower() != "cosine":
            mismatched.append(
                f"{row.get('name')}: dimensions={dimensions!r} similarity={similarity!r}"
            )
    assert not mismatched, (
        "vector indexes do not match the manifest's text-embedding-3-large/3072 "
        f"cosine contract: {mismatched}"
    )
    _retire_created(world)
