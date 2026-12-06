# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_graph_discovery_recipes.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.5.0
#   updated: 2026-12-06

"""Graph-discovery recipes over recurring failure mechanisms.

Each test below is one recipe from
``docs/campaigns/SCU_2026_12_MEMORY/M5_GRAPH_DISCOVERY.md``: an existing graph
operation (``graph.neighborhood``, ``graph.path``,
``graph.structural_similarity``, ``graph.community``) exercised against one
recurring failure mechanism, with the reusable intervention that keeps the
answer advisory and bound to canonical records (ADR-092, GI-025..GI-032).

The recipes assert receipts, never mutate canonical memory: every result item
is ``authority_class: advisory_projection`` and carries
``supporting_record_ids`` drawn from the canonical store.
"""

from __future__ import annotations

from uuid import uuid4

from l9_graphite_memory.graph import graph_group_id
from l9_graphite_memory.graph.contracts import (
    GraphAnchor,
    GraphIntelligenceRequest,
    GraphOperation,
    GraphProviderEdge,
    GraphProviderNode,
    GraphProviderPath,
    GraphProviderResult,
    GraphProviderScore,
    GraphReceiptStatus,
)
from l9_graphite_memory.graph.ports import GraphCapability
from l9_graphite_memory.graph.service import GraphIntelligenceService
from tests.graph_fakes import FakeGraphPort, seeded_memory


def _request(**overrides) -> GraphIntelligenceRequest:
    values = {
        "operation": GraphOperation.NEIGHBORHOOD,
        "namespaces": ("shared",),
        "anchor": GraphAnchor(entity_uuid=uuid4()),
    }
    values.update(overrides)
    return GraphIntelligenceRequest(**values)


def _kinds(receipt) -> list[str]:
    return [item["kind"] for item in receipt.results]


# -- graph.neighborhood -------------------------------------------------


def test_recipe_neighborhood_foreign_support_is_isolated() -> None:
    """R-N-01: a provider node citing another tenant's record never counts.

    Failure mechanism ``no_canonical_support``. Intervention: the canonical
    evidence linker admits only support the principal's tenant owns; the
    foreign record is reported as an unsupported observation and its id never
    appears in the receipt.
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    foreign = write("tenant-b", "bravo secret in the shared namespace")

    def result(request):
        group = request.group_ids[0]
        return GraphProviderResult(
            operation=request.operation,
            nodes=(
                GraphProviderNode(
                    entity_uuid=uuid4(),
                    group_id=group,
                    name="falcon",
                    supporting_episode_ids=(own,),
                ),
                GraphProviderNode(
                    entity_uuid=uuid4(),
                    group_id=group,
                    name="ghost",
                    supporting_episode_ids=(foreign,),
                ),
            ),
        )

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort({GraphOperation.NEIGHBORHOOD: result}),
        namespace_policy=service.namespace_policy,
    )
    receipt = graph.execute(principal("tenant-a"), _request())

    assert receipt.status is GraphReceiptStatus.COMPLETE
    assert receipt.supporting_record_ids == (own,)
    assert [item["name"] for item in receipt.results] == ["falcon"]
    assert receipt.results[0]["authority_class"] == "advisory_projection"
    assert receipt.unsupported_projection_observations[0]["reason"] == "no_canonical_support"
    assert str(foreign) not in receipt.model_dump_json()


def test_recipe_neighborhood_relationship_allowlist() -> None:
    """R-N-02: a relationship type outside the allowlist is refused up front.

    Failure mechanism ``relationship_type_not_allowed``. Intervention: the
    shared request policy runs before any provider call, so an unallowlisted
    relationship is refused with no provider work.
    """

    service, store, principal, _write = seeded_memory()
    port = FakeGraphPort({})
    graph = GraphIntelligenceService(store, port, namespace_policy=service.namespace_policy)

    receipt = graph.execute(principal("tenant-a"), _request(relationship_types=("KNOWS",)))

    assert receipt.status is GraphReceiptStatus.FAILED
    assert receipt.failures == ({"class": "relationship_type_not_allowed", "stage": "policy"},)
    assert port.requests == []


# -- graph.path ---------------------------------------------------------


def test_recipe_path_relationship_support_is_required() -> None:
    """R-P-01: node support never stands in for the edge between two nodes.

    Failure mechanism ``unsupported_relationship``. Intervention: a path is
    served only when every hop has an admitted edge with canonical support;
    otherwise the nodes are served and the path is reported unsupported.
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    a, b = uuid4(), uuid4()
    edge_uuid = uuid4()

    def result(request):
        group = request.group_ids[0]
        return GraphProviderResult(
            operation=request.operation,
            nodes=(
                GraphProviderNode(entity_uuid=a, group_id=group, supporting_episode_ids=(own,)),
                GraphProviderNode(entity_uuid=b, group_id=group, supporting_episode_ids=(own,)),
            ),
            edges=(
                GraphProviderEdge(
                    edge_uuid=edge_uuid,
                    source_uuid=a,
                    target_uuid=b,
                    relationship_type="RELATES_TO",
                    group_id=group,
                    supporting_episode_ids=(uuid4(),),
                ),
            ),
            paths=(GraphProviderPath(node_uuids=(a, b), edge_uuids=(edge_uuid,), length=1),),
        )

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort({GraphOperation.PATH: result}),
        namespace_policy=service.namespace_policy,
    )
    receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.PATH,
            anchor=GraphAnchor(entity_uuid=a),
            target=GraphAnchor(entity_uuid=b),
        ),
    )

    assert receipt.status is GraphReceiptStatus.COMPLETE
    assert _kinds(receipt) == ["node", "node"]
    reasons = {item["kind"]: item["reason"] for item in receipt.unsupported_projection_observations}
    assert reasons == {"edge": "no_canonical_support", "path": "unsupported_relationship"}


def test_recipe_path_foreign_target_is_refused_like_missing() -> None:
    """R-P-02: an anchor that is not the principal's active record is refused.

    Failure mechanism ``anchor_not_in_scope``. Intervention: a foreign or
    missing record anchor reads alike (no oracle) and the provider is never
    called.
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    foreign = write("tenant-b", "bravo secret")
    port = FakeGraphPort({GraphOperation.PATH: GraphProviderResult(operation="graph.path")})
    graph = GraphIntelligenceService(store, port, namespace_policy=service.namespace_policy)

    foreign_receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.PATH,
            anchor=GraphAnchor(record_id=own),
            target=GraphAnchor(record_id=foreign),
        ),
    )
    missing_receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.PATH,
            anchor=GraphAnchor(record_id=own),
            target=GraphAnchor(record_id=uuid4()),
        ),
    )

    assert foreign_receipt.failures == missing_receipt.failures
    assert foreign_receipt.failures[0]["class"] == "anchor_not_in_scope"
    assert port.requests == []


def test_recipe_path_direction_selects_hop_orientation() -> None:
    """R-P-03: the request direction decides which hop orientation is served.

    Failure mechanism ``relationship_does_not_connect_hop``. Intervention:
    set ``direction`` so a path a->b carried by a b->a edge is refused under
    ``out`` and served under ``in`` (or ``both``).
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    a, b = uuid4(), uuid4()
    edge_uuid = uuid4()

    def result(request):
        group = request.group_ids[0]
        return GraphProviderResult(
            operation=request.operation,
            nodes=(
                GraphProviderNode(entity_uuid=a, group_id=group, supporting_episode_ids=(own,)),
                GraphProviderNode(entity_uuid=b, group_id=group, supporting_episode_ids=(own,)),
            ),
            edges=(
                GraphProviderEdge(
                    edge_uuid=edge_uuid,
                    source_uuid=b,
                    target_uuid=a,
                    relationship_type="RELATES_TO",
                    group_id=group,
                    supporting_episode_ids=(own,),
                ),
            ),
            paths=(GraphProviderPath(node_uuids=(a, b), edge_uuids=(edge_uuid,), length=1),),
        )

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort({GraphOperation.PATH: result}),
        namespace_policy=service.namespace_policy,
    )
    base = {
        "operation": GraphOperation.PATH,
        "anchor": GraphAnchor(entity_uuid=a),
        "target": GraphAnchor(entity_uuid=b),
    }
    out = graph.execute(principal("tenant-a"), _request(direction="out", **base))
    into = graph.execute(principal("tenant-a"), _request(direction="in", **base))

    assert "path" not in _kinds(out)
    assert "path" in _kinds(into)
    (refused,) = [i for i in out.unsupported_projection_observations if i["kind"] == "path"]
    assert refused["reason"] == "relationship_does_not_connect_hop"


# -- graph.structural_similarity ---------------------------------------


def test_recipe_similarity_unavailable_without_analytics() -> None:
    """R-S-01: without an analytics backend the operation is unavailable.

    Failure mechanism ``capability_unavailable``. Intervention: capability
    detection is explicit, so a backend without GDS refuses the operation
    instead of returning an empty COMPLETE (GI-029/GI-031).
    """

    service, store, principal, _write = seeded_memory()
    port = FakeGraphPort({})
    graph = GraphIntelligenceService(store, port, namespace_policy=service.namespace_policy)

    receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.STRUCTURAL_SIMILARITY,
            anchor=GraphAnchor(entity_uuid=uuid4()),
        ),
    )

    assert receipt.status is GraphReceiptStatus.FAILED
    assert receipt.failures == ({"class": "capability_unavailable", "stage": "capability"},)
    assert port.requests == []


def test_recipe_similarity_scores_need_canonical_nodes() -> None:
    """R-S-02: a similarity pair is served only when both nodes are canonical.

    Failure mechanism ``unsupported_node``. Intervention: the evidence linker
    drops a score whose member node has no canonical support and keeps the
    pair whose members rehydrate to the principal's active records.
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    anchor = uuid4()
    candidate = uuid4()
    ghost = uuid4()

    def result(request):
        group = request.group_ids[0]
        return GraphProviderResult(
            operation=request.operation,
            nodes=(
                GraphProviderNode(
                    entity_uuid=anchor, group_id=group, name="anchor", supporting_episode_ids=(own,)
                ),
                GraphProviderNode(
                    entity_uuid=candidate,
                    group_id=group,
                    name="candidate",
                    supporting_episode_ids=(own,),
                ),
                GraphProviderNode(
                    entity_uuid=ghost,
                    group_id=group,
                    name="ghost",
                    supporting_episode_ids=(uuid4(),),
                ),
            ),
            scores=(
                GraphProviderScore(
                    entity_uuid=anchor, group_id=group, target_uuid=candidate, score=0.9
                ),
                GraphProviderScore(
                    entity_uuid=anchor, group_id=group, target_uuid=ghost, score=0.4
                ),
            ),
        )

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort(
            {GraphOperation.STRUCTURAL_SIMILARITY: result},
            capabilities=(GraphCapability.STRUCTURAL_SIMILARITY,),
        ),
        namespace_policy=service.namespace_policy,
    )
    receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.STRUCTURAL_SIMILARITY,
            anchor=GraphAnchor(entity_uuid=anchor),
        ),
    )

    scores = [item for item in receipt.results if item["kind"] == "score"]
    assert receipt.status is GraphReceiptStatus.COMPLETE
    assert len(scores) == 1
    assert scores[0]["target_uuid"] == str(candidate)
    assert scores[0]["supporting_record_ids"] == [str(own)]
    assert scores[0]["authority_class"] == "advisory_projection"
    (unsupported,) = [
        item for item in receipt.unsupported_projection_observations if item["kind"] == "score"
    ]
    assert unsupported["reason"] == "unsupported_node"


def test_recipe_similarity_closed_algorithm_set() -> None:
    """R-S-03: a similarity algorithm outside the closed set is refused.

    Failure mechanism ``algorithm_not_admitted``. Intervention: no silent
    substitution (GI-032); ``semantic-cosine`` is rejected before the provider
    is called.
    """

    service, store, principal, _write = seeded_memory()
    port = FakeGraphPort({}, capabilities=(GraphCapability.STRUCTURAL_SIMILARITY,))
    graph = GraphIntelligenceService(store, port, namespace_policy=service.namespace_policy)

    receipt = graph.execute(
        principal("tenant-a"),
        _request(
            operation=GraphOperation.STRUCTURAL_SIMILARITY,
            anchor=GraphAnchor(entity_uuid=uuid4()),
            algorithm="semantic-cosine",
        ),
    )

    assert receipt.status is GraphReceiptStatus.FAILED
    assert receipt.failures == ({"class": "algorithm_not_admitted", "stage": "policy"},)
    assert port.requests == []


# -- graph.community ----------------------------------------------------


def test_recipe_community_out_of_scope_scores_are_dropped() -> None:
    """R-C-01: community scores from another group are discarded, not served.

    Failure mechanism ``out_of_scope_dropped``. Intervention: a provider score
    whose group is outside the authorized scope is counted and reported, and
    the receipt is PARTIAL rather than silently complete.
    """

    service, store, principal, write = seeded_memory()
    own = write("tenant-a", "falcon depends on osprey")
    node_a = uuid4()
    foreign_group = graph_group_id("tenant-b", "shared")

    def result(request):
        group = request.group_ids[0]
        return GraphProviderResult(
            operation=request.operation,
            nodes=(
                GraphProviderNode(
                    entity_uuid=node_a, group_id=group, supporting_episode_ids=(own,)
                ),
            ),
            scores=(
                GraphProviderScore(entity_uuid=node_a, group_id=group, community_id=1),
                GraphProviderScore(entity_uuid=node_a, group_id=foreign_group, community_id=7),
            ),
        )

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort(
            {GraphOperation.COMMUNITY: result},
            capabilities=(GraphCapability.COMMUNITY,),
        ),
        namespace_policy=service.namespace_policy,
    )
    receipt = graph.execute(
        principal("tenant-a"), _request(operation=GraphOperation.COMMUNITY, anchor=None)
    )

    scores = [item for item in receipt.results if item["kind"] == "score"]
    assert receipt.status is GraphReceiptStatus.PARTIAL
    assert len(scores) == 1
    assert scores[0]["community_id"] == 1
    assert scores[0]["authority_class"] == "advisory_projection"
    assert receipt.failures == ({"class": "out_of_scope_dropped", "stage": "evidence", "count": 1},)


def test_recipe_community_provider_failure_is_not_empty() -> None:
    """R-C-02: a provider failure is FAILED, never an empty COMPLETE.

    Failure mechanism ``provider_error:<Type>``. Intervention: the service
    normalizes the exception class, serves no results, and never echoes raw
    provider text (GI-029).
    """

    service, store, principal, _write = seeded_memory()

    def boom(request):
        raise RuntimeError("bolt://secret-host refused")

    graph = GraphIntelligenceService(
        store,
        FakeGraphPort(
            {GraphOperation.COMMUNITY: boom},
            capabilities=(GraphCapability.COMMUNITY,),
        ),
        namespace_policy=service.namespace_policy,
    )
    receipt = graph.execute(
        principal("tenant-a"), _request(operation=GraphOperation.COMMUNITY, anchor=None)
    )

    assert receipt.status is GraphReceiptStatus.FAILED
    assert receipt.results == ()
    assert receipt.failures[0]["class"] == "provider_error:RuntimeError"
    assert "secret-host" not in receipt.model_dump_json()
