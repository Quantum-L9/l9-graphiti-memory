<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/SCU_2026_12_MEMORY/M5_GRAPH_DISCOVERY.md
layer: documentation
owner: memory-control-plane
status: active
version: 2.5.0
updated: 2026-12-06
/L9_META -->

# M5 — Graph discovery recipes (SCU_2026_12_MEMORY)

Status: recipes documented and unit-tested. This milestone records **experience**
(recipes over recurring failure mechanisms), not campaign state: nothing here
creates or mutates canonical records, and no saga is written into the campaign.
Every recipe answer is `authority_class: advisory_projection` bound to canonical
records through `supporting_record_ids`; unsupported provider observations are
reported separately and never served as authority.

## Scope

Four existing, governed graph-intelligence operations are exercised over the
recurring failure mechanisms catalogued in ADR-092 (and GI-025..GI-032):

| Operation | MCP tool | Default algorithm | Needs |
|---|---|---|---|
| `graph.neighborhood` | `memory.graph.neighborhood` | `bounded-neighborhood` | Neo4j, anchor |
| `graph.path` | `memory.graph.path` | `shortest-path` | Neo4j, anchor + target |
| `graph.structural_similarity` | `memory.graph.structural_similarity` | `fastrp-cosine` | GDS, anchor |
| `graph.community` | `memory.graph.community` | `louvain` | GDS |

The recipes are **procedures**, not new operations: they reuse the existing
service (`src/l9_graphite_memory/graph/service.py`), the canonical evidence
linker (`graph/evidence.py`), the algorithm policy (`graph/algorithm_policy.py`),
and the provider port (`graph/ports.py`). See `docs/graph-intelligence/USAGE.md`
for the operation surface.

## Recipe catalog

Each row is one recipe: a failure mechanism that recurs across deployments, and
the reusable intervention that keeps the answer advisory and correct.

| Recipe | Operation | Recurring failure mechanism | Reusable intervention | Expected receipt |
|---|---|---|---|---|
| R-N-01 | neighborhood | `no_canonical_support` (a provider node cites another tenant's record) | Canonical evidence binding; never echo the foreign id | COMPLETE with the admitted node only; foreign id absent |
| R-N-02 | neighborhood | `relationship_type_not_allowed` | Shared request policy refuses before any provider call | FAILED `relationship_type_not_allowed` (policy) |
| R-P-01 | path | `unsupported_relationship` (edge has no canonical support) | Admit a path only when every hop has an admitted edge | COMPLETE nodes only; path reported unsupported |
| R-P-02 | path | `anchor_not_in_scope` (foreign or missing record anchor) | Refuse before the provider; foreign reads like missing | FAILED `anchor_not_in_scope` (anchor) |
| R-P-03 | path | `relationship_does_not_connect_hop` (edge orientation disagrees with `direction`) | Set `direction` (`out`/`in`/`both`) to the hop orientation | Path refused under `out`, served under `in` |
| R-S-01 | structural_similarity | `capability_unavailable` (no GDS) | Explicit capability detection; never empty COMPLETE | FAILED `capability_unavailable` (capability) |
| R-S-02 | structural_similarity | `unsupported_node` (a score member lacks canonical support) | Drop the pair whose member does not rehydrate | COMPLETE with the supported pair only |
| R-S-03 | structural_similarity | `algorithm_not_admitted` | Closed algorithm set; no silent substitution | FAILED `algorithm_not_admitted` (policy) |
| R-C-01 | community | `out_of_scope_dropped` (score from another group) | Count and report; PARTIAL rather than silently complete | PARTIAL with the in-scope score; `out_of_scope_dropped` |
| R-C-02 | community | `provider_error:<Type>` | Normalize the class; serve no results; no raw text | FAILED `provider_error:RuntimeError` |

## Recipe details

- **R-N-01 foreign-support isolation.** A provider node is admitted only when
  its `supporting_episode_ids` rehydrate to an ACTIVE record the principal's
  tenant owns in an authorized namespace. A node citing another tenant's record
  is reported as `no_canonical_support` and its id never appears in the receipt.
- **R-N-02 relationship allowlist.** The shared policy (`_shared_policy_refusal`)
  runs before capability, algorithm, anchor and provider stages. Requesting a
  relationship type outside `DEFAULT_RELATIONSHIP_ALLOWLIST` (for example
  `KNOWS`) is refused with zero provider work.
- **R-P-01 relationship support.** Node evidence says nothing about the edge
  between two nodes. A path whose edge cites an episode with no canonical record
  is `unsupported_relationship`; the nodes are still served, the path is not.
- **R-P-02 anchor scope.** `_record_anchors_in_scope` checks every record anchor
  against the caller's tenant, namespaces and ACTIVE state. A foreign target and
  a missing target produce the identical failure (`anchor_not_in_scope`), so the
  receipt reveals no existence oracle.
- **R-P-03 direction orientation.** Hop orientation follows the request's
  `direction`: `out` requires node[i]→node[i+1], `in` the reverse, `both`
  either. A supported edge between other nodes cannot carry the hop.
- **R-S-01 analytics unavailable.** GDS-backed operations are served only when
  the port reports the capability; otherwise they are `capability_unavailable`,
  never a silent empty answer (GI-029, GI-031).
- **R-S-02 canonical scores.** A similarity score is a pair of node members;
  both must be admitted nodes. A pair whose target node lacks canonical support
  is `unsupported_node`. The surviving pair carries `supporting_record_ids`
  drawn from the canonical store.
- **R-S-03 closed algorithm set.** `fastrp-cosine` is the only admissible
  similarity algorithm; `semantic-cosine` (or any other) is refused as
  `algorithm_not_admitted` before a provider call (GI-032).
- **R-C-01 out-of-scope community.** Community assignments are stream-only over
  the in-scope graph. A score whose group is outside the authorized
  GraphScopeKey groups is discarded, counted as `out_of_scope_dropped`, and the
  receipt becomes PARTIAL.
- **R-C-02 provider failure.** A provider exception is normalized to
  `provider_error:<Type>`; the receipt is FAILED with no results and raw
  provider text (including hostnames) never escapes.

## Advisory projection contract

All four operations return projection-derived observations, never canonical
memory (GI-004). The binding rules that the recipes rely on:

1. Every admitted result item carries `authority_class: advisory_projection`
   and `supporting_record_ids` (the canonical records that support it).
2. Candidate support ids are re-read from the canonical store and admitted only
   when tenant, authorized namespace, ACTIVE state, valid time and transaction
   time all agree with the request.
3. An observation with no admitted support is an
   `unsupported_projection_observation`; it is excluded from the
   authoritative-facing results and its reason is reported.
4. A provider item outside the authorized provider groups is discarded outright
   and reported as `out_of_scope_dropped`.
5. Provider failure, an unavailable capability, or an inadmissible algorithm is
   FAILED (or PARTIAL), never an empty COMPLETE (GI-029).

Sagas here are **experience only**: the recipes and their tests are
documentation of how the operations behave under failure, not campaign-state
artifacts. No canonical record, projection, or campaign ledger entry is written
by this milestone.

## Validation

The recipes are executable and asserted at the service boundary (fake port over
the real `GraphIntelligenceService`, `CanonicalEvidenceLinker`, and
`AlgorithmPolicy`):

```text
python -m pytest -q -p no:cacheprovider tests/unit/test_graph_discovery_recipes.py
```

`tests/unit/test_graph_discovery_recipes.py` maps one test per recipe (10
recipes) and asserts the receipt status, failure class, `supporting_record_ids`,
and the absence of foreign ids / raw provider text.
