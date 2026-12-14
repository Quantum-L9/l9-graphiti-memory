# l9-graphite-memory 3.4.9 — release notes (candidate)

Campaign mem-conv-12-10, lane MEM-REL-PREP-349 (`../lanes/MEM-REL-PREP-349.md`). This is preparation, not admission:
nothing is tagged, published or deployed here. The admission receipt `docs/receipts/l9-memory-release-3.4.9.md`
follows this PR's merge and the operator-approved protected carriers (`CARRIER_EDITS.md`). The draft is
`DRAFT-RECEIPT.md`. The deploy order is in `DEPLOY.md`.

**Range.** `git log --first-parent v3.4.8..origin/main`, fetched fresh on 2026-12-12. `v3.4.8` peels to the 3.4.8
admitted commit `493cd290`. The range was cut at `b3212302` (17 commits). Four documentation PRs merged after the cut,
and `origin/main` was merged into this branch, so the range now ends at `d284586a`: 21 commits, every one listed
below. Anything merged after `d284586a` must be added here before the receipt is filled. #357 merged after it
(`112e8a53`) and is added at the top of the table.

| Commit | PR | Subject |
|---|---|---|
| `112e8a53` | #357 | fix(mcp): publish MemoryReuseEvent schema on memory.record_reuse |
| `d284586a` | #348 | docs(evidence): HOOK-QUAL-348 hook-lane write qualification against hosted 3.4.8 |
| `97b481b7` | #346 | docs(campaign): combined-main convergence evidence at 13973625 (MEM-CONV-VALIDATE) |
| `d9472223` | #342 | docs(evidence): lifecycle witness against hosted Memory 3.4.8 (MEM-LIFECYCLE-WITNESS) |
| `8f0714d9` | #351 | docs(roadmap): Memory CTO end-session briefs, mem-conv-12-10 update (2026-12-12) |
| `b3212302` | #349 | test(integration): build schema-bound DSNs with schema_bound_dsn, not string append (MEM-TEST-DSN-FORM) |
| `13973625` | #339 | feat(config): PostgreSQL connect, lock and search bounds are settings (MEM-PG-SETTINGS) |
| `93108776` | #344 | fix(release,store): idempotent publish against receipt digests and a finite startup-lock wait (MEM-CONV-335) |
| `ab9da56f` | #335 | Merge: carried fixes from the #330 and #329 audits (MEM-FIX-CARRY) |
| `025156f7` | #341 | fix(memory): forward repository selectors remotely, rebind corrections in the org namespace, honour local --repository |
| `27b08dbe` | #337 | fix(store): trigram index serves the lexical pre-filter where pg_trgm exists (MEM-PRETRIGRAM) |
| `532efff0` | #336 | docs(adr): mark the ADR-039 MEM-I9 amendment Accepted and index ADR-111 as Accepted |
| `75e18e16` | #338 | docs(adr-111): record acceptance (#332, squash 28e89954) |
| `07636887` | #334 | chore(memory): project canonical L9 repository corpus |
| `f1a2fb8a` | #340 | docs(campaign): register the mem-conv-12-10 auditor in cto-grants.json |
| `28e89954` | #332 | feat(memory): one organization namespace quantum-l9 with required provenance.repository (ADR-111) |
| `36dad6dd` | #331 | fix(server): bound every wait on the authenticated MCP path (MEM-HANG) |
| `325b6903` | #330 | fix(store): bound PostgreSQL connect, lock and search-read waits (MEM-PG-PREFILTER) |
| `84f5251f` | #329 | feat(release): merged receipt starts the release and the container release (MEM-AUTO-RELEASE) |
| `07e93608` | #328 | docs(adr): record ADR-109 as Accepted (Option A) |
| `d20f8384` | #325 | fix(retrieval): lexical pre-filter in the store search window (MEM-WINDOW-LEXICAL) |
| `8be39f90` | #326 | release(3.4.8): admission receipt |

#347 (the ADR-111 CHANGELOG entries) is still open; this PR merges its branch, so its text lands with this PR.

## What changes on deploy

### 1. Hang bounds (#331) — the fix for the 3.4.8 MCP pool exhaustion

On 2026-12-12 the hosted 3.4.8 MCP stopped answering authenticated calls twice, as 3.4.7 did on 2026-12-11. The
unauthenticated `/mcp` probe and `readyz` stayed fast while every tool call hung until the connector gave up. Each
item below removes one unbounded wait that is consistent with that evidence. No C1 logs exist for the window, so the
root cause is not proven (`../lanes/MEM-HANG.md`, incident mapping).

| Bound | Setting (default) | On expiry |
|---|---|---|
| Every MCP tool call | `L9_MEMORY_TOOL_TIMEOUT_SECONDS` (25 s, below the remote client's 30 s) | JSON-RPC `-32603`, `data.type = ToolTimeoutError`, outcome-unknown message |
| `initialize`, `tools/list`, `ping` | none needed | answered on the event loop, so the handshake works while every tool worker is busy |
| `memory.search` / `memory.hydrate` with no caller deadline | `L9_MEMORY_DEFAULT_READ_DEADLINE_MS` (20 000) | each store query bounded by the time left |
| Graphiti projection search, tool listing and handshake | `L9_MEMORY_PROJECTION_SEARCH_TIMEOUT_SECONDS` (5 s) | the search degrades: canonical results return and the projection strategy is reported failed |
| JWKS fetch backoff | — | the backoff is stamped after a failed fetch, so queued callers stop re-reading an unreachable issuer |

Each tool call also logs one INFO line `mcp tool call` with `tool`, `principal_type`, `status` and `duration_ms`. It
carries no arguments, results, identities or credentials.

### 2. PostgreSQL bounds and settings (#330, #335, #344, #339)

| Wait | Setting (default, range) |
|---|---|
| libpq connect | `L9_MEMORY_POSTGRES_CONNECT_TIMEOUT_S` (10, 1–300) |
| Lock wait, every session | `L9_MEMORY_POSTGRES_LOCK_TIMEOUT_MS` (10 000, 100–600 000) |
| Search-window read | `L9_MEMORY_POSTGRES_SEARCH_STATEMENT_TIMEOUT_MS` (10 000, 1 000–600 000), never above the session `statement_timeout` |
| Each startup advisory-lock wait | `L9_MEMORY_POSTGRES_STARTUP_LOCK_TIMEOUT_MS` (600 000, 1 000–3 600 000) |

- A search cancelled by its bound returns a `FAILED` receipt naming the store and the `lexical-ranking` failure. It no
  longer waits out the 30 s session timeout.
- Schema initialization waits for a concurrent initializer's schema-init and schema-9 backfill locks instead of
  failing startup at the session bounds.
- Those two waits are finite: a lock holder that never releases fails startup with `StoreError` after 10 minutes.
  Nothing outside the process restarts a stalled initializer. The image healthcheck only marks the container
  unhealthy, and the restart policy acts on exit.
- Every setting is optional. An unset deployment gets the store defaults. Zero, a value out of range or a
  non-integer fails startup with `ConfigurationError`.

### 3. Lexical pre-filter and trigram index (#325, #337)

- The store's search window applies a lexical pre-filter before it cuts the `limit * 20` candidate window. A
  lexically exact older record is no longer pushed out by newer records that share no query term.
- The pre-filter is `LIKE ANY` over escaped `%term%` patterns, with a separate arm for the two single-character
  Unicode-fold needles (`İ`, `K`).
- **Inert until `CREATE EXTENSION pg_trgm`.** Initialization creates `idx_records_content_trgm`,
  `idx_records_assertion_trgm` and the partial `idx_records_prefilter_fold` only when the database already has
  `pg_trgm`. It never installs the extension.
- The index build runs under a savepoint, so a failed build leaves startup and results unchanged. Without
  `pg_trgm` the read is unindexed and keeps its statement-timeout bound.

### 4. Release idempotency (#329, #335, #344)

- Merging an admission receipt on the default branch starts `release.yml`, and the container release follows
  automatically. `workflow_dispatch` stays for recovery. The merged receipt is still the admission (ADR-094).
- `publish.yml` runs one publish per tag at a time, and each `release.yml` stage after `resolve` is serialized per
  version.
- Publication is idempotent against the receipt digests:
  - a PyPI file that is not admitted, or has another sha256, refuses before any upload;
  - the upload ships the validated `dist/` with `skip-existing`, so a repeated release is a no-op success and an
    interrupted publish resumes;
  - the plan treats a partial upload as `publish` and refuses PyPI state for a version without its tag.
- The GitHub Release is create-or-verify, and the tag is never moved.

## ADR-111 behaviour change (#332, #341)

**Writes require `repository`.** `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close`
refuse a call without `repository` (owner/name). The error is `<tool> requires repository (owner/name, for example
Quantum-L9/l9-graphiti-memory)` (`src/l9_graphite_memory/mcp_tools.py` `_required_repository`). The value is stored as
`provenance.repository`; a governed candidate stores its `source.repository` there. `l9-memory write` and `close`,
remote and local, send it from `--repository`. Remotely, a missing flag falls back to the corpus member of the
resolved namespace.

**Reads filter and report.** Search and hydrate name no namespace by default and then cover `quantum-l9`. A
multi-namespace read searches the authorized subset and reports the rest in `namespaces_refused` instead of failing
whole. A read of the org namespace also reads, through the legacy alias, the per-repository namespaces the caller may
read. `l9.constellation/*` stays separate. There is a new `repository` selector and a `prefer_repository` ranking boost
(0.05), forwarded by the remote client too. Search selectors move to v4 and ranking to `memory-ranking/v3`.

**`quantum-l9` is live only once the grant values are applied.** ADR-111 § Grants (lines 166–209 at `b3212302`)
gives the final `L9_MEMORY_OAUTH_GRANTS_JSON` and `L9_MEMORY_HOOK_PRINCIPALS_JSON` values. Until they are applied,
`@l9-repositories` keeps loading as ADR-107 defines and grants nothing on `quantum-l9`. Agents keep writing their
per-repository namespaces, now with `repository`.

**Migration is separate and optional.** `tools/migrate_org_namespace.py` copies legacy records into `quantum-l9` on
the operator MAINTAIN path. It is a dry run by default and idempotent. Corrections are rebound to their original's
copy, and one with no copied original is `unresolved_dependency`. It exits 0 only when complete. Legacy records are
never retired or changed by it.

## Compatibility and breaking changes

| Change | Who is affected | Breaking? | What to do |
|---|---|---|---|
| Writes and close require `repository` | Any MCP client or hook that calls `write_agent`, `write_governed`, `ingest` or `close` without it | **Yes** | Clients must send `repository` before 3.4.9 is deployed. Cursor-Governance's hooks do so from CG-ORG-NS (CG#2059), which is why DEPLOY.md step 3 precedes the deploy. `l9-memory` 3.4.9 sends it from `--repository`. |
| Default read namespace is `quantum-l9` | Readers that name no namespace | Behavioural | Until the ADR-111 grants are applied, a read of `quantum-l9` returns what the legacy alias authorizes. After the grants, it covers the org namespace plus the legacy alias. |
| Multi-namespace reads report `namespaces_refused` | Readers naming several namespaces | No (previously a whole-read failure) | Read the new field; a partial result is no longer an error. |
| Search selectors v4, ranking `memory-ranking/v3` | Consumers that pin the ranking version string | Additive for selectors | v4 applies only to a request using `repository` or `prefer_repository`; any other request is identified and answered under its earlier canonicalization unchanged (`contracts/requests.py` `selector_canonicalization`). Receipts now report `memory-ranking/v3`. |
| Tool calls time out at 25 s with `ToolTimeoutError` | Clients that waited longer than 25 s on a slow call | Behavioural | The outcome of a timed-out write is unknown; retry with the same idempotency key. |
| New `L9_MEMORY_*` timeout settings | Operators | No | All optional; defaults equal the previous constructor defaults. Out-of-range values fail startup. |
| Trigram index | Databases with `pg_trgm` installed | No | Created at startup under a savepoint; a failed build changes nothing. |
| Release workflow triggers on a merged receipt | Release operators | Process | A file under `docs/receipts/` starts a release when merged. Draft receipts live under `docs/campaigns/`. |

`MEMORY_SCHEMA_VERSION` stays `2.2.0`, `memory-control-plane/v1` and `memory-admission/v4` are unchanged, and no stored
record is rewritten. The hosted store needs no migration to run 3.4.9.
