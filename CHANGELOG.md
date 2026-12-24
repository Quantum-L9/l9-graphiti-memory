# Changelog

Releases of the `l9-graphite-memory` package. One dated section per tagged release, newest first.
Admission receipts are under `docs/receipts/`; `CHANGE_SUMMARY.md` carries the long-form entries.

## 3.4.13 - 2026-12-24

Search by meaning comes back on the rebuilt server. The deployment contract runs the Graphiti MCP server beside
Memory, and the embedding model it uses. The package differs from 3.4.12 only in its version; the image also carries
the changed projection manifest.

- The contract declares the container `l9-graphiti-memory-mcp`: the qualified Graphiti server (graphiti-core 0.30.2,
  the reviewed patch), by the digest this repository published (#422, ADR-022 amendment 2026-12-24). l9-deploy hands
  it the DeepSeek key and the Neo4j password (its ADR 0028). It publishes no port.
- The embedding model is Qwen3-Embedding-0.6B (1024 dimensions) in the container `l9-graphiti-memory-embeddings`,
  not OpenAI's (#424, ADR-093 amendment 2026-12-24).
- `GRAPHITI_MCP_URL` names the new container.
- The records already stored reach the graph only through the operation `rebuild-projection`, per namespace.

## 3.4.12 - 2026-12-24

Corrective release of 3.4.11. `v3.4.11` is published (tag and PyPI files are immutable) but has no image: its
container release (run 51636709911) failed the release-class analysis, so 3.4.11 cannot be deployed. 3.4.12 is the
first release that can be deployed to the rebuilt server. It carries everything in 3.4.11 plus the one change below;
nothing in the package differs except the version.

- #419: the 18 findings that blocked the analysis are cleared. All were in test code: SQL text formatted inside
  `execute(...)`, made-up secrets written as literals, and small test keys.

## 3.4.11 - 2026-12-24

The first release that can be deployed to the rebuilt server. Its deployment contract brings up PostgreSQL and Neo4j
on an empty disk and declares the commands l9-deploy may run in the running release. The package changes how
maintenance groups records and what a promotion counts as proof. No API, record schema (2.2.0) or store schema
(version 9) changes.

Behaviour changes in the package:

- #396 (SMI): maintenance consolidates and supersedes only within one repository (`provenance.repository`), and a
  consolidated record keeps it. Before, the same words about two repositories in the organization namespace became
  one record that named neither. A run that recorded failures and applied nothing is `failed`, not `applied`.
- #396: `memory.promote` counts a supporting record once, only while it is active, and never when it is the promoted
  record or repeats its words. `test_success_count` counts only as far as that many supporters carry test evidence.
  A promotion that passed on repeated or missing proof is now refused (ADR-009 amendment).
- #396: a distilled sentence's idempotency key includes the repository when one is given. Distilling a source again
  with a repository writes its sentences once more; maintenance then merges the copies of one repository.
- #397 (SMI-D8): events written by `memory.record_reuse` are never merged by maintenance.
- #399: on the command line and over stdio, a repository that was registered after its first records still reads the
  namespace it wrote to before (ADR-107 amendment 2026-12-23).
- #358, #409: the packaged repository corpus is `Quantum-L9/.github` @ `5d5f78c9`. It adds `l9-command-center` and
  `l9-feedback-gateway`, which a grant of `@l9-repositories` therefore includes.
- #378: the optional TransportPacket integration accepts `constellation-node-sdk` `>=1.0.1,<2.0.0` (was `<1.1.0`).
  The image does not contain it.

The image and its deployment (`.l9/deployment.yaml`):

- #380: the runtime base image is Python 3.13.18, which fixes CVE-2026-115557.
- #413: the contract targets the server as rebuilt on 2026-12-23. l9-deploy creates the databases, their volumes and
  the web address. Earlier tags name another host key and cannot be deployed there.
- #365: the health checks read the deployed version from `package_version`.
- This release: the contract declares four `operations` that l9-deploy can run in the release container:
  `maintenance-plan` (a dry run, every night), `maintenance-apply`, `rebuild-projection-plan` and
  `rebuild-projection` (ADR-075 amendment 2026-12-24; `RUNBOOK.md`, "Operations of the hosted service").

The release path:

- #366, #368: release tags are written only by the release-tag App and published only from `main` (ADR-022 amendment
  2026-12-15). This is the first release that needs the App and its `release-tag` environment.

Everything else since 3.4.10 is records, tests, CI and Core pins.

## 3.4.10 - 2026-12-14

Corrective release of 3.4.9. `v3.4.9` is published (tag and PyPI files are immutable) but has no image: its
container release (run 49333759324) failed the release-class analysis, so 3.4.9 cannot be deployed. 3.4.10 carries
everything in 3.4.9 plus the one change below; nothing else differs.

- #361 (MEM-REL-SQLFORM-3410): the trigram `CREATE INDEX` statements added by #337 are composed with
  `psycopg2.sql` before `tx.execute`, the store's compose-then-execute form. The 3.4.9 release analysis blocked on
  `L9-PYTHON-SQL-STRING-FORMAT` at `postgres_store.py:889` and `:894`, which matches `execute(<query>.format(...))`.
  The statements sent to PostgreSQL are unchanged (pinned by `tests/unit/test_trigram_index_statements.py`).

## 3.4.9 - 2026-12-12

Hang and wait bounds for the hosted server and store, the organization namespace (ADR-111, a behaviour change for
writes), and release automation. The bounds are the fix for the 3.4.8 MCP pool exhaustion (two incidents on
2026-12-12).

- #331 (MEM-HANG): the hosted server never hangs an authenticated call. A tool call runs under
  `L9_MEMORY_TOOL_TIMEOUT_SECONDS` (default 25 s) and past it returns JSON-RPC `-32603` with
  `data.type = ToolTimeoutError`. `initialize`, `tools/list` and `ping` answer on the event loop while every tool
  worker is busy. `memory.search` and `memory.hydrate` with no caller deadline run under
  `L9_MEMORY_DEFAULT_READ_DEADLINE_MS` (default 20 000). A projection search runs under
  `L9_MEMORY_PROJECTION_SEARCH_TIMEOUT_SECONDS` (default 5 s) and its timeout degrades the search instead of failing
  it. A failed JWKS fetch stamps its backoff after the failure. Each tool call logs one duration line.
- #330 (MEM-PG-PREFILTER): the PostgreSQL store bounds every wait. Connections carry libpq `connect_timeout` (10 s),
  every session sets `lock_timeout` (10 000 ms), and the search-window read sets its own `statement_timeout`
  (10 000 ms). A search cancelled by its bound returns a `FAILED` receipt naming the store and `lexical-ranking`
  failures instead of waiting out the 30 s session timeout.
- #325: the store search window applies a lexical pre-filter before it cuts the `limit * 20` candidate window, so
  a lexically exact older record is no longer pushed out by newer records that share no query term (ADR-039
  amendment 2026-12-11, now Accepted).
- #337 (MEM-PRETRIGRAM): the PostgreSQL lexical pre-filter is `LIKE ANY` over escaped `%term%` patterns, which a
  `pg_trgm` GIN index can serve, plus a separate arm for the two single-character Unicode-fold needles.
  Initialization creates `idx_records_content_trgm`, `idx_records_assertion_trgm` and the partial
  `idx_records_prefilter_fold` only when the database already has pg_trgm (never installing it), under a savepoint
  so a failed build leaves startup and results unchanged. Without pg_trgm the read keeps its statement-timeout bound.
- #335 (MEM-FIX-CARRY): schema initialization and the schema-9 backfill wait out a concurrent initializer's advisory
  locks instead of failing startup at the session `lock_timeout` or `statement_timeout` (that transaction alone
  runs with no `lock_timeout`; every other statement stays bounded). `publish.yml` runs one publish per release
  tag at a time (a tag push and the release dispatch share one group, never cancelled mid-upload), and each
  `release.yml` stage after `resolve` is serialized per version.
- #344 (MEM-CONV-335 F02): the two startup advisory-lock waits run under the long `startup_lock_timeout_ms`
  (default 600 000 ms) instead of no `statement_timeout`. A lock holder that never releases fails startup with
  `StoreError` after that bound instead of hanging it: neither the image healthcheck nor the restart policy
  restarts a stalled initializer.
- #344 (MEM-CONV-335 F01): publication is idempotent, not only serialized. Before uploading, `publish.yml` compares
  PyPI's files for the version with the admission receipt's digests (`release_receipt_check.py upload`, run from
  the default branch). Any other digest or an unadmitted file refuses before any upload; the upload then ships the
  validated `dist/` with `skip-existing`, so all present and equal is success with no upload and an interrupted
  publish resumes. The `release.yml` plan treats a partial upload as `publish` instead of refusing it for ever, and
  refuses any PyPI state for a version whose tag is absent. The GitHub Release stays create-or-verify and the tag
  is never moved.
- #339 (MEM-PG-SETTINGS): the PostgreSQL bounds are settings. `L9_MEMORY_POSTGRES_CONNECT_TIMEOUT_S` (default 10),
  `L9_MEMORY_POSTGRES_LOCK_TIMEOUT_MS` (10 000), `L9_MEMORY_POSTGRES_SEARCH_STATEMENT_TIMEOUT_MS` (10 000) and
  `L9_MEMORY_POSTGRES_STARTUP_LOCK_TIMEOUT_MS` (600 000) reach the store through `build_store`; a value out of
  range, zero included, fails startup with `ConfigurationError`.
- #332, #341 (ADR-111, now Accepted): one organization namespace, `quantum-l9`, for agent and hook memory.
  - `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close` require `repository`
    (owner/name), stored as `provenance.repository`. A governed candidate stores its `source.repository` there.
    `l9-memory write` and `close`, remote and local, send it from `--repository`; remotely it falls back to the
    corpus member of the resolved namespace.
  - Search and hydrate name no namespace by default and then cover `quantum-l9`, the caller's concrete read grants, and the legacy per-repository namespaces the caller may read. A multi-namespace read searches
    the authorized subset and reports the rest in `namespaces_refused` instead of failing whole.
  - A read of the org namespace also reads, through the legacy alias, the per-repository namespaces the caller may
    read. `l9.constellation/*` stays separate.
  - New `repository` selector and `prefer_repository` ranking boost (0.05), forwarded by the remote client too.
    Search selectors move to v4 and ranking to `memory-ranking/v3`.
  - `tools/migrate_org_namespace.py` copies legacy records into `quantum-l9` on the operator MAINTAIN path. It is a
    dry run by default and idempotent. It copies in dependency order and rebinds each correction to its original's
    copy in `quantum-l9`; a correction whose original has no copy is reported `unresolved_dependency`. Every record
    gets one disposition, and the tool exits 0 only when the scope completed (2 when incomplete, 1 on a setup
    error).
- #357: `memory.record_reuse` advertises the `MemoryReuseEvent` JSON schema for its `event` argument (required
  `event_id`, `record_id`, `outcome`, plus the attribution refs) instead of an untyped object, so MCP clients see the
  request contract the tool already enforced (#343).
- #329 (MEM-AUTO-RELEASE): merging an admission receipt (`docs/receipts/l9-memory-release-<version>.md`) on the
  default branch starts `release.yml`, which derives the version and admitted commit from the added receipt, and
  the container release follows automatically. `workflow_dispatch` stays for manual recovery. Admission is
  unchanged: the merged receipt is the decision (ADR-094).
- #334: the packaged repository-corpus projection is regenerated from `Quantum-L9/.github` @ `88fa4077`.
- #328, #336, #338: ADR records only (ADR-109 Accepted; the ADR-039 MEM-I9 amendment Accepted; ADR-111 acceptance).
- #349: integration fixtures build schema-bound DSNs through `schema_bound_dsn`, so they pass with URI and keyword
  DSNs (tests only).
- #326, #340: release and campaign records (the 3.4.8 admission receipt; the campaign auditor grant).
- #342, #346, #348, #351: evidence and roadmap records (the lifecycle witness and the HOOK-QUAL-348 hook-lane
  qualification against hosted 3.4.8, combined-main convergence evidence, and the CTO end-session briefs);
  documentation only.

## 3.4.8 - 2026-12-11

One correction and one data refresh on top of 3.4.7.

- #319: topology publication-plan ingestion accepts plan contract `1.1.0` (Topology v4.1.0). A plan carrying a
  non-empty `scope_observations` is refused fail-closed at parse, preflight and apply
  (`scope_observations_unconsumed`); a `1.0.0` plan carrying the field and unknown versions are refused.
- #317, #321: the packaged repository-corpus projection and group registry are regenerated; 3.4.8 ships the
  projection from `Quantum-L9/.github` @ `8dfbd788`.
- #320: campaign grant record (documentation only).

## 3.4.7 - 2026-12-10

Six corrections on top of 3.4.6, all on the read path; nothing changes how a record is written.

- #291: legacy upcasters are deterministic. No upcaster reads the clock or a random source; a legacy row with
  neither event nor persisted time is refused on read with `UnsupportedSchemaVersion`.
- #294: flat v1 rows read through `v1_to_v2`, with the mapped keys kept in `metadata.legacy_payload`.
- #296: a row the schema registry refuses no longer fails its namespace read. `memory.list` and search report
  `PARTIAL`, and hydrate adds a warning.
- #298, amended by #309: a truncated candidate window that found nothing is `PARTIAL`, not an empty `COMPLETE`.
  `SearchReceipt.candidate_window_truncated` widens from `bool` to `bool | None`, and is `None` only when the
  store read failed. This is an interface change for readers that expect `bool`.
- #304: `memory.list` cursors advance past refused rows.

## 3.4.6 - 2026-12-08

Three corrections and one additive feature on top of 3.4.5.

- #282: the Graphiti projection forwards a record's `temporal.valid_from` to `add_memory` as a timezone-aware
  `reference_time`, so graph episodes are dated by event time; a naive time is refused.
- #274, #286: `memory.record_reuse` reports a quarantined reuse as `quarantined`, maps write statuses by
  allowlist so an unknown status is `rejected`, and returns `isError: true` when the reuse is quarantined or
  rejected.

## 3.4.5 - 2026-12-03

Corrective release of 3.4.4 and the first deployable 3.4.x. `MemoryRuntime.readiness` ran the blocking store
health and graph capability probes on the event loop, so `/readyz` froze when the optional Neo4j backend was
unreachable; both probes now run in worker threads.

## 3.4.4 - 2026-12-03

Corrective release of 3.4.3. The continuous projection worker of the GRAPH-ON carrier ended on a canonical-store
error; it now retries a store outage with a capped backoff and refuses a failed start with one redacted line.

## 3.4.3 - 2026-12-03

Corrective release of 3.4.2. The release image could not boot in the GRAPH-ON profile because `COPY --chmod=0444`
made `/etc/l9-memory` unreadable; the projection manifest is now copied plainly with only the file read-only.

## 3.4.2 - 2026-12-03

Corrective release of 3.4.1. The release-container tag fetch now sends the job token as Basic
`x-access-token` credentials, which GitHub's git endpoint accepts; SonarQube Cloud is dropped.

## 3.4.1 - 2026-12-03

Corrective release of 3.4.0, whose release-container workflow fetched its private tag unauthenticated. Carries
the authenticated fetch (#258) and CI repairs.

## 3.4.0 - 2026-12-02

GRAPH-ON carrier with facts-v9 and worker supervision (#247, #248), MCP URL required (#249), the M-F export,
census and M-H3 assessment (#250), the G34-D live HTTP suite (#252), audit corrections (#253), Ruff restore and
positive retrieval (#254), release-evidence pins (#255) and version carriers (#257).

## 3.3.0 - 2026-12-02

MEM-STATE-01 day-1 remainder: enumeration, hydrate sections, corrections, and review credentials.

## 3.2.0 - 2026-12-02

MEM-STATE-01 day 1, hosted hook tags, and the configured model stack.

## 3.1.0 - 2026-12-01

Derived repository grants and the hook principal reach a release: the first tag carrying the authorization work
merged to `main` on 2026-11-19 and 2026-11-20.

## 3.0.1 - 2026-11-18

PyPI successor of the 3.0.0 container release; `publish.yml` installs the `zep` extra (#131), so the release
evidence check no longer skips the Zep shadow-target tests.

## 3.0.0 - 2026-11-15

Hosted Memory: GitHub Release with wheel and sdist, and the container release deployed to C1.

## 2.6.0 - 2026-10-08

Projection runtime, product topology and canonical actor assertion.

## 2.5.0 - 2026-09-30

Signed-agent door and one class vocabulary. Includes the unpublished 2.4.0 signed-agent candidate and the 2.5.0
server-side local authorization and class-vocabulary release.

## 2.3.1 - 2026-09-07

PyPI metadata: the constellation Gate_SDK is a uv dependency group, not a published extra, so the package has
no direct URL requirement and is uploadable.

## 2.3.0 - 2026-09-07

Consumer control-plane conformance (ADR-082, campaign stages M1 and M2).
