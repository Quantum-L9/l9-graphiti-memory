"""G-02: entity support truncation cannot hide admissible canonical support.

``entity_supporting_episodes_v1`` ordered support ids lexically and cut them
at ``support_limit`` before the evidence linker filtered them, so an entity
mentioned by more than the bound of legacy episodes lost the one canonically
named episode that would have rehydrated: a false "unsupported" observation.

The template now ranks canonically named episodes (``memory:<record_id>``,
ADR-091) first and returns the full count, and the adapter reports a cut as
``truncated`` instead of letting it read as no support. The scripted driver
answers the way the template's ORDER BY / slice / count are written; the
template-shape test pins that the Cypher says so.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from l9_graphite_memory.adapters.neo4j_graph_intelligence import (
    Neo4jGraphIntelligence,
    Neo4jGraphIntelligenceConfig,
)
from l9_graphite_memory.adapters.neo4j_graph_templates import STRUCTURAL_TEMPLATES
from l9_graphite_memory.graph import graph_group_id
from l9_graphite_memory.graph.contracts import GraphLimits, GraphOperation, GraphProviderRequest
from tests.graph_fakes import FakeNeo4jDriver

GROUP = graph_group_id("tenant-a", "shared")
ENTITY = uuid4()


def _template(name: str) -> str:
    return next(t.cypher for t in STRUCTURAL_TEMPLATES if t.name == name)


def _episodes(legacy: int) -> list[tuple[str, str]]:
    """(episode name, support id): ``legacy`` uuid-named episodes plus one canonical.

    Legacy ids sort lexically below the canonical one, which is what the old
    lexical cut dropped.
    """

    canonical = UUID("ffffffff-ffff-4fff-bfff-ffffffffffff")
    rows = [("episode", f"00000000-0000-4000-8000-{index:012d}") for index in range(legacy)]
    rows.append((f"memory:{canonical}", str(canonical)))
    return rows


def _support_responder(episodes: list[tuple[str, str]]):
    # Answer as the registered Cypher orders: canonical-first only when the
    # template ranks it; otherwise the lexical order the old template used.
    canonical_first = "support_rank" in _template("entity_supporting_episodes_v1")

    def respond(bound):
        ranked = sorted(
            episodes,
            key=lambda item: (
                0 if canonical_first and item[0].startswith("memory:") else 1,
                item[1],
            ),
        )
        supports = list(dict.fromkeys(support for _, support in ranked))
        return [
            {
                "uuid": entity,
                "episodes": supports[: bound["support_limit"]],
                "support_total": len(supports),
            }
            for entity in bound["entity_uuids"]
        ]

    return respond


def _adapter(episodes) -> Neo4jGraphIntelligence:
    driver = FakeNeo4jDriver(
        responses={
            "anchor_entities_v1": [
                {
                    "nodes": [
                        {"uuid": str(ENTITY), "group_id": GROUP, "name": "F", "labels": ["Entity"]}
                    ],
                    "edges": [],
                }
            ],
            "entity_supporting_episodes_v1": _support_responder(episodes),
        }
    )
    adapter = Neo4jGraphIntelligence(
        Neo4jGraphIntelligenceConfig(uri="bolt://graph.invalid:7687"), driver_factory=lambda: driver
    )
    driver.bind(adapter)
    return adapter


def _describe(adapter: Neo4jGraphIntelligence):
    request = GraphProviderRequest(
        operation=GraphOperation.SEARCH,
        group_ids=(GROUP,),
        limits=GraphLimits(),
        operation_id="g02",
    )
    return adapter.describe_entities(request, (ENTITY,))


def test_l2_r_support_template_ranks_canonical_episodes_before_cutting() -> None:
    cypher = _template("entity_supporting_episodes_v1")
    order = cypher.index("ORDER BY support_rank, support")
    assert "STARTS WITH 'memory:' THEN 0 ELSE 1" in cypher
    assert order < cypher.index("[..$support_limit]")
    assert "size(supports) AS support_total" in cypher


def test_l2_r_over_fifty_legacy_episodes_keep_the_canonical_support() -> None:
    result = _describe(_adapter(_episodes(legacy=60)))
    (node,) = result.nodes
    assert UUID("ffffffff-ffff-4fff-bfff-ffffffffffff") in node.supporting_episode_ids
    assert result.truncated is False


def test_l2_r_support_beyond_the_bound_is_reported_truncated() -> None:
    adapter = _adapter(_episodes(legacy=Neo4jGraphIntelligence.support_limit + 5))
    result = _describe(adapter)
    (node,) = result.nodes
    assert len(node.supporting_episode_ids) == adapter.support_limit
    assert UUID("ffffffff-ffff-4fff-bfff-ffffffffffff") in node.supporting_episode_ids
    assert result.truncated is True
