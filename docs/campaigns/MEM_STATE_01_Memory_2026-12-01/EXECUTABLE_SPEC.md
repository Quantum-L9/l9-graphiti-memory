# MEM-STATE-01, memory repository: executable specification

Status: AUDITED SPEC, 2026-12-01. Nothing here is released for build until the operator's GO.
Owner: memory master CTO (session_013kCcgPfPw3xp9K6NJXpS62), executed by the l9-graphiti-memory repository CTO.

Input under audit: Cursor-Governance `docs/campaigns/12-01-26/MEM_STATE_01/DESIGN_PACK.md` on main
`d760fa4e` (sha256 `b80bd3cb5404a435…`, PR #1285), sections 3, 4, 5, 7, 8 and 10. That pack stays the design of
record; this file replaces its section 5 as the build plan for this repository and records every correction the
audit found. Operator decisions in its section 9 (S4–S9, R1–R4, R2 = TAGS, R3 = AUTHORITY) are binding here.

Evidence heads: this repository `main` @ `b233780` (after #189 #190 #194 #196 #199 #200 #202), with open PRs
#201 (`ba3f84c`), #205 (remote-client OAuth token providers; #203 closed, superseded), #204 (reader attribution). Cursor-Governance
`main` @ `d760fa4e`. Paths without a prefix are under `src/l9_graphite_memory/`.

Architecture semantics bound (architect mode, admitted `Quantum-L9/.github`): architecture
`sha256:ac3b440f…`, evidence-provenance `sha256:3eec77f9…`, contracts-conformance `sha256:e499a076…`, governance
`sha256:c5d80dbd…`. Invariants applied: L9-AUTH-001 (no self-expanded authority: caller-set trust), L9-REVISION-001
(correction is a successor, never a rewrite: R3), L9-PROV-001 (campaign facts carry source and commit: R1),
L9-OWNER-001 (memory selects and ranks; consumers print: F4), L9-PROJECTION-001 (a brief selects, never invents),
L9-UNKNOWN-001 (a missed deadline is `DEFERRED`, never an empty success), L9-COMPAT-001 (compatibility is
declared by contract, not assumed from success: section 2).

## 1. Outcome on day 1

Release **3.2.0** ("day-1 memory") is the first release of this plan. When it is deployed and pinned, every agent on
the hosted door can, with tools it already has:

1. ask "what did agent X write in namespaces N since T" (`search` with `author` and `recorded_after`);
2. find every copy of a campaign fact across repository namespaces by its campaign tag and shared key (R2);
3. trust that a record's `source_trust` and `surface` were set by the server, not by the writer;
4. keep decisions and constraints from decaying out of ranking after four months;
5. prove from the service, not from a transcript, which agent read a record (#204);
6. run scripted reads and writes from a shell with a user-delegated token (#205), with no M2M token.

Everything after 3.2.0 adds capability; nothing in 3.2.0 waits for it.

## 2. Corrections to the pack (evidence-bound)

| # | Pack text | Finding | Evidence | Consequence here |
|---|---|---|---|---|
| X1 | §7 "deployment and the consumer pin move separately"; ADR-082 "additive responses" | False in practice. Every response model forbids unknown fields and the remote client parses into them, so any new response field makes an older pinned client fail `CONTRACT_MISMATCH`; a new lifecycle operation makes a newer client refuse an older server; an older server silently ignores unknown tool arguments, so a new selector returns unfiltered results | `remote_client.py:797-805` (`_typed`), `:103-106`, `:721-728`; `server.py:135`, `:189-195`; `mcp_tools.py:73-79` | New prerequisite slice **M-0** (section 4) ships and is pinned before any response-changing slice is deployed |
| X2 | F10 "curation is an extension, not new machinery" | Nightly maintenance has never completed: the last 7 admitted runs fail "no maintenance namespace configured", earlier runs skipped; a GitHub-hosted runner cannot reach the C1 Postgres, which publishes no port | `.github/workflows/nightly-maintenance.yml:22,94-135`; `RUNBOOK.md:273-278`; runs 46596353028 and the six before | R3 retirement and capsule curation do not run anywhere today. Reads stay correct (R3's superseded-pending ranking, slice M-E); retirement needs track **D-MAINT** (section 6) |
| X3 | M-C "`created_by` needs an index" | `created_by` is `tenant:principal_id`; on the OAuth door that is the person's `sub`, shared by every agent of that person. The agent is `provenance.source_agent_id`, stored only inside JSON | `services/memory_service.py:580`; `identity.py:223-226`; `oauth.py:824-853` | `author` selector = `source_agent_id`, served by an expression index |
| X4 | M-C "an enumerating read with a cursor" via search; F8 "new reads are selectors, not tools" | Search cannot enumerate: it requires a query, drops zero-relevance hits and orders by score. ADR-082 rejects a continuation **write** tool, not a read | `contracts/requests.py:91`; `retrieval/planner.py:299-310`; ADR-082:103-104,117-119 | `list` is a separate read operation, CLI-first, outside `LIFECYCLE_OPERATIONS` (section 4, M-C2) |
| X5 | M-C "three stores" | Postgres builds search from a fixed set of literal SQL strings, one per combination (ruff S608); four more selectors means 2^n strings | `adapters/postgres_store.py:85-105`, `:971-1018` | M-C first refactors the Postgres predicate into composed fixed fragments, behaviour-identical, proven by the existing conformance suite |
| X6 | M-D "caller-supplied surface is refused" (acceptance) | Already true on MCP. The real gaps: the OAuth surface is never stored on the record, and any OAuth agent can forge a `hook-surface:` tag | `identity.py:289-297`; `mcp_tools.py:674-694,894-898`; `authz/hook_principal.py:364-370` | M-D stamps the surface as a server-reserved tag and refuses reserved prefixes on every door |
| X7 | M-D version bumps | Incomplete: decay changes need `RETENTION_POLICY_VERSION` and an ADR-040 amendment; a trust cap couples authority and trust, which ADR-044 keeps separate; a new provenance field is a forward-only `MEMORY_SCHEMA_VERSION` bump that also needs the upcaster target fix | `version.py:17,32-35`; `schema/upcasters.py:28,89,173`; `schema/registry.py:57-71`; ADR-040; ADR-044 | M-D adds no provenance field (tag/metadata instead) and amends ADR-040 and ADR-044 |
| X8 | §3 F9 trust weight at `ranking.py:63` | Weight is at `:61` (`:63` is recency 0.15). `source_trust` is in `memory.write_agent`'s input schema, so any OAuth caller sets it up or down | `mcp_tools.py:157-162,289-291,993`; `ranking.py:61` | Trust cap is a day-1 item (L9-AUTH-001) |
| X9 | §3 F11 "key and bearer patterns" | Only `sk-…` and `Bearer …` are redacted server-side; GitHub and AWS token shapes are refused only by the Cursor-Governance builder, so a direct MCP caller can store them | `admission/normalization.py:76-81`; Cursor-Governance `ops/memory/agent_write.py:89` | Server-side patterns join M-D (`ADMISSION_POLICY_VERSION` bump) |
| X10 | §3 F12 preference "quarantined" | Through the agent contract a preference is **rejected** (no consent); a caller-asserted explicit item is quarantined | `admission/engine.py:46-50,89-137`; `authz/policy.py:21` | Wording only; S4 stands |
| X11 | §4 "`session_continuation` candidate" as a class | It is a governed-candidate type stored as `semantic` (365-day half-life), not a class | `contracts/generated_data.py:39`; `services/generated_data.py:57` | Wording; M-H1 must map typed payloads to their real class (X15) |
| X12 | §4 decision/constraint "never archived" (implied) | Archive already exempts decision, constraint, procedural, identity; only **decay** (120-day default, recency weight 0.15) affects them | `curation/retention.py:30-52`; `ranking.py:63` | M-D adds class half-lives only |
| X13 | M-E acceptance "as-of read before C returns B" | Not expressible: state filters use the current state, so a superseded B is excluded. "Stable key" is undefined | `retrieval/planner.py:113-117`; all store search predicates | M-E defines the key (`decision:<id>`-style tag) and an as-of predicate over `superseded_at` (`postgres_store.py:283`) |
| X14 | M-G "deadline", "section selectors" | No deadline machinery exists; sections are per `memory_class`; dropped counts are a warning string | `retrieval/budget.py:44-110`; `contracts/receipts.py:260-282` | M-G defines sections = memory classes, a cooperative deadline plus a per-query store timeout, and dropped ids per section |
| X15 | M-H typed `decision` payload via governed candidates | Governed-candidate ingest always writes `MemoryClass.SEMANTIC`; the capability manifest already drifted (no `session_continuation`) | `services/generated_data.py:57`; `deployment/generated-data/capability-manifest.yaml` | M-H1 maps `primary_class` to `MemoryClass` and repairs the manifest |
| X16 | M-H LLM proposals "existing provider-port pattern" | Needs a provider credential and egress; the hosted profile declares Postgres as the only external system; ADR-075's five operations are bounded | `.l9/deployment.yaml:57-63`; ADR-075:52-55 | M-H3 runs in nightly maintenance only (after D-MAINT), with an ADR-075 amendment; not hosted |
| X17 | M-B grants "runtime env on the protected host" | OAuth grants are keyed by token subject, not agent; nightly-maintenance grants are a GitHub environment variable listing concrete namespaces; MAINTAIN cannot be granted on the OAuth door without code | `oauth.py:546-602,605-730`; `nightly-maintenance.yml:47,97-102,128-134`; `signed_assertion.py:72-73` | R2 = TAGS needs no new grants; M-B reduces to D-MAINT configuration |
| X18 | R2 "same idempotency key in every namespace" | Store uniqueness is `(tenant_id, namespace, idempotency_key)`, so it works; but the Cursor-Governance builder's default key embeds the namespace (`agent:<namespace>:<digest>`) | `adapters/postgres_store.py:300`; `adapters/sqlite_store.py:246`; Cursor-Governance `AGENT_WRITE_CONTRACT.md:40`, `agent_write.py:291` | Governance slice G-A must pass an explicit namespace-free key `campaign:<id>:<digest>`; memory needs no change |
| X19 | §10 "M-C to M-G land after #201 (cli.py)" | #201 touches only `cmd_client` and the cursor parser; the real hotspots are `services/memory_service.py`, `mcp_tools.py`, `contracts/receipts.py`, `contracts/requests.py`, the three stores | `git diff` of #201 | Lane plan sequences on the real hotspots (section 5) |
| X20 | §10 open work "#199–#202" | Now: #199 #200 #202 merged (`b233780`); open #201, #205 (remote-client OAuth providers), #204 (reader attribution, edits the same `SearchReceipt` hunk as M-C) | GitHub | #204 merges into the M-C read lane |
| X21 | §3 F5 "ADR-0054"; F13 envelope `:44`; F14 `§8.12 :2113-2115` | ADR-0055; `:43`/`:47`; carrier rule is §8.12 item 2 `:2089-2095` and "no shared chain" item 6 `:2120-2122`. Cursor desktop is `local` only when hook credentials do not bind | Cursor-Governance `CANONICAL_LAW.md`, `ops/memory/hook_carrier.py:104-121` | Governance-side citation fixes (section 7) |

## 3. Releases and gates

A slice is usable by agents only when **both** the hosted deployment and the Cursor-Governance consumer pin carry it
(CANONICAL_LAW §8.13/§8.14). The pin bump is one atomic Cursor-Governance PR (lane CG-PIN pattern): `memory-binding.json`,
`memory-canonical-epoch.json`, `pyproject.toml` + `uv.lock` (protected roots), `release_evidence`, the wheel rebuilt
by `memory-cross-repo.yml`, and a dated CANONICAL_LAW §8.x pin section.

| Release | Content | Gate before deploy |
|---|---|---|
| 3.1.0 | last-mile campaign (`memory-last-mile-v1`) | operator RELEASE GO (in force) |
| 3.1.0 + M-0, or 3.1.1 | **M-0 compatibility** (section 4); #205 token providers | M-0 must be in a release that every consumer pins **before** 3.2.0 is deployed. Recommended: fold M-0 into 3.1.0 before the tag (one release cycle saved; decision Q1) |
| 3.2.0 day-1 | M-C1, M-D, #204 reader attribution, G2 identity receipt | consumer pin on a release containing M-0; integration recipe green; RELEASE GO |
| 3.3.0 | M-C2 `list`, M-G hydrate extension, M-E correction, M-H1, M-H2 | same; Governance G-F (brief) consumes M-G |
| 3.4.0 | **GRAPH-ON production activation**: carrier, single production projection, Neo4j reader, continuously supervised worker; native graph capability utilization; M-F governed export; D-MAINT retained operational dependency; M-H3 native-first residual; legacy graph data excluded | Graph-enabled release boots and operates against a real fresh Graphiti/Neo4j substrate; no silent graph-off production fallback; native feature census with disposition and proof; M-F original acceptance; exact consumer compatibility; release admission |
| later | graph edges, presence SDK, restore test (pack "Deferred") | deployment-profile change approved |

Release mechanics are unchanged: `skill/l9-release-publication`, ADR-022 amendments, the admission receipt merged by
the operator, `release-dispatch.yml`, operator approval of `release` and `production`.

Store rules for every slice (rollback must keep working; `.l9/deployment.yaml:84-89` has `automatic_rollback: true`
and no pre-deploy backup): **indexes only** (`CREATE INDEX IF NOT EXISTS` in `initialize()`, ADR-072 precedent);
**no** `_SCHEMA_VERSION` bump (`postgres_store.py:80`, `sqlite_store.py:77`) and **no** `MEMORY_SCHEMA_VERSION`
bump in 3.2.0–3.3.0. Never bump `CONTROL_PLANE_CONTRACT_VERSION` (`remote_client.py:709` requires equality).

## 4. Slices

Each slice: files (line numbers on `b233780`), tests in the existing layout, size, services needed. Store
conformance runs on `STORE_BACKENDS=("memory","sqlite","postgres")` (`tests/conftest.py:37`) with
`L9_MEMORY_TEST_POSTGRES_DSN`.

### M-0 Compatibility (S; unit only) — prerequisite

- `remote_client.py`: `_typed` (`:797-805`) tolerates unknown fields on **responses** only (requests stay strict);
  `search` refuses a response whose `selector_canonicalization` differs from the client's.
- `server.py` / `mcp_tools.py`: `MCPToolApplication.call` refuses unknown arguments against the advertised input
  schema (`_object_schema`, `mcp_tools.py:73-79`), so an older server never silently ignores a selector.
- `contracts/capabilities.py`: add `search_selector_canonicalization` to `ControlPlaneCapabilities` so consumers
  can bind selectors, not only operation names.
- Hunks are disjoint from #205 (`remote_client.py:31,87,355-377,465,946,956` on #203, carried by #205); land after it.
- Tests: `tests/unit/test_remote_client.py` (a response with an extra field parses; mismatched canonicalization is
  refused); a server test that an unknown argument is refused with a typed error; `tests/unit/test_control_plane_transport_parity.py`.
- Acceptance: a 3.1.x client against a server fixture that adds a response field passes; a new client against a
  fixture without a selector fails closed, never returns unfiltered results.

### M-C1 Read selectors (M; Postgres for conformance) — day 1

- Selectors on `search` and `hydrate`: `author` (= `provenance.source_agent_id`, exact), `recorded_after`
  (exclusive), `idempotency_key` (exact). Bump `SEARCH_SELECTOR_CANONICALIZATION` to v2 (`contracts/requests.py:162`);
  extend `selector_identity` (`:88-158`).
- Files: `contracts/requests.py`; `contracts/receipts.py:207-257` (echo selectors on `SearchReceipt`; same hunk as
  #204, which merges into this lane); `ports/record_store.py:139-176`; `adapters/in_memory_store.py:276-315`,
  `adapters/sqlite_store.py:808-863`, `adapters/postgres_store.py:971-1018` (after the X5 refactor);
  `retrieval/planner.py:91-143` (projection-hit path applies every selector) and `:299-310` (selector-only matches
  exempt from the relevance cut, as tags are); `services/memory_service.py:1311-1340`; `mcp_tools.py:311-338,1017-1032`;
  `cli.py:281-307,1432-1445,1166-1187`; `remote_client.py:850-869`.
- Indexes (index-only DDL): Postgres `((provenance_json::jsonb->>'source_agent_id'))` and
  `(tenant_id, namespace, recorded_at)`; SQLite `json_extract` equivalents. The idempotency lookup already has a
  unique index (`postgres_store.py:300`).
- Quarantined records stay admin-only (as `get`, `memory_service.py:1282`).
- Tests: `tests/conformance/test_store_contract.py` (identical id sets and `truncated` on all three stores for
  author + recorded_after; window cut over selector matches); `tests/unit/test_search_request_identity.py` (v2,
  digest differs per selector; tripwire `:96-102,195`); `tests/regression/test_l2_r_search_identity_and_budget.py`;
  `tests/unit/test_retrieval_projection_hydration.py`; `tests/unit/test_cli_parser.py`;
  `tests/unit/test_remote_client.py`; new `tests/security/test_search_selector_isolation.py` (no tenant crossing;
  quarantined needs admin); `tests/integration/test_remote_consumer_postgres.py`.

### M-C2 `list` (M; Postgres) — 3.3.0

- New read operation enumerating records of one or more namespaces by `recorded_at, record_id` keyset cursor, with
  the M-C1 selectors and tag filters; no query, no ranking. CLI (`l9-memory list`) and MCP (`memory.list`).
- Registered in `CLI_OPERATION_COMMANDS` and `MCP_OPERATION_TOOLS`, **not** in `LIFECYCLE_OPERATIONS`
  (`contracts/capabilities.py:38-105`; the `resolve` precedent), so a newer client never refuses an older server.
  Hook principals do not get it (`authz/hook_principal.py:59-69` unchanged).
- Tests: conformance (cursor stability under concurrent inserts, identical pages on three stores); security
  (tenant isolation, quarantine admin-only); parity.

### M-D Provenance and trust (M; unit + one OAuth integration) — day 1

Requires decision Q2 (trust semantics) and amendments to ADR-044 (trust per door) and ADR-040 (class half-lives).

- **Trust cap per door**, applied in `_admit_once` (`services/memory_service.py:476-582`), keyed on
  `principal.auth_method` / `principal_type`; covers the server-built values at `:1178,1795`. A caller may lower
  `source_trust`, never raise it above its door's cap; a clamp adds a receipt warning.
- **Surface stamp**: the server writes `surface:<surface_ref>` (OAuth binding, `oauth.py:833`) and keeps
  `hook-surface:<s>` for hooks, as server-reserved tags. `_write_tags` (`mcp_tools.py:687-694`) refuses the
  reserved prefixes `surface:`, `hook-surface:` and `actor:` from callers on every door. No provenance field, no
  schema bump.
- **Decay**: `curation/retention.py:31-37` gains half-lives for `decision` and `constraint` (recommended 730 days);
  bump `RETENTION_POLICY_VERSION`.
- **Server-side secrets**: `admission/normalization.py:76-81` adds GitHub (`gh[pousr]_…`, `github_pat_…`), AWS
  access-key and Slack/JWT-shaped tokens to redaction; bump `ADMISSION_POLICY_VERSION` (`version.py:32`).
- Tests: `tests/unit/test_write_agent_mcp.py` and `tests/unit/test_oauth_actor_path.py` (OAuth `source_trust=1.0`
  stored at the cap with a warning); `tests/unit/test_hook_principal.py`; `tests/unit/test_hosted_identity_coordinates.py`
  (stored surface tag equals the binding; a forged `hook-surface:`/`surface:` tag is refused);
  `tests/unit/test_normalization.py`, `tests/unit/test_secret_disclosure.py`;
  `tests/integration/test_remote_mcp_oauth.py` (seeded GitHub token stored redacted on the OAuth and hook doors);
  `tests/regression/test_l1_adm_admission_engine.py:139` (policy version).

### #204 reader attribution and G2 identity receipt — day 1

- #204 (reader principal `agent_id`/surface on read receipts plus a structured access-log line) edits the same
  `SearchReceipt` construction as M-C1: it lands **inside** the M-C1 lane, after M-0.
- G2 (identity authority revision bound from an operator-pinned, digest-bound receipt; ADR-083 amendment) touches
  `server.py` only; independent of M slices.

### M-G Hydrate extension (M) — 3.3.0, after M-C1

- `HydrationRequest` (`contracts/requests.py:172-200`) gains `recorded_after` (from M-C1), `sections` (a subset of
  memory classes), and `deadline_ms`. Response sections are per memory class, each with returned ids, dropped ids
  and per-record attribution (author, `recorded_at`, effective trust) — the M-D attribution item lives here.
- Deadline: a cooperative check in `retrieval/planner.py` plus a per-query store timeout (Postgres
  `SET LOCAL statement_timeout`; SQLite progress handler). On expiry the result is `DEFERRED` with what was served,
  never an empty success (L9-UNKNOWN-001).
- Files: `services/memory_service.py:1326-1340`; `retrieval/budget.py:44-110`; `contracts/receipts.py:260-282`;
  `mcp_tools.py:340-365,1034-1049`; `cli.py:310-333,1447-1456,1190-1208`; `remote_client.py:871-887`.
- Tests: `tests/regression/test_l2_r_hydration_truncation_warning.py` (dropped ids per section); new
  `tests/unit/test_hydrate_deadline.py` (slow fake store → `DEFERRED` inside the deadline); parity; remote client.

### M-E Correction under R3 = AUTHORITY (L; Postgres) — 3.3.0, after M-C1

- **Correction record**: an agent writes a record with `references` naming the corrected record id and the tag
  `corrects:<record_id>`; no new right on any door (ADR-007 unchanged; F06 holds).
- **Read ranking**: a record referenced by an active correction in the same namespace is `superseded-pending`;
  search and hydrate rank the correction above it and mark the pending one. Reverse lookup via an index on
  references (Postgres GIN on `references_json::jsonb`; SQLite `json_each`), index-only.
- **Current view**: the head of a chain for a stable key, defined as a `decision:<id>` / `constraint:<id>` tag:
  the newest active record carrying the key that is not referenced by an active correction.
- **As-of read**: selector `as_of` that evaluates state at a time from `recorded_at` and `superseded_at`
  (`postgres_store.py:283`) instead of the current state; makes "before C returns B" expressible.
- **Retirement** stays with deterministic maintenance (`nightly-maintenance` principal, MAINTAIN). It is correct
  without it (ranking), and becomes effective when D-MAINT runs.
- Tests: conformance (head lookup, superseded-pending ranking and as-of agree on three stores);
  `tests/integration/test_retention_lineage_phase_lock.py`; `tests/regression/test_l1_svc_admission_findings.py`
  (F06 still holds for WRITE-only principals and hooks); `tests/unit/test_maintenance_authority.py`.

### M-H Shapes and hints — split

- **H1 typed payloads (S, 3.3.0)**: map governed-candidate `primary_class` to `MemoryClass` instead of forcing
  `SEMANTIC` (`services/generated_data.py:57`); `contracts/generated_data.py:27-41`; repair
  `deployment/generated-data/capability-manifest.yaml` (add `session_continuation`).
  Tests: `tests/deployment/generated_data/test_capability_manifest.py`, a round trip per class.
- **H2 same-digest hint (S, 3.3.0)**: find-by-digest on `idx_records_digest` (`postgres_store.py:305`); returned as a
  `WriteReceipt.warnings` string only (no field; ADR-071:90 advisory). Test: admission status never changes
  (`tests/integration/test_idempotency_race_and_drift.py`).
- **H3 proposals (L, 3.4.0)**: provider port (`ports/synthesis.py`, ADR-045/052); proposals as maintenance records
  without content (ADR-075:52-55, amendment required); runs in nightly maintenance only, after D-MAINT.

### M-F Export (M, 3.4.0)

- Digest-bound bundle of a selection as of a time, sealed with `integrity/checkpoint.py` (ADR-053); excludes
  quarantined, deleted, deletion-pending and consent-bound records. Door: CLI with operator credentials and the
  OAuth MCP door for the caller's own read grants. Depends on M-C2 and M-E (`as_of`).
- Tests: new `tests/unit/test_export_bundle.py`, `tests/integration/test_export_postgres.py`,
  `tests/security/test_export_tenant_isolation.py`. The pack's "restore test fails on an empty table" stays deferred
  with the protected deploy files.

### GRAPH-ON production activation (L; 3.4.0) — mandatory gate

Operator amendment 2026-12-02 (`Memory_v3.4.0_Release_Spec_Manus_Rev2`): v3.4.0 enables Graphiti projection and
Neo4j graph intelligence in the production configuration by default. This is a release obligation, not optional
support, a documentation-only change, a flag left off, or future work. The raw provider must not become a second
canonical Memory system.

- **Carrier/profile delta**: `Dockerfile:100-107` currently refuses every non-off projection and graph backend;
  `.l9/deployment.yaml:60-62` pins them off. Include the existing `graph-intelligence` extra, package or bind the
  selected versioned projection manifest read-only, and allow exactly the admitted graph-enabled production
  configuration (manifest runtime, one active Graphiti target, Neo4j reader). Preserve PostgreSQL, the OAuth-only
  door, non-root and read-only root filesystem, no silent local fallback and the unrelated C1 services. Do not
  simply delete guards: the admitted graph-enabled configuration is the only accepted one, and a missing or wrong
  binding fails closed. Protected Dockerfile/profile changes and the l9-deploy transport go through the operator.
- **Manifest**: `config/projections/facts-v8.yaml` carries a Zep `shadow` provider, so activating it unchanged is
  incorrect. Use the lawful manifest owner/versioning procedure to establish exactly one active Graphiti target and
  Zep disabled; do not silently mutate a persisted target identity. Manifest mode requires scalar projection
  backend `none` plus an explicitly configured manifest; health must distinguish this from graph-off mode.
- **Projection and worker**: reuse `adapters/factory.py`, `GraphitiProjection`, `HttpMcpTransport`, the ADR-084
  projection runtime/compiler/renderer and `services/outbox_worker.py`. Same store/target/config as the server,
  continuous supervision, retry/lease handling, restart safety, bounded queue and monitoring. A queued provider
  acknowledgement is not confirmed ingestion. Verify no prior links or pending target obligations before fresh
  activation; the last live census reported zero in both tables. Rollback to a graph-off carrier must not strand
  pending delivery or verified erasure obligations.
- **Native capabilities**: bind `Neo4jGraphIntelligence` to the same scoped database through `GraphScopeKey` v1,
  tenant+namespace isolation and canonical record provenance. All nine mature operations must work under existing
  policy: entity search, semantic/fact search, traversal, neighborhood, paths, centrality (PageRank/degree/
  betweenness), community (Louvain/Leiden), structural embedding and structural similarity. Link prediction stays
  inside its existing explicit flag and alpha ceiling. `memory.graph.capabilities` reports actual availability
  with reasons.
- **Native census and qualification**: inventory the pinned Graphiti core and the actual MCP server, classifying
  core-supported, advertised, implemented, configured, qualified and exposed through governed L9. Prove entity/fact
  extraction, resolution/deduplication, temporal invalidation and evidence-linked hybrid retrieval through the real
  HTTP server with DeepSeek deep/small roles (defaults `deepseek-v4-pro`/`deepseek-flash`), OpenAI
  `text-embedding-3-large` at 3072 dimensions (cosine) and the qualified reranker; no silent fallback. Evaluate
  native saga summarization, communities, custom ontology, episode-to-entity lookup and triplets; enable safe
  applicable features by default, record reasons for absent, redundant, unsafe, unsupported or expensive ones, and
  never expose `clear_graph`, `delete_entity_edge`, unscoped writes or provider credentials.
- **Evidence and exclusions**: the Cursor substrate handoff (versions, digests, GDS inventory, network, secret
  references, empty-state proof) is consumed through the CTO; Manus returns the Graphiti image/core, effective
  model roles and dimension, MCP tool inventory and live functional proof. Legacy graph data is excluded: no
  migration, restore, import, re-embedding or old-volume destruction. Canonical PostgreSQL is untouched. If actual
  current canonical projection links exist, reconcile those actual obligations before activation.

## 5. Lane plan (after GO: 9 coding agents + 1 auditor)

Hotspot files are owned by one lane at a time; others stack.

| Lane | Release | Paths (owner) | Starts after |
|---|---|---|---|
| L1 M-0 | 3.1.0 or 3.1.1 | `remote_client.py` (compat hunks), `mcp_tools.py` call guard, `contracts/capabilities.py` | #205 merged |
| L2 M-C1 + #204 | 3.2.0 | `contracts/requests.py`, `contracts/receipts.py`, stores, `ports/record_store.py`, `retrieval/planner.py`, `memory_service.py` search/hydrate hunks, `mcp_tools.py` search hunks, `cli.py` search hunks | L1 |
| L3 X5 Postgres predicate refactor | 3.2.0 | `adapters/postgres_store.py:85-105,971-1018` | now; L2 stacks on it |
| L4 M-D trust + tags | 3.2.0 | `memory_service.py:_admit_once`, `mcp_tools.py` write hunks, `identity.py`, ADR-044 amendment | Q2 answered |
| L5 M-D decay + secrets | 3.2.0 | `curation/retention.py`, `admission/normalization.py`, `version.py` policy constants, ADR-040 amendment | now |
| L6 G2 identity receipt | 3.2.0 | `server.py`, ADR-083 amendment | now |
| L7 M-G | 3.3.0 | `HydrationRequest`, `retrieval/budget.py`, hydrate hunks | L2 merged |
| L8 M-E | 3.3.0 | references index, as-of predicate, correction ranking | L2 merged |
| L9 M-C2 `list` + M-H1/H2 | 3.3.0 | `list` operation; `generated_data*`; digest hint | L2 merged |
| Auditor | all | read-only: audits each lane diff against this spec and the contracts before ready-to-merge; reports to the repo CTO | — |
| L10 GRAPH-ON carrier + profile | 3.4.0 | `Dockerfile:100-107`, `.l9/deployment.yaml:60-62`, versioned projection manifest, ADR-084/092 carriers | protected-file approval (operator/CTO) |
| L11 GRAPH-ON projection + worker | 3.4.0 | `adapters/factory.py`, projection runtime/compiler/renderer, `services/outbox_worker.py` | L10 contract; live binding after substrate handoff |
| L12 GRAPH-ON native capabilities | 3.4.0 | `graph/service.py`, graph-intelligence query policy, `contracts/capabilities.py` | L11; live binding after substrate handoff |
| L13 GRAPH-ON qualification + security | 3.4.0 | `tests/graph-intelligence/*`, `tools/assurance/*` | L11, L12 |
| L14 M-F export | 3.4.0 | export slice (section 4) | independent; parallel |
| L15 M-H3 native-first residual | 3.4.0 | `ports/synthesis.py`, maintenance path (ADR-075) | D-MAINT actual status |

L1, L3, L5, L6 start on GO; L4 starts on Q2. 3.2.0 = L1–L6. The auditor is a coding-agent session that never
publishes.

L10–L13 are the GRAPH-ON chain for 3.4.0. Manus does not provision Neo4j or edit Cursor-owned database
configuration; the fresh Neo4j/GDS substrate is a Cursor deliverable handed over through the CTO. Source-owned lanes
(L10–L13 carriers, manifest, worker, capabilities, qualification) proceed in parallel against the selected
versions; the actual live binding waits for the forwarded substrate handoff. L14 (M-F) and L15 (M-H3 assessment)
keep their original dependency edges and do not block initial graph activation.

## 6. Track D-MAINT (deployment; protected files; not this repository)

D-MAINT remains the retained operational dependency for deterministic retirement (R3), hook-capsule retirement
(ADR-007:147-154) and M-H3, independent of initial graph activation. The self-hosted-runner variant (Q3 option b)
was delivered on 2026-12-02: `nightly-maintenance.yml` v2.4.0 runs on the repository-scoped C1 runner `c1`
(label `l9-memory`) and executes `l9-memory maintain --all-granted` inside `l9-graphiti-memory-app-1`, so no
PostgreSQL port is opened and no second scheduler exists (memory #244, #245; l9-deploy #98, #99). Dry-run evidence:
the schedule gate passes; the container step is refused by the deployed image, which predates v3.2.0 and does not
accept `--all-granted`. Full D-MAINT proof therefore waits for the next C1 deploy (v3.4.0, D29 single deploy);
until then reads stay correct under R3 ranking and retirement does not run. Operator instruction 2026-12-02:
do not run the nightly workflow manually.

## 7. Corrections for the Governance slices (owner: Governance CTO; sent as CTO NOTICE)

1. **G-D brief transport**: the hook lane's M2M token is out of quota for the month and the law caches it
   in-process only (§8.12 item 3); a SessionStart read costs at least one token per session start, resume, clear
   and compact, per agent. Use the user-delegated OAuth agent lane instead: Claude through the account connector
   (model-mediated) or a host token with `l9-memory --remote-url` (#205); Cursor through its native PKCE entry
   (#201). G-E's law change must permit that path. A G-D hook read additionally needs an operator edit of
   `L9_MEMORY_HOOK_PRINCIPALS_JSON` (hydrate/search + `read_namespaces`) and an amendment of #1287's lazy-issuance
   rule.
2. **G-A**: an explicit namespace-free key `campaign:<id>:<digest>` for cross-repository facts (X18); the 80-character
   limit is `agent_write.py:91`, the 12-tag limit `:95`.
3. **G-C**: hook-lane event writers are batched by #1287 (RELAYED until flushed); P1 "100% of merges" contradicts
   fail-open: restate as "≥ 95% of merges in the pilot have a committed lane event; RELAYED and lost counted".
4. **G-F**: consume M-G (3.3.0); both hosts compare the brief by section digest at an `as_of` time.
5. **G-G**: resolve CANONICAL_LAW §8.12 item 6 ("supersedes the other's", `:2120-2122`) against ADR-007:147-154
   (hooks never supersede) before retiring hand-off files; with R3, continuation capsules are corrected by reference,
   not superseded by hooks.
6. **G-I** moves to P1 (P1's "7 of 10" depends on it); name the grader: a script comparing answers to expected
   git/GitHub-bound values.
7. **Pin**: every M release reaches agents only through an atomic CG-PIN PR (section 3); no other lane edits the pin
   files.
8. **Citations**: F5 → ADR-0055; F13 → envelopes `:43`/`:47`, and the Cursor read envelope serves the opt-in
   subagentStart prefetch, not sessionStart; F14 → §8.12 items 2 and 6; `MODE.yaml` →
   `governance/cto-mode/MODE.yaml`; `session_debt.py` → `ops/autonomy/session_debt.py:518`; second hand-off schema
   `ops/memory/governance_handoff.py`.

## 8. Exit criteria (measurable)

| Phase | Criterion | Measured by |
|---|---|---|
| 3.2.0 | an agent's write from Claude is found from Cursor by `author` + `recorded_after`, and the reverse; trust above cap is clamped; a forged `surface:` tag is refused; the read receipt names the reader | `tests/integration/test_remote_mcp_oauth.py` extended; live proof on C1 with two clients after deploy |
| 3.2.0 | a campaign fact written to two repository namespaces with one key is returned by one tagged cross-namespace search | live proof script under `tools/assurance/` |
| 3.3.0 | after A→B (B corrects A), search ranks B above A and marks A superseded-pending; `as_of` before B returns A; the current view returns B | conformance on three stores |
| 3.3.0 | hydrate with `deadline_ms` returns `DEFERRED` inside the deadline against a slow store, never an empty success | `tests/unit/test_hydrate_deadline.py` |
| 3.3.0 | `list` pages identically on three stores under concurrent inserts | conformance |
| each release | integration recipe (PostgreSQL 16 + Redis, full suite) 0 failed, 0 PostgreSQL skips; rollback of the hosted deploy to the previous release starts cleanly on the new store | integration receipt; a downgrade test against a store initialized by the new release |
| 3.4.0 G34-01 | Production-profile carrier starts with the selected Graphiti and Neo4j, graph driver present, one active target, Zep disabled; a missing or wrong binding cannot silently serve as graph-enabled success; canonical OAuth and PostgreSQL guards preserved | carrier boot test + deployment profile |
| 3.4.0 G34-02 | Cursor substrate handoff consumed and Manus exercises the actual pinned Graphiti HTTP server and fresh Neo4j/GDS; same database identity; effective provider roles and dimensions match the manifest; native supported core capabilities proven; real schema fingerprint and scope evidence | live substrate + provider proof |
| 3.4.0 G34-03 | Two tenants sharing a namespace cannot retrieve each other's graph; foreign entity/record and unauthorized provider-result negatives are refused; all graph observations are evidence-bound and advisory | security tests + live negative cases |
| 3.4.0 G34-04 | An eligible canonical new write reaches the actual Graphiti episode through the continuous outbox; queued-but-unconfirmed is not success; link identity/provenance correct; restart and transient failure recover without duplicate records or false delivery | worker integration + restart test |
| 3.4.0 G34-05 | Native entity/fact retrieval plus all mature graph operations return bounded canonical support; GDS stream and cleanup leave zero leaked catalog graphs; unavailable/alpha capabilities reported honestly | graph operation suite + catalog check |
| 3.4.0 G34-06 | Correction, retirement/withdrawal, verified erasure and retry/pending cases maintain canonical truth; graph deletion is not claimed before every known copy is confirmed gone; no raw provider bypass | lifecycle tests |
| 3.4.0 G34-07 | Fresh graph contains no legacy imported episodes; canonical PostgreSQL and all prior Memory contract behavior are preserved; no old graph migration, restore or re-embedding run | empty-state + regression evidence |
| 3.4.0 G34-08 | Actual memory and graph readiness, capability report, outbox lag/dead-letter and worker status, provider errors and bounded resource/cost evidence; partial/degraded is distinguished from full graph-ready; no unintended model or Zep calls | live status + cost evidence |
| 3.4.0 G34-09 | Existing release/full integration (PG16 + Redis, no failed or PostgreSQL-skipped tests where required), downgrade/rollback obligations on the canonical store including projection lifecycle compatibility, required consumer pin/proof and five-actor/live 3.3 proofs preserved; final graph-enabled deployment through D29 admission and protected approvals; old graph restoration not a prerequisite | release receipt + deploy record |
| 3.4.0 G34-10 | M-F original tests pass; D-MAINT/M-H3 actual statuses and explicit residual disposition documented; every relevant native feature classified and the graph scope amendment reflected in canonical campaign docs | M-F suite + campaign record |

## 9. Decisions for the operator

| Id | Question | Options (recommended first) |
|---|---|---|
| Q1 | Where M-0 ships | (a) fold M-0 into 3.1.0 before the tag: S-size, one file plus a guard, saves a whole release-and-pin cycle; (b) ship 3.1.0 as is and M-0 as 3.1.1 |
| Q2 | Trust semantics (pack M-A) | (a) per-door cap, caller may lower but never raise: operator CLI and maintenance 1.0, signed agent 0.8, OAuth agent 0.8, hook 0.6 (ADR-044 amendment); (b) trust fully server-derived, caller field ignored; (c) leave caller-set (violates L9-AUTH-001) |
| Q3 | D-MAINT owner and form | (a) a maintenance job on C1 inside `l9-runtime`, owned by the l9-deploy owner, operator-approved; (b) a self-hosted runner on C1 for the existing workflow; (c) defer: corrections rely on ranking only, capsules keep accumulating |

## 10. Deferred work (DEFER33, 2026-12-02)

DEFER33 halted 3.3.0 and later work on 2026-12-02. It was superseded the same day: the operator directed the 3.3.0
build ("Yes build 3.3"), and 3.3.0 shipped (M-C2 #230, M-G #219, M-E #231, SECRET-PII #232). The deferred-lane
history, fixed compatibility rules, resume steps and campaign decision log remain in
[HANDOFF_3.3.0_DEFERRED.md](HANDOFF_3.3.0_DEFERRED.md) as a historical record.

GRAPH-ON is no longer design-only deferred work. The 2026-12-02 v3.4.0 release specification amendment makes it a
mandatory release gate: a graph-enabled production carrier, one active Graphiti projection, a continuously
supervised outbox worker, a bounded Neo4j reader over the fresh Cursor-owned substrate, and a native graph
capability census with disposition and proof. M-F export is retained, D-MAINT remains the operational dependency,
and M-H3 is revised to a native-first residual. The legacy graph is excluded. The parent design pack remains the
design of record.

All work stopped on 2026-12-02 at the operator's instruction. The campaign state at the stop, the remaining path to
3.2.0, the C1 deploy and the cross-agent proof, and every PR head are in
[MASTER_END_SESSION_BRIEF.md](MASTER_END_SESSION_BRIEF.md).
