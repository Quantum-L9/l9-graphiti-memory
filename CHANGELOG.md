# Changelog

Releases of the `l9-graphite-memory` package. One dated section per tagged release, newest first.
Admission receipts are under `docs/receipts/`; `CHANGE_SUMMARY.md` carries the long-form entries.

## Unreleased

- MEM-PRETRIGRAM: the PostgreSQL lexical pre-filter is `LIKE ANY` over escaped `%term%` patterns, which a
  `pg_trgm` GIN index can serve, plus a separate arm for the two single-character Unicode-fold needles.
  Initialization creates `idx_records_content_trgm`, `idx_records_assertion_trgm` and the partial
  `idx_records_prefilter_fold` only when the database already has pg_trgm (never installing it), under a savepoint
  so a failed build leaves startup and results unchanged. Without pg_trgm the read keeps its statement-timeout bound.
- #325: the store search window applies a lexical pre-filter before it cuts the `limit * 20` candidate window, so
  a lexically exact older record is no longer pushed out by newer records that share no query term (ADR-039
  amendment 2026-12-11, now Accepted).
- MEM-PG-PREFILTER: the PostgreSQL store bounds every wait. Connections carry libpq `connect_timeout` (10 s), every
  session sets `lock_timeout` (10 000 ms), and the search-window read sets its own `statement_timeout`
  (10 000 ms). A search cancelled by its bound returns a `FAILED` receipt naming the store and `lexical-ranking`
  failures instead of waiting out the 30 s session timeout. A `pg_trgm` index for the pre-filter is a follow-up.
- #332, #341 (ADR-111, now Accepted): one organization namespace, `quantum-l9`, for agent and hook memory.
  - `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close` require `repository`
    (owner/name), stored as `provenance.repository`. A governed candidate stores its `source.repository` there.
    `l9-memory write` and `close`, remote and local, send it from `--repository`; remotely it falls back to the
    corpus member of the resolved namespace.
  - Search and hydrate name no namespace by default and then cover `quantum-l9`. A multi-namespace read searches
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
