# ADR-093: Graph Intelligence V1 Closure

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-093-graph-intelligence-v1-closure.md
layer: adr
owner: memory-control-plane
status: active
version: 2.5.0
updated: 2026-12-01
/L9_META -->


**Date:** 2026-09-27
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.5+ (campaign `l9-memory-graph-intelligence-v1`, slice PR-J)

## Status

Accepted

## Context

A read against the graph-intelligence dev pack (v1.0.0) found the build nearly
complete but seven acceptance items open:

1. The GI-080 restart and outage cases were not tested.
2. `graph.search` answered COMPLETE and empty on real Graphiti, because
   entity-node hits carry no episode reference.
3. `profile_ref` was accepted and ignored, although algorithm profiles do not
   exist yet (a silent no-op, contrary to GI-032).
4. Three health dimensions from `10_OBSERVABILITY` were missing: active GDS
   catalog graphs, projection lag, and the rehydration success rate.
5. The live Neo4j/GDS suites skipped in CI; they had passed only on a
   developer machine.
6. Live qualification used a scripted LLM, hash embeddings and an overlap
   reranker.
7. There was no cutover receipt and no rollback window (GI-090), and nothing
   stopped a legacy release before cutover.

## Decision

1. **Outage and restart proof.** A live test stops and starts Neo4j under a
   running service. The commands come from `L9_MEMORY_TEST_NEO4J_STOP_CMD` and
   `L9_MEMORY_TEST_NEO4J_START_CMD`; CI supplies `docker stop/start` of its
   service container.
   - During the outage, health is a typed unreachable state and operations
     answer FAILED with a failure class, never empty COMPLETE.
   - Canonical memory keeps writing and searching (GI-031).
   - After the restart, the same service instance recovers and analytics
     recover. A fresh adapter binds the same graph with the same schema
     fingerprint.
   - Qualification adds a Graphiti process restart: a new Graphiti keeps the
     projection and keeps projecting.
   - The first GDS call on a freshly started server pays a cold-start cost that
     can exceed the 3 s default budget. The runbook warms analytics before
     callers are enabled.
2. **`graph.search` binds entity hits.**
   - `ProjectionAdapter.search_entities` keeps Graphiti entity hits that carry
     no record id.
   - `GraphIntelligencePort.describe_entities` binds them through the existing
     entity → `MENTIONS` → episode → record support path, scoped to the
     request's derived groups.
   - Binding is served where the baseline structural capabilities are.
   - Without such a backend, entity hits are reported as unsupported
     observations with a reason, never dropped.
   - Graphiti's ranking stays the source of `graph.search`. `memory.search` is
     unchanged (GI-036).
3. **`profile_ref` is refused** (`profile_not_supported`, stage `policy`) in
   shared request policy, before any operation-specific path, until profiles
   exist (dev-pack V1.2).
4. **Health dimensions.** The capability report adds:
   - `gds_catalog_active`, read from the database, so it survives restarts;
   - `projection_lag_events` (the outbox backlog);
   - `rehydration_success_rate`: admitted ÷ (admitted + dropped candidates),
     excluding candidates never attempted, such as those left unbound when no
     backend was available or the budget was spent.

   New gauges `memory_graph_gds_catalog_active` and
   `memory_graph_projection_lag_events`, and counter
   `memory_graph_rehydration_admitted_total`.
5. **CI.**
   - **`graph-live` in `ci.yml`, every PR.** The job:
     - runs a `neo4j:5.26.31` service, whose tag pins GDS 2.13.13;
     - waits for Bolt and GDS;
     - runs the four live suites, including outage and restart;
     - guards the set of live-bound files;
     - fails if any live test skips.
   - **`graph-qualification.yml`, nightly and on dispatch.** It runs the
     real-model qualification. It fails on a missing credential or a skip.
6. **Real models in qualification.** The stand-ins are deleted. The model stack
   comes from the GAR intelligence harvest (the settled Graphiti deployment and
   donor ADR-0029), with this repository's stronger semantics winning:
   - **LLM:** OpenAI `MODEL_NAME` (default `gpt-5.5`) and `SMALL_MODEL_NAME`
     (default `gpt-4.1-nano`). These are graphiti-core 0.30.2's own defaults.
     They replace the harvested `gpt-4o-mini`, which is outdated.
   - **Embedder:** the model and dimensions pinned by the projection manifest
     (`config/projections/facts-v8.yaml`: `text-embedding-3-large`, 3072).
     The harness reads the manifest; it does not keep a second copy.
   - **Reranker:** `OpenAIRerankerClient` on the small model.
   - **Route:** `L9_QUAL_MODEL_ROUTE` is `openai` (default, `OPENAI_API_KEY`)
     or `openrouter` (the same OpenAI models through OpenRouter's
     OpenAI-compatible API, `OPENROUTER_API_KEY`). The route is explicit and
     recorded, never a fallback.
   - Assertions are properties, because real extraction is not deterministic.
7. **Cutover receipt and rollback window.**
   - `MemoryService.record_graph_cutover` (CLI `record-graph-cutover`, ADMIN)
     writes an append-only `GraphCutoverReceipt` to the operation ledger. The
     write goes through the capability-gated `commit_graph_cutover`.
   - The receipt is written only when every ACTIVE record in the namespace has
     a live link under the current provider scope scheme and the outbox is
     drained.
   - It records:
     - the previous and new binding (opaque references, never credentials);
     - the change reference;
     - the schema fingerprint and served capabilities;
     - the rollback window end.
   - `release_legacy_projection_copies(apply=True)` refuses (`CutoverNotReady`)
     until a cutover is recorded and its rollback window has ended.
   - The release receipt names the cutover that authorized it.
   - The latest cutover governs; earlier ones are kept.
   - Cutovers are tenant-scoped. The receipt carries the recording principal's
     `tenant_id`, and a release consults only its own tenant's cutovers: one
     tenant's closed window never opens another tenant's release in a shared
     namespace.
   - A cutover covers only the migration it recorded. An applied release
     refuses while any legacy copy it would release was superseded after the
     latest cutover; a later migration (B → C) needs its own cutover and
     window before B's copies may be declared destroyed.
   - `graph-cutover-status` reports the window. It is ADMIN, like recording,
     because receipts name bindings and actors.
   - Operator procedure: `docs/graph-intelligence/CUTOVER_RUNBOOK.md`.
8. **Integration with the projection runtime (ADR-084).** The campaign
   (ADR-085…ADR-093, originally numbered 084…092) merged after `main` adopted
   target-aware projections. Its single-projection rules now apply per
   target:
   - **Graph target.** Graph intelligence follows exactly one projection
     target (`projections.runtime.graph_projection_target`): in legacy mode the
     scalar adapter's target; in manifest mode the single active target serving
     `graph-search`, else the single active target. Shadow and disabled targets
     never feed it, and more than one candidate fails startup rather than
     picking a graph. `graph.search`, semantic graph strategies and the cutover
     readiness check all use this target.
   - **Delivery placement.** Manifest delivery (`project_rendered`) is placed
     like scalar delivery: the tenant-scoped group (ADR-085) and the canonical
     episode name with no `uuid` argument (ADR-091). Both paths record the
     scope scheme on the link.
   - **Stale-scope rebuild.** Each delivering target whose adapter declares a
     scope scheme re-projects its own stale or withdrawn links;
     `stale_scope_record_ids` reports them across targets.
   - **Legacy obligations per target.** Legacy copies, the withdrawn flag and
     the pending deletion receipt live on each target's link. A release clears
     every link of a record that carries legacy copies, and completes the
     deletion only when that leaves the record with no link in any target.
     Otherwise the store's guard (ADR-084, "no completion while any link
     remains") keeps the deletion pending until the other targets' erase
     events succeed.
9. **Confirmed ingestion and readiness (review of #83).**
   - Cutover readiness counts a record as projected only when its link is
     live under the current scope scheme **and** the graph target's adapter
     lists its episode (`GraphitiProjection.confirmed_records`, bounded by
     the episode lookup limit). Graphiti's `add_memory` only queues
     ingestion and can drop it, so a link alone is not proof. A record
     outside the lookup window, or a failed listing, is unconfirmed and the
     cutover is refused.
   - `L9_MEMORY_GRAPHITI_EPISODE_LOOKUP_LIMIT` sets the bounded episode
     lookup for both legacy and manifest Graphiti targets.
   - A required graph backend must be enabled as well as healthy: the
     `none` backend no longer satisfies `L9_MEMORY_GRAPH_REQUIRED=true`.
   - Link prediction applies the valid-time and transaction-time filters to
     every relationship it reads (path edges, the existing-edge check and
     neighbour degree).
   - Retirement and erasure by name locator fail closed when the episode
     listing returns as many episodes as the lookup limit: a retried write
     can leave a duplicate outside a truncated window, so the visible matches
     do not prove the copy is gone (review of #84).
   - Equal-length shortest paths are ordered by their node and relationship
     uuid sequences before the path budget applies, so the kept paths and the
     receipt digest are deterministic (review of #84).

## Alternatives Considered

- Serving `graph.search` from Neo4j full-text search instead of Graphiti's
  hybrid node search.
- Dropping `graph.search` from the capability report.
- Running real-model qualification on every PR.
- Recording cutover in the runbook only, without a store record or a release
  gate.
- Keeping deterministic stand-ins next to the real models.

## Rejected Alternatives

- **Neo4j full-text for `graph.search`.** It would change what `graph.search`
  means (the dev pack defines it as Graphiti's graph search) and lose its
  ranking.
- **Dropping the capability.** It is less than the contract promises.
- **Real models per PR.** Every run spends tokens and is non-deterministic.
  The deterministic live suites gate PRs; the real-model run gates nightly.
- **Runbook-only cutover.** An instruction cannot stop a premature release.
  The release is the assertion that the previous store is gone, so the gate
  belongs where the assertion is made.
- **Stand-ins alongside real models.** An inactive stub is a path by which a
  green run proves nothing.

## Invariants

GI-018, GI-026, GI-027, GI-029, GI-031, GI-032, GI-036, GI-080, GI-090;
AGENTS.md invariants 3, 6 and 8.

## Consequences

- `graph.search` returns entity hits with canonical support on real Graphiti.
- A legacy release now needs a recorded cutover with a closed rollback window.
  An in-place migration without a cutover keeps its deletions pending until one
  is recorded.
- CI proves the live graph suites on every PR. Real-model qualification needs
  the model credential in the repository's Actions secrets.
- Graphiti restart, Neo4j restart and outage are exercised.

## Security Impact

- The cutover and release gate close a lifecycle gap: the previous store
  cannot be declared destroyed before the cutover is recorded or while the
  rollback window is open.
- `describe_entities` is scoped to the principal's derived groups. A foreign
  entity returned by a hostile provider is reported `entity_not_found` and
  never served.
- Model credentials come only from the environment or an in-process binding.

## Migration Impact

- No schema change. Cutover receipts use the existing `operation_receipts`
  table (kind `graph_cutover`).
- `LegacyProjectionReleaseReceipt.cutover_receipt_id` is optional and reads
  older receipts as `None`.
- Deployments must record a cutover before releasing legacy copies.
- Campaign ADRs were renumbered 084…092 → 085…093 when they merged over
  `main`'s ADR-084; content is unchanged.

## Validation Requirements

- `tests/unit/test_graph_search_entity_binding.py`: binding, foreign support,
  no-backend reporting, missing entity, binding failure, merge, `profile_ref`
  refusal, `search_entities` scoping.
- `tests/unit/test_graph_health_dimensions.py`.
- `tests/integration/test_neo4j_restart_outage_live.py`, plus the live
  `graph.search` binding test in `test_neo4j_graph_traversal.py`.
- `tests/security/test_graph_cutover.py` (memory, SQLite, PostgreSQL):
  readiness refusal, persistence across restart, capability gate, release
  refused before the receipt and within the window, the latest cutover
  governs, tenant scoping, a later migration needs its own cutover, ADMIN
  only for recording and status.
- `tests/integration/test_projection_targets.py` (memory, SQLite,
  PostgreSQL): the graph target is the one active graph target; legacy
  obligations are per target; a release completes a deletion only when no
  other target holds a copy.
- `tests/qualification`: 15 real-model cases.

## Rollback Conditions

Revert the slice. Recorded cutover receipts remain in the ledger and are
ignored by older code. `graph.search` returns to COMPLETE-empty for entity
hits.

## Supersedes / Superseded By

Amends ADR-084, ADR-085, ADR-087, ADR-090, ADR-091 and ADR-092. Superseded by none.

## Amendment — live suites move to the nightly lane (2026-11-20)

Supersedes item 5's "**`graph-live` in `ci.yml`, every PR.**" Everything else
in item 5 stands: the job, its service, its file-set guard and its fail-on-skip
rule are unchanged.

- `ci.yml` now has two lanes. The PR lane (`pull_request`, `push` to `main`)
  runs `validate` (with the SonarQube Cloud upload) and `constellation-contract`.
  The nightly lane (`schedule` `41 5 * * *`, `workflow_dispatch`) runs
  `graph-live` and `full-capability-live`.
- Every job runs Python 3.12, the organization's locked interpreter (Core's
  toolchain lock), by operator decision of the same date. The former 3.10 and
  3.13 `validate` legs are removed: the product's core dependencies are gated
  `python_full_version >= '3.12'`, so the 3.10 leg tested a degraded install.
- `nightly-gate` (`tools/ci/nightly_head_gate.py`) lets a scheduled firing
  skip only when `main`'s HEAD already has a successful nightly-lane run of
  `ci.yml`. It reads earlier runs through the Actions API with `actions: read`.
  A lookup failure runs the lane, and a manual dispatch always runs it. The
  reason is written to the job summary.
- Why: the operator's CI scope rule (campaign
  L9-CI-UNIFIED-LEVERAGE-2026-11-20, finding 14). Expensive,
  environment-heavy checks run once a night and only when the repository
  changed, never on every PR.
- `graph-live` was failing on about half of the observed runs. The cause was
  `warm_analytics`: its warm-up graph had no episode, so on a fresh database
  health reported `Episodic`/`MENTIONS` missing. Every warm-up request was then
  refused as `capability_unavailable` before any GDS call. The first analytics
  test paid the GDS cold start against the 3 s default budget and intermittently
  reported `runtime_budget_exceeded`. The fixture now writes a real record as
  the warm-up episode, and the analytics module fails, named, when GDS is
  installed and the warm-up does not complete. The defect was repaired, not
  moved.
- Rollback: restore the PR-lane triggers on the three jobs. The fixture repair
  stands on its own.

## Amendment 2026-11-21: small model

OpenAI shut `gpt-4.1-nano` down on 2026-10-23; every live qualification run
since then failed with a model-not-found error. The `SMALL_MODEL_NAME`
default is now `gpt-5.6-luna`, the replacement OpenAI's deprecation table
names for it. `MODEL_NAME` stays `gpt-5.5` (no retirement announced).

- Contract impact: none; the model is qualification configuration.
- Open risk: the cross-encoder ranks with log-probabilities, and OpenAI's
  model page does not state logprobs support for `gpt-5.6-luna`. The next live
  run proves or refutes it; `vars.L9_QUAL_SMALL_MODEL_NAME` overrides the
  default without a code change.
- Rollback: set `vars.L9_QUAL_SMALL_MODEL_NAME`; no older default is usable.

## Amendment 2026-11-30: reasoning effort

The first live runs on `gpt-5.6-luna` failed before reaching the reranker:
graphiti-core 0.30.2's automatic effort sends `reasoning.effort: "minimal"` to
every reasoning model outside the `gpt-5.5` family, and `gpt-5.6-luna` refuses
it (`400 unsupported_value`; it accepts `none`, `low`, `medium`, `high`,
`xhigh` and `max`). The harness now passes an explicit effort, `none` by
default (`L9_QUAL_REASONING_EFFORT`, a repository variable in the workflow),
which is what `gpt-5.5` already received. The logprobs risk recorded above is
still open until a run reaches the reranker.

## Amendment 2026-11-30: the model stack is a port; DeepSeek by default

Operator decision (2026-11-30): DeepSeek replaces OpenAI where deep reasoning
is needed and its flash model where it is not, and models must be
interchangeable without code change.

- The qualification harness (`tests/qualification/graphiti_harness.py`) names
  no provider, model, endpoint or credential. Three roles (LLM, embedder,
  reranker) are each bound from environment / repository variables, and the
  LLM wire protocol picks the graphiti-core client class as data (`responses`
  → `OpenAIClient`, `chat_completions` → `OpenAIGenericClient`). The
  `L9_QUAL_MODEL_ROUTE` table is removed. A missing value fails the run.
- Workflow defaults: LLM `https://api.deepseek.com`, `responses`,
  `deepseek-v4-pro` (deep), `deepseek-flash` (small), `DEEPSEEK_API_KEY`.
  The embedder stays on the manifest's `text-embedding-3-large` / 3072 over
  OpenAI, since DeepSeek documents no embeddings API. The reranker stays on
  `gpt-5.6-luna` over OpenAI (see QUALIFICATION.md "Reranker role").
- "Flash for memory maintenance": the memory service (`src/**`) makes no
  model call, so maintenance has no call site to move. Flash fills the small
  role of the qualified Graphiti stack.
- Supersedes the 2026-11-30 reasoning-effort default: `L9_QUAL_REASONING_EFFORT`
  is now unset by default (not sent). graphiti-core 0.30.2 sends an effort only
  to model ids starting `gpt-5`, `o1` or `o3`, so DeepSeek runs its documented
  default (thinking on, effort `high`).
- Contract impact: none; qualification configuration only.
- Rollback: set the repository variables back to the previous values; no code
  change.

## Amendment 2026-12-01: credentials and hosts are not configuration

Auditor finding F1 on #192. The 2026-11-30 port let a repository variable pick
which Actions secret each role received (`secrets[vars.L9_QUAL_*_CREDENTIAL]`)
and point that role at any endpoint, so a variable change could send a model
key to an arbitrary host. Narrowed, fail-closed:

- Each role's Actions secret is named statically in
  `.github/workflows/graph-qualification.yml`: LLM `DEEPSEEK_API_KEY`, embedder
  and reranker `OPENAI_API_KEY`. No expression indexes `secrets[...]`. The
  `L9_QUAL_*_CREDENTIAL` values are the same literals and are no longer
  repository variables.
- Credentials are present only in the "Run real-model qualification" step,
  not in the job environment.
- A "Check model endpoints" step runs first and refuses the run unless each
  role's endpoint is `https` on an exact host allow-listed for that role's
  secret (LLM `api.deepseek.com`; embedder and reranker `api.openai.com`),
  with no userinfo, port, query or fragment.
- Models, protocol, structured output and reasoning effort stay repository
  variables. Moving a role to another provider is a reviewed edit of the
  workflow (secret name plus allow-list), not a variable change.
- Test (stacked child of #192, ADR-0052): `tests/qualification/test_graph_qualification_workflow.py` asserts
  the static secret names and their scope, and runs the endpoint check from
  the workflow text against the defaults and every refused shape.
- Contract impact: none; qualification configuration only.
- Rollback: revert this amendment's workflow change; no code or data change.

## Amendment 2026-12-24: the embedding model runs on our own host

The founder keeps OpenAI's spending limit where it is after the intrusion, so OpenAI
refuses every embedding request and search by meaning cannot use it. Asked whether to
move it to Qwen on C1 before 3.4.13 is released, the founder answered yes on
2026-12-24, on the condition that it was tried on real records first.

- The embedder is Qwen3-Embedding-0.6B (Apache-2.0, 8-bit GGUF, revision
  `370f27d7550e0def9b39c1f16d3fbaa13aa67728`) at 1024 dimensions, served by
  llama.cpp in a container on the memory server's private network. It has no
  account, no key and no bill, and no record leaves the host to be embedded.
- `config/projections/facts-v9.yaml` names it. The manifest keeps its version: the
  graph was lost with the old server and nothing has been projected since, so no
  stored vector has the former 3072 dimensions. From the first projected record on,
  another model or dimension needs a new manifest version and a rebuilt graph.
- The hosted server has no reranker. Its two searches (`search_nodes`,
  `search_memory_facts`) rank with reciprocal rank fusion or graph distance and never
  called the one that was configured. The nightly qualification still exercises one, on
  OpenAI, and is red for as long as OpenAI refuses requests.
- Extraction stays on DeepSeek, which still receives the text of each record.
- Trial, 2026-12-24, with graphiti-core's own embedder on 184 distinct facts from the live
  store and 24 questions that avoid their wording: the right fact came first for 15 and
  in the first ten for 18. Matching words alone (BM25) gave 4 and 15. It is a small
  trial with questions written by the agent, and says nothing about OpenAI's model,
  which could not be run. On two processor threads it embedded 184 facts in 57 seconds
  and held about 1.5 GB of memory.
- Rejected: Mistral (another account and bill, and the stored key is refused); a larger
  Qwen model (the server has about 5.5 GB of memory free).
- Contract impact: the deployment contract gains a container (3.4.13). No API, record
  schema or store schema changes.
- Rollback: restore the former embedder block and manifest values, publish the image,
  and rebuild the graph.

## Amendment 2026-12-25: extraction runs on DeepSeek Flash

The founder chose the faster model on 2026-12-24 (New York time): "i like the faster way".

- `deepseek-flash` fills both language-model roles, on the server and in the nightly
  qualification. `deepseek-v4-pro` had the deep role.
- Reason: Graphiti handles one episode of a group at a time. On C1 with `deepseek-v4-pro`, the
  first real records took 129, 138 and 231 seconds each. The organization namespace alone has 3,239
  records to load, which is more than five days, and new records of that namespace wait behind them.
- Trial, 2026-12-24, the same four made-up facts through both, each on its own server: 306 seconds
  with Pro and 55 with Flash. Flash stored 12 facts and answered 4 of 4 reworded questions, Pro 13
  facts and 3 of 4. It is a small trial, and the agent wrote the facts and the questions.
- Graphiti keeps accepted episodes in memory until it has processed them, and Memory counts them as
  delivered. A restart loses what waits. A large load therefore goes in batches, each finished before
  the next, and no deployment runs during one (`RUNBOOK.md`, "The graph after the rebuild").
- Contract impact: none. The records already in the graph stay as they are.
- Rollback: restore the model name, publish the image and name it in a release.

## Amendment 2026-12-30: the nightly reads the LLM key from Infisical

The Actions secret `DEEPSEEK_API_KEY` is a copy made by hand. DeepSeek has refused it with 401 since
2026-12-24, so every nightly qualification failed although the key in Infisical may work.

- The qualification job reads the key from Infisical at run time, with GitHub's own identity token, as
  l9-deploy already does. Nothing for it is stored in GitHub, and nothing falls back to a stored copy.
- It has its own machine identity, which trusts only this repository's `main` and may read that one key.
  l9-deploy's identity is not reused: it exports whole production projects, and this job runs model output.
- The amendment of 2026-12-01 holds: the secret, the host and now the identity are literal text in the
  workflow, and no repository variable selects any of them. The reranker's key stays an Actions secret.
- `c1-graph-ops.yml` is unchanged. It names the same Actions secret for one operation, but it has been out
  of service since 2026-12-23. This identity could not serve it: its runner is C1 itself, and a login
  there would need its own subject (the environment `memory-maintenance`), so its own identity.
- Contract impact: none. No product code, record or store changes.
- Rollback: restore the Actions secret reference in the workflow, and delete the identity in Infisical.
