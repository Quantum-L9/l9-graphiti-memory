<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/graph-intelligence/USAGE.md
layer: documentation
owner: memory-control-plane
status: active
version: 2.5.0
updated: 2026-12-06
/L9_META -->

# Graph Intelligence Usage

Decisions: ADR-085 (scope key) · ADR-086 (port, Neo4j) · ADR-087 (contracts,
evidence) · ADR-088 (traversal, paths) · ADR-089 (GDS analytics) · ADR-090
(surfaces, observability) · ADR-091 (Graphiti episode identity) · ADR-092 (audit remediation).

Graph intelligence is advisory projection intelligence. Every result item is
`authority_class: advisory_projection` and names the canonical records that
support it; unsupported observations are reported separately and never served
as authority.

## Operations

| Operation | MCP tool | Needs | Default algorithm |
|---|---|---|---|
| `graph.search` | `memory.graph.search` | Graphiti projection, `anchor.query` | `graphiti-graph-search` |
| `graph.semantic_search` | `memory.graph.semantic_search` | Graphiti projection, `anchor.query` | `graphiti-semantic-search` |
| `graph.traverse` | `memory.graph.traverse` | Neo4j, anchor | `bounded-traversal` (directed) |
| `graph.neighborhood` | `memory.graph.neighborhood` | Neo4j, anchor | `bounded-neighborhood` |
| `graph.path` | `memory.graph.path` | Neo4j, anchor + target, `max_depth ≥ 1` | `shortest-path` |
| `graph.centrality` | `memory.graph.centrality` | GDS | `pagerank` (`degree`, `betweenness`) |
| `graph.community` | `memory.graph.community` | GDS | `louvain` (`leiden`) |
| `graph.structural_embedding` | `memory.graph.structural_embedding` | GDS | `fastrp` (digests) |
| `graph.structural_similarity` | `memory.graph.structural_similarity` | GDS, anchor | `fastrp-cosine` |
| `graph.link_prediction` | `memory.graph.link_prediction` | GDS, anchor, flag + alpha ceiling | `adamic-adar` |

`memory.graph.capabilities` reports what is served right now and why the rest
is not.

`graph.search` ranks with Graphiti's entity-node search. Graphiti entities
carry no episode reference, so each hit is bound to canonical support through
the graph backend (entity → `MENTIONS` → episode → record, ADR-093) and
returned as `kind: entity_hit` with `supporting_record_ids`. Without a graph
backend that can bind them, entity hits are reported under
`unsupported_projection_observations` (`graph_backend_unavailable`), never
dropped.

## Request

```json
{
  "namespaces": ["repo-a"],
  "anchor": {"entity_uuid": "…"},
  "target": {"record_id": "…"},
  "relationship_types": ["RELATES_TO"],
  "direction": "both",
  "as_of": "2026-09-01T00:00:00Z",
  "limits": {"max_depth": 2, "max_nodes": 100, "max_edges": 250, "max_paths": 10, "max_runtime_ms": 3000}
}
```

There is no tenant field: the tenant is the authenticated principal's. There
is no query-text field for the database: statements are fixed server-side.

`max_runtime_ms` is a hard ceiling on how long a call waits (ADR-092). An
operation still running at the ceiling returns FAILED
`runtime_budget_exceeded`. Every provider statement draws on what is left
of the budget, and an answer that arrives after it is refused. A multi-namespace search that runs
out of budget returns what completed in time as `PARTIAL`
(`runtime_budget_exhausted`). Search operations refuse `target`,
`relationship_types` and a non-default `direction`
(`request_field_not_applicable`). `profile_ref` is refused on every
operation (`profile_not_supported`) until algorithm profiles exist. A path is
returned only when every
relationship on it has canonical support and connects that hop's two nodes.

## SDK

```python
from l9_graphite_memory.graph.contracts import GraphAnchor, GraphIntelligenceRequest

receipt = sdk.graph(
    GraphIntelligenceRequest(
        operation="graph.neighborhood",
        namespaces=("repo-a",),
        anchor=GraphAnchor(query="deployment pipeline"),
    )
)
if receipt.status == "COMPLETE":
    for item in receipt.results:
        ...  # item["supporting_record_ids"] -> canonical memory
```

## Receipt status

| Status | Meaning |
|---|---|
| `COMPLETE` | provider answered; results are bound to canonical support (possibly empty) |
| `PARTIAL` | truncated, items dropped as out of scope, rehydration or catalog-cleanup problem |
| `FAILED` | refused by policy, capability unavailable, or provider error; no results |

A `required: true` request turns any `PARTIAL` into `FAILED`.

## Discovery recipes

`docs/campaigns/SCU_2026_12_MEMORY/M5_GRAPH_DISCOVERY.md` documents tested
recipes that reuse four operations — `graph.neighborhood`, `graph.path`,
`graph.structural_similarity`, `graph.community` — over the recurring failure
mechanisms and reusable interventions below. Each recipe is asserted in
`tests/unit/test_graph_discovery_recipes.py`.

| Operation | Recurring failure mechanism | Reusable intervention |
|---|---|---|
| neighborhood | `no_canonical_support`, `relationship_type_not_allowed` | canonical evidence binding; shared-policy allowlist |
| path | `unsupported_relationship`, `anchor_not_in_scope`, `relationship_does_not_connect_hop` | per-hop edge support; anchor scope check; `direction` |
| structural_similarity | `capability_unavailable`, `unsupported_node`, `algorithm_not_admitted` | explicit capability detection; canonical node binding; closed algorithm set |
| community | `out_of_scope_dropped`, `provider_error:<Type>` | scope-bound stream; normalized failure, never empty COMPLETE |

Results stay `advisory_projection` and bound to canonical records; the recipes
are experience only and never campaign state.

## Enabling the backend

See [NEO4J_BINDING.md](NEO4J_BINDING.md) for settings and the least-privilege
reader, and [TENANT_SCOPE_MIGRATION.md](TENANT_SCOPE_MIGRATION.md) before
pointing it at an existing Graphiti database.
