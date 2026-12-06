# M4 — Projection Successor

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/SCU_2026_12_MEMORY/M4_PROJECTION_SUCCESSOR.md
layer: campaign
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-06
/L9_META -->

**Campaign:** SCU-2026-12-MEMORY
**Milestone:** M4 — projection successor
**Scope:** compare the accepted `facts-v9` rendering with a smaller,
extraction-oriented `facts-v10` candidate on representative CTO records;
classify every manifest field by where it is enforced and observed; and
investigate whether any native Graphiti `entity_types` can be seeded from
existing L9 identities.

## Objective

Three deliverables, all confined to the successor *design*:

1. **Rendering comparison.** `facts-v9` renders eleven canonical fields into
   the provider episode body. `facts-v10` is a smaller, extraction-oriented
   candidate that renders only the four fields Graphiti's LLM extraction
   consumes. The comparison is made on representative CTO records.
2. **Field classification.** Every field of the accepted `facts-v9` manifest is
   classified as `enforced_by_memory`,
   `enforced_and_observed_at_provider`, or `declarative_only`.
3. **Native `entity_types`.** Graphiti's `entity_types` config is empty; the
   milestone investigates which existing L9 identity vocabulary could seed it,
   and concludes the successor still does not write structured triplets
   (`add_triplet` is deferred).

`facts-v9` is untouched. The candidate is a new versioned file only:
`config/projections/facts-v10.candidate.yaml`.

## 1. Rendering comparison on representative CTO records

### 1.1 What each manifest renders

`render_projection` (projections/render.py) emits one
`field=<canonical-json>` line per declared render field, NFC-normalized, in
declared order. The episode body is that text, byte for byte
(ADR-063/ADR-084).

| | `facts-v9` (accepted) | `facts-v10.candidate` (proposal) |
| --- | --- | --- |
| `render.template` | `facts.render.v3` | `facts.render.v4` |
| `render.fields` | `record_id`, `schema_version`, `tenant_id`, `namespace`, `memory_class`, `content`, `assertion`, `temporal`, `provenance`, `confidence`, `tags` (11) | `record_id`, `memory_class`, `content`, `assertion` (4) |
| rendered body | full record bookkeeping + fact | extraction surface only |

The candidate keeps exactly what the provider's extractor needs to derive
entities and facts:

- `record_id` — canonical support identity (`_delivered_record_id`, R-03);
  the episode name already carries it as `memory:<record_id>` (ADR-091).
- `memory_class` — the canonical record class, the only L9 identity that
  today reaches the provider (see §3).
- `content` — the fact sentence; the primary extraction input.
- `assertion` — the structured `subject/predicate/object`; anchors entity and
  relation extraction.

The candidate drops `schema_version`, `temporal`, `provenance`, `confidence`
and `tags` (canonical bookkeeping the provider extractor would only treat as
noise), and — deliberately — drops `tenant_id` and `namespace` (§1.3).

### 1.2 Representative CTO records

Four records represent the classes the campaign's CTO decisions produce
(`MemoryClass` from contracts/enums.py, assertion shapes from
extraction/atomic.py `_ASSERTION_PATTERNS`):

| # | `memory_class` | `content` | `assertion` (subject · predicate · object) |
| --- | --- | --- | --- |
| R1 | `decision` | The CTO approved pinning graphiti-core 0.30.2 in the M3 census. | none (`approved` is not an assertion predicate) |
| R2 | `preference` | The memory sub-CTO prefers deterministic canonical rendering over provider ranking. | The memory sub-CTO · prefers · deterministic canonical rendering over provider ranking |
| R3 | `constraint` | A projection manifest requires a pinned embedding model revision. | A projection manifest · requires · a pinned embedding model revision |
| R4 | `semantic` | Graphiti's entity_types config is empty in the pinned MCP server. | Graphiti's entity_types config · is · empty in the pinned MCP server |

Illustrative `facts-v9` episode body for R2 (one `field=<canonical-json>`
line per declared field, dict keys sorted, strings NFC-normalized):

```text
record_id="5c689173-a564-43f8-a0fe-cffba19dc7b8"
schema_version="2.2.0"
tenant_id="tenant-a"
namespace="campaign-scu-2026-12-memory"
memory_class="preference"
content="The memory sub-CTO prefers deterministic canonical rendering over provider ranking."
assertion={"object":"deterministic canonical rendering over provider ranking","predicate":"prefers","subject":"The memory sub-CTO"}
temporal={"recorded_at":"2026-12-06T00:00:00Z","valid_from":"2026-12-06T00:00:00Z","valid_to":null}
provenance={"source":"cto-decision-ledger","source_digest":"<64-hex>"}
confidence={"score":0.85}
tags=["determinism","projection"]
```

The same record under the `facts-v10` candidate reduces to:

```text
record_id="5c689173-a564-43f8-a0fe-cffba19dc7b8"
memory_class="preference"
content="The memory sub-CTO prefers deterministic canonical rendering over provider ranking."
assertion={"object":"deterministic canonical rendering over provider ranking","predicate":"prefers","subject":"The memory sub-CTO"}
```

The R1 decision record carries no structured assertion, so both manifests
render `assertion=null`; the candidate still renders it because `assertion`
is always present on a `MemoryRecord` (exclude-none-free rendering). The
comparison is structural: the candidate halves the delivered surface and
removes every field that is not a direct input to provider extraction.

### 1.3 The `tenant_id` / `namespace` finding

`facts-v9` (and `facts-v8`) declare `tenant_id` and `namespace` as render
fields, so the manifest delivery writes the raw tenant id into the provider
graph. The scalar legacy payload does not:
`GraphitiProjection._projection_payload` substitutes `scope_scheme` +
`scope_digest`, and `tests/unit/test_projection_render.py:156` pins the
difference (`"tenant_id" not in legacy_body and "tenant_id" in body`).

This contradicts the scope-digest discipline in `graph/scope.py` (ADR-085):
the provider group id is the only scope identity that may cross the boundary.
The candidate removes both fields from the render, leaving scope identity to
the derived group id. That is the one render-contract change the successor
needs — see §5.

## 2. Manifest field classification

Taxonomy:

- **`enforced_by_memory`** — a hard invariant the memory control plane
  enforces. The compiler refuses any other value, or the runtime gates
  behavior on it; the provider never receives the value as data and has no
  role in enforcing it.
- **`enforced_and_observed_at_provider`** — memory pins the value and the
  provider materially realizes it: the value or its direct effect is
  delivered to or produced by the provider, so the provider's observable
  state reflects it.
- **`declarative_only`** — identity, metadata, or declared thresholds with no
  runtime enforcement and no provider observation; they document intent and
  shape digests/SLO monitoring only.

Every field of the accepted `facts-v9` manifest (43 fields), in manifest
order:

| # | Field | Classification | Rationale |
| --- | --- | --- | --- |
| 1 | `api_version` | declarative_only | Manifest schema discriminator; shape-checked, never provider data. |
| 2 | `kind` | declarative_only | Type discriminator. |
| 3 | `metadata.name` | declarative_only | Identity label; shapes target identity and digests. |
| 4 | `metadata.version` | declarative_only | Identity label; a bump is *required* when immutable derivation inputs change (ADR-063), but the value itself is a label. |
| 5 | `metadata.status` | enforced_by_memory | Runtime gates delivery/query by `active`/`shadow`/`retired` (ADR-084). |
| 6 | `providers[].id` | declarative_only | Local handle; validated unique, never leaves memory (not in target identity). |
| 7 | `providers[].type` | enforced_and_observed_at_provider | Selects the provider/adapter dialect; the provider *is* the realized target. |
| 8 | `providers[].target` | enforced_and_observed_at_provider | Selects the credentialed endpoint the delivery lands on. |
| 9 | `providers[].mode` | enforced_by_memory | Rollout gate (`active`/`shadow`/`disabled`); never observed by the provider. |
| 10 | `providers[].required` | enforced_by_memory | Whether target failure fails the operation; memory-side. |
| 11 | `source.event_types` | enforced_by_memory | Which canonical events project; the outbox enforces it. |
| 12 | `source.minimum_schema_version` | enforced_by_memory | Schema floor enforced before projection. |
| 13 | `authority.record_store` | enforced_by_memory | `canonical` is the only allowed store authority (compiler pattern). |
| 14 | `authority.vector_is_authoritative` | enforced_by_memory | Must be `false`; vector state is never authoritative. |
| 15 | `render.template` | enforced_and_observed_at_provider | Sent in `source_description` and recorded as episode `render_template`. |
| 16 | `render.fields` | enforced_and_observed_at_provider | The exact fields rendered into the episode body the provider receives. |
| 17 | `render.normalization` | enforced_and_observed_at_provider | NFC normalization applied to the delivered bytes. |
| 18 | `render.chunk_policy` | enforced_and_observed_at_provider | `atomic-record-v1` → one provider episode per canonical record. |
| 19 | `embedding.ownership` | enforced_and_observed_at_provider | `provider` delegates embedding; the provider manages the vectors. |
| 20 | `embedding.model` | enforced_and_observed_at_provider | The pinned model the provider embeds with; reflected in its vector index. |
| 21 | `embedding.dimensions` | enforced_and_observed_at_provider | Provider vector dimensionality. |
| 22 | `embedding.distance` | enforced_and_observed_at_provider | Provider similarity metric. |
| 23 | `embedding.similarity_space` | enforced_and_observed_at_provider | Names the provider vector index space. |
| 24 | `embedding.cache_policy` | enforced_by_memory | Memory-side content-addressed embedding cache-key derivation. |
| 25 | `scope.required` | enforced_by_memory | Mandatory tenant/namespace scope, fail-closed; the group id is *derived* from it. |
| 26 | `scope.fail_closed` | enforced_by_memory | Must be `true`. |
| 27 | `replay.ordering` | enforced_by_memory | Memory-side replay ordering. |
| 28 | `replay.strategy` | enforced_by_memory | Memory-side replay strategy. |
| 29 | `replay.partition_key` | enforced_by_memory | Memory-side replay partition (`tenant_id`). |
| 30 | `replay.side_effects` | enforced_by_memory | Must be `prohibited`. |
| 31 | `determinism.structural` | enforced_by_memory | Exact structural compilation, memory-side. |
| 32 | `determinism.render` | enforced_and_observed_at_provider | Exact-bytes guarantee realized at the provider. |
| 33 | `determinism.embedding_mode` | enforced_and_observed_at_provider | `provider-managed` restates that the provider owns embedding. |
| 34 | `determinism.retrieval_mode` | enforced_by_memory | Bounded-equivalence guarantee enforced by canonical rehydration. |
| 35 | `deletion.propagation` | enforced_and_observed_at_provider | `projection` + `vector_index` are erased at the provider; `cache` + `summary` are memory-side (mixed set, classified by its provider-observable members). |
| 36 | `deletion.attestation_required` | enforced_by_memory | Deletion never completes without attestation. |
| 37–43 | `slo.*` (7 fields) | declarative_only | Declared thresholds monitored, not hard-enforced at write time; not provider data. |

Tally: **12 declarative_only**, **17 enforced_by_memory**, **14
enforced_and_observed_at_provider**. The one deliberate judgment call is
`deletion.propagation` (a mixed set), classified by its provider-observable
members; `embedding.cache_policy` is the reverse — a memory-side mechanism
that only *feeds* the provider through the delivered bytes it keys.

The candidate changes classification only in `render.fields` (which fields
are provider-observed) and `render.template`; every governance and SLO field
is inherited unchanged from `facts-v9`.

## 3. Native `entity_types` from existing L9 identities

### 3.1 What the provider offers

Graphiti v0.30.2 stores nodes as `(:Entity {uuid, group_id, name, summary})`
and derives node labels from LLM extraction. The pinned MCP server's
taxonomy is unconstrained:

```yaml
# tools/graphiti-mcp-server/config.yaml:61
graphiti:
  entity_types: []
```

An empty `entity_types` means the provider's LLM may invent arbitrary entity
labels; L9 supplies no entity-type vocabulary, so no canonical class is
preserved as a provider node type.

### 3.2 What L9 identity actually reaches the provider today

The official `add_memory` argument set is exactly
`{name, episode_body, source, source_description, group_id}`
(transport.py `_ADD_MEMORY_ARGUMENTS`). Therefore:

- The canonical record class (`memory_class`) is folded into
  `source_description` as `l9-memory/<kind>` and, when metadata is present,
  `[metadata translated]` — a human-readable string, not a structured type.
- `source` is the Graphiti episode type (`json`/`text`), not a record-class
  type.
- Scope reaches the provider only as the derived group id
  (`l9g-v1-<sha256>`), never as tenant/namespace (except through the
  `facts-v9` render leak in §1.3).
- The episode `name` is `memory:<record_id>` (ADR-091).

The only existing L9 identity vocabularies that *could* seed native
`entity_types` are:

| L9 identity surface | Values | Today reaches provider as |
| --- | --- | --- |
| `MemoryClass` (contracts/enums.py) | `identity`, `preference`, `constraint`, `decision`, `episodic`, `semantic`, `procedural`, `observation`, `insight`, `meta` | `source_description` string only |
| `MemoryAssertion.predicate` (extraction/atomic.py) | `is`, `prefers`, `uses`, `requires` | inside `assertion` in the rendered body (facts-v9) |
| identity assertion dimensions (contracts/identity.py) | `release_identity`, `runtime_identity`, `constellation_identity`, `actor_identity`, `surface_identity` | not projected at all |

### 3.3 Finding

There is **no native L9 `entity_type`** in Graphiti's schema: `Entity` is the
single node label, and `entity_types` is empty. The natural seed for native
entity types is the canonical `MemoryClass` set — which today is already
passed per-episode as the record `kind` but is discarded into
`source_description` rather than declared in the provider config. The
successor candidate deliberately keeps `memory_class` in the rendered body so
the record class survives the episode boundary as extractable text, and it
does **not** introduce an `add_triplet` path: delivery stays on the
`add_memory` episode render, and any wiring of `entity_types` into the
provider config is a provider-side change outside this milestone's writable
scope (recorded as a follow-on, not attempted here).

## 4. Candidate summary

`config/projections/facts-v10.candidate.yaml`:

- `metadata.version: 10`, `status: shadow`, provider `mode: shadow` — the
  not-yet-active successor posture; promotion to `active` is a separate
  governed step (ADR-084).
- `render.template: facts.render.v4`, `render.fields:
  [record_id, memory_class, content, assertion]` — the extraction surface.
- `embedding.similarity_space: facts-v10-3072-cosine` — new index space for
  the new render digest.
- Everything else (`source`, `authority`, `scope`, `replay`, `determinism`,
  `deletion`, `slo`) inherited unchanged from `facts-v9`.

## 5. Change requirements (AGENTS.md)

- **Contract impact.** The candidate's render set drops `tenant_id` and
  `namespace`. `RenderContract.validate_fields` currently mandates
  `{record_id, tenant_id, namespace, content}`
  (projections/contracts.py:140). Accepting the candidate requires relaxing
  that required set to `{record_id, content}` (or
  `{record_id, content, memory_class, assertion}`), so scope is conveyed by
  the derived group id rather than rendered fields. This is the single
  contract amendment the candidate implies.
- **Migration impact.** None now: the `.candidate.yaml` suffix keeps the file
  out of the `config/projections/*.yaml` manifest glob
  (tools/assurance/validate_projection_manifests.py) and the carrier `COPY`,
  so no runtime, no store, and no provider data change. A future facts-v10
  promotion would introduce a new render digest and similarity space, and
  would require a version bump (ADR-063) plus rebuild/retire of v9 copies.
- **Exact wiring path.** None — candidate only; not bound in
  `projections/runtime.py`, not referenced by the carrier or factory.
- **Tests / validation.** The acceptance probe for this milestone is
  `test -s config/projections/facts-v10.candidate.yaml`. Contract-level
  validation of the successor would add a compiler case for the relaxed
  render-required set and a render test asserting `tenant_id`/`namespace` are
  absent from the manifest delivery while present in the legacy body inverse.
- **ADR update.** Required if and when the candidate is promoted: amend
  ADR-063's render-required field list and ADR-085's scope identity note to
  record that manifest render no longer emits tenant/namespace. Deferred
  until promotion.
- **Rollback condition.** Discard `config/projections/facts-v10.candidate.yaml`
  and this milestone note; `facts-v9` is untouched, so nothing else reverts.

## 6. References

- `config/projections/facts-v8.yaml`, `config/projections/facts-v9.yaml`
- `src/l9_graphite_memory/projections/contracts.py`,
  `compiler.py`, `render.py`, `runtime.py`
- `src/l9_graphite_memory/adapters/graphiti_projection.py`
- `src/l9_graphite_memory/adapters/neo4j_graph_templates.py`
- `src/l9_graphite_memory/graph/scope.py` (ADR-085 scope identity)
- `src/l9_graphite_memory/transport.py` (`_ADD_MEMORY_ARGUMENTS`)
- `src/l9_graphite_memory/contracts/enums.py` (`MemoryClass`),
  `contracts/identity.py`, `contracts/memory.py`
- `src/l9_graphite_memory/extraction/atomic.py` (assertion predicates)
- `tools/graphiti-mcp-server/config.yaml` (`entity_types: []`)
- `tests/unit/test_projection_render.py` (manifest-vs-legacy tenant_id pin)
- `docs/adr/ADR-063-projection-manifest-compiler-and-control-plane-boundaries.md`
- `docs/adr/ADR-084-projection-runtime-and-target-aware-lifecycle.md`
- `docs/adr/ADR-091-graphiti-episode-identity-and-live-qualification.md`
