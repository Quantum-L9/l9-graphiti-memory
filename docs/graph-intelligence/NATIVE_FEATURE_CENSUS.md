<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-06
/L9_META -->

# Native Graphiti feature census (v3.4.0 G34-C)

The v3.4.0 release enables Graphiti projection and Neo4j graph intelligence in
production by default. This census inventories the pinned native stack, states
for every feature what it actually is, and records a disposition for what L9
does not expose. It is the evidence behind `memory.graph.capabilities` and the
EXECUTABLE_SPEC's native-capability obligation (G34-C).

## Pinned identities

| Artifact | Pinned identity | Evidence |
| --- | --- | --- |
| Graphiti core | `graphiti-core==0.30.2` | `pyproject.toml` `graph-intelligence` extra; `tests/qualification/graphiti_harness.py` |
| Graphiti MCP server | getzep/graphiti tag `v0.30.2`, `mcp_server/src/graphiti_mcp_server.py` (13 `@mcp.tool` handlers) | server source inspected at the tag; default transport is streamable HTTP (`/mcp`), SSE deprecated |
| L9 transport | `HttpMcpTransport` (JSON-RPC over MCP Streamable HTTP, `Accept: application/json, text/event-stream`) | `src/l9_graphite_memory/transport.py:93` |
| Neo4j / GDS | Neo4j 5.26.31 + GDS 2.13.13 (qualified baseline) | `docs/graph-intelligence/QUALIFICATION.md` |
| Projection manifest | `config/projections/facts-v9.yaml` — one active `graphiti-primary` target, no Zep shadow | this release |

## Classification states

Each feature is classified along six independent axes:

- **core-supported** — the pinned `graphiti_core` implements it;
- **advertised** — the pinned MCP server exposes it as a tool;
- **implemented** — L9's adapter calls it (or implements the equivalent path);
- **configured** — the graph-on profile binds what the feature needs;
- **qualified** — proven by the qualification suite (in-process harness
  today; the executable live HTTP-server suite is
  `tests/qualification/test_graphiti_mcp_http_live.py` and runs as G34-D
  after the CTO forwards the Cursor substrate handoff);
- **exposed** — reachable by an agent through a governed L9 surface.

## The pinned MCP server tool inventory and dispositions

The v0.30.2 server advertises exactly these tools:

| Tool | core | advertised | implemented in L9 | configured | qualified | exposed through L9 | Disposition / reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `add_memory` | yes (`add_episode`) | yes | yes — `GraphitiProjection.add` | yes (manifest target `graphiti-primary`) | in-process (GI-080); live HTTP = G34-D | no direct tool; the outbox worker delivers | The one writer. Agents never call it directly: canonical writes queue an outbox event, the worker renders and delivers it. |
| `search_nodes` | yes (entity hybrid search) | yes | yes — `graph.search` strategy `graphiti-graph-search` | yes | in-process | yes — `memory.graph.search` | Entity hits are bound to canonical support through entity → `MENTIONS` → episode → record (ADR-093). |
| `search_memory_facts` | yes (fact hybrid search) | yes | yes — `graph.semantic_search` strategy `graphiti-semantic-search` | yes | in-process | yes — `memory.graph.semantic_search` | Same evidence binding; unsupported observations are reported, never served as authority. |
| `get_episodes` | yes | yes | yes — withdrawal and erasure lookup | yes | in-process | no | Lifecycle support for `delete_episode`; not a user-facing read. |
| `delete_episode` | yes (`remove_episode`) | yes | yes — verified erasure | yes | in-process | no direct tool; reached only through `memory.delete` | Provider queued acknowledgement is not confirmed ingestion; erasure completes through the existing outbox protocol. |
| `delete_entity_edge` | yes | yes | no | — | — | no | **Unsafe**: an unscoped delete outside the canonical lifecycle. A graph edge has no L9 authority to retire it. |
| `get_entity_edge` | yes | yes | no | — | — | no | **Redundant**: governed reads answer through `memory.graph.*` with evidence binding; a raw edge read would bypass scope and support checks. |
| `summarize_saga` | yes | yes | no | — | — | no | **Expensive on demand**: an LLM batch over a saga. Evaluated for M-H3; native summaries are derived graph knowledge, not canonical proposals (see `M_H3_NATIVE_FIRST_ASSESSMENT.md`). |
| `build_communities` | yes | yes | no | — | — | no | **Expensive on demand**, and **different object**: native Graphiti communities are derived from the graph; L9 `graph.community` is a bounded GDS (Louvain/Leiden) operation with its own policy. Not run per write. |
| `add_triplet` | yes | yes | no | — | — | no | **Unsafe**: an unscoped write bypass that would create graph facts with no canonical record behind them. |
| `get_episode_entities` | yes | yes | no | — | — | no | **Redundant**: the entity → episode → record binding already resolves evidence through the graph backend; a second lookup path would be parallel custom extraction. |
| `clear_graph` | yes | yes | no | — | — | no | **Unsafe/destructive**: no scope, no canonical authority. Never exposed to agents. |
| `get_status` | yes | yes | no | — | — | no | **Redundant**: backend health and `memory.graph.capabilities` govern status; a raw provider status is not evidence L9 can bind. |

The governed L9 graph surface itself (nine mature operations plus the
flag-gated tenth) is unchanged by this census: entity search, semantic/fact
search, traversal, neighborhood, paths, centrality (PageRank/degree/
betweenness), community (Louvain/Leiden), structural embedding and structural
similarity; `graph.link_prediction` stays inside its explicit flag and alpha
ceiling (`docs/graph-intelligence/USAGE.md`).

## Core-level capabilities the pinned core implements

The pinned core implements these behaviours in its episode pipeline. They are
core-supported, not all qualification-asserted: resolution quality, temporal
invalidation and retry idempotency depend on LLM extraction and the
provider's asynchronous queue, so the suites assert properties (scoping,
support, lifecycle), never exact outcomes.

- **Entity and fact extraction** — asserted: the in-process suite checks that
  extraction produces entities and edges scoped to one group.
- **Resolution/deduplication** — core-supported, not asserted by
  qualification; quality is not measured, and ADR-091's name-locator identity
  deliberately does not depend on the provider's resolution outcome.
- **Temporal invalidation** — core-supported; Graphiti's bi-temporal edges are
  derived knowledge. Canonical correction and retirement stay L9's authority
  and are asserted by the canonical lifecycle suites, never by this behaviour.
- **Evidence-linked hybrid retrieval** — asserted: the in-process suite binds
  fact/entity hits to canonical records; the G34-D suite asserts group
  identity and episode support on the actual HTTP server.
- **Episode identity and idempotency** — asserted at the L9 seam: the
  projection resolves a canonical episode name before writing, so a client
  retry targets the same episode (unit tests). Live qualification confirms
  the episode listing; it does not simulate a provider failure to prove
  duplicate suppression.

## What is deliberately not enabled

- No automatic community or saga batches per write; they are expensive and
  demand-driven only under an approved maintenance path.
- No raw `clear_graph`, `delete_entity_edge`, `add_triplet`, unscoped writes
  or provider credentials reachable by agents.
- No parallel custom extraction, ranking or summarization where a native
  implementation meets the governed requirement; the two search strategies
  are native, and structural analytics stay in the existing GDS policy.

## Qualification status and the open item

The in-process harness (`tests/qualification/graphiti_harness.py`) drives the
real `graphiti_core` 0.30.2 against a real Neo4j 5.26 + GDS 2.13. The pinned
HTTP server itself is exercised by the executable G34-D suite
(`tests/qualification/test_graphiti_mcp_http_live.py`) once the fresh
Neo4j/GDS substrate handoff arrives through the CTO: same database identity,
effective DeepSeek deep/small roles and `text-embedding-3-large`
3072-dimension embeddings, tool semantics, restart and provider-failure
behaviour. Until that pass runs, the
`qualified` column above says "in-process", never "live".

## Module classification census (M3)

SCU-2026-12-MEMORY M3 classifies every extraction, retrieval, projection,
lineage, graph and integration module against the pinned native stack using
five dispositions. The machine-readable census is
`docs/campaigns/SCU_2026_12_MEMORY/M3_NATIVE_CENSUS.yaml`; the counts are:

| Disposition | Count | Meaning |
| --- | --- | --- |
| `irreducible_governance` | 22 | Canonical authority the provider cannot own: admission, evidence binding, scope/identity derivation, policy gates, digests and receipts. |
| `thin_adaptation` | 11 | Maps L9 contracts onto graphiti MCP tools, Neo4j/GDS, zep-cloud or the constellation SDK with no independent semantics. |
| `resilience_compat` | 5 | Circuit breaker, rate limiter, cooperative deadline, and the two legacy import shims. |
| `duplicate_provider_function` | 0 | None: hybrid search/reranking, entity resolution, extraction and GDS analytics are delegated to the provider, not reimplemented. |
| `unused` | 1 | `episode_contract.py` — the legacy `reference_time` model; the mapping now lives in `schema/upcasters.py`. |

The priority findings, stated once and grounded in code:

- **reference_time** — canonical bi-temporality (`valid_from`/`valid_to` vs
  `recorded_at`) never leaves as `reference_time` on the MCP path: the pinned
  `add_memory` has no such field, `transport.py` forbids it, and the projection
  payload embeds the coordinates in the episode body. Query-time `as_of` /
  `recorded_before` map onto Graphiti's edge `valid_at`/`invalid_at`/
  `created_at`/`expired_at` in the Neo4j templates.
- **hybrid search and rerankers** — consumed, not reimplemented:
  `search_nodes`/`search_memory_facts` answer through `GraphitiProjection`, and
  `ranking.py` ranks canonical records with separated evidence signals, a
  distinct object from the provider's node/fact reranking.
- **entity resolution** — delegated to the provider; ADR-091 keeps canonical
  identity independent of the provider's resolution outcome, and the Neo4j
  adapter only resolves anchors and binds support through `MENTIONS`.
- **extraction context** — `extraction/atomic.py` is the canonical,
  evidence-bound source; Graphiti's LLM extraction only derives the projection,
  and provider candidates are validated and confidence-capped (X-05).
- **episode relationships** — provider-owned; L9 maps `memory:<record_id>`
  episode names and rehydrates support through `graph/evidence.py`.
