# ADR-109: Canonical Store Layer-1 Repair — Search Window, Schema Ledger, Lifecycle and Capability Coverage

**Date:** 2026-11-22
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** the canonical `RecordStore` port and its in-memory, SQLite and PostgreSQL adapters, `runtime.build_runtime`, and the canonical-write bypass scanner in `Quantum-L9/l9-graphiti-memory`

This record amends ADR-036 (capability coverage), ADR-072 (shared canonical
store), ADR-073 (outbox leases) and ADR-082 (tag selectors). Everything else in
them stands. Campaign `layer1-memory-repair-v1`, lane STO.

## Status

Proposed

The author of this change does not accept its own decision record. Merging
this record on the default branch by the decision owner accepts it; the index
status changes in that same merge.

## Context

A layer-1 audit reproduced these defects at `16491ab` (package 3.1.0) on all
three stores, with PostgreSQL 16 as the shared backend:

- **F01.** `search_records` cut its recency window over tenant, namespace,
  state, class, confidence and time only. Tag selection and lexical relevance
  happened afterwards in the retrieval planner. The window was `limit * 20` in
  SQLite and PostgreSQL but `limit * 10` in memory. One record tagged
  `session_continuation` followed by 401 newer untagged records produced zero
  hits for a tag-selected search, and no signal.
- **A2-L1-05.** Both SQL stores created `idx_outbox_lease` on
  `lease_expires_at` before adding that column, so a database whose outbox
  predated leasing could not initialize.
- **F03.** Both SQL stores recorded their schema version with
  `ON CONFLICT DO NOTHING` / `INSERT OR IGNORE` and never read it. An older
  release initialized over a newer schema.
- **A2-L1-06 / F09 / F10.** `build_runtime` got an initialized store from
  `build_store` and then initialized it again through
  `MemoryService.initialize()`. Every DDL statement re-ran, including
  `ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS`, which takes ACCESS
  EXCLUSIVE on the table a live worker uses. A failure there closed nothing.
- **F04.** PostgreSQL connections live in a `threading.local`. `close()` closed
  only the calling thread's connection.
- **F05.** ADR-036's 2026-09-04 amendment says the capability "covers every
  canonical mutation", but `complete_deletion` moved a record from
  DELETION_PENDING to DELETED and appended a lifecycle event without one.
- **F13.** `get_record(record_id)` is identity-only, so tenant confinement
  depended on every caller checking afterwards.

## Decision

### 1. Search window (F01)

- The tag selector is part of every store's predicate, applied before the
  window is cut. Every requested tag must be present on the record:
  PostgreSQL `tags_json::jsonb @> $tags::jsonb`, SQLite `NOT EXISTS` over
  `json_each`, and in memory a set inclusion. That is exactly the planner's
  `_matches_tags` rule, which stays as a harmless second check. A
  tag-selected record can no longer be displaced by newer untagged records,
  however many there are.
- One window policy: `SEARCH_CANDIDATE_WINDOW_FACTOR = 20`, defined once in
  `ports/record_store.py` and used by all three stores.
- `RecordStore.search_record_window` returns a `SearchCandidateWindow`
  holding the records, the window size, and a `truncated` flag. A store proves
  truncation by reading one row past the window; it never estimates.
  `search_records` keeps its list signature for existing callers.
- `SearchReceipt.candidate_window_truncated` (default `False`, meaning "not
  proven truncated") carries the signal. The service lane wires the planner
  to `search_record_window` and populates the field. This lane does not edit
  `memory_service.py` or `retrieval/`.
- **Lexical selection is not pushed into the stores.** Relevance is the
  ranking policy's tokenizer (`[A-Za-z0-9_-]{2,}`, lowercased, plus assertion
  fields). Reproducing it as SQL in two dialects would give lexical semantics
  a second owner, and Unicode case folding differs between Python,
  PostgreSQL collations and SQLite. A superset predicate would also have to
  be proven sound for every engine. Instead, a search whose window filled is
  reported as truncated, so an older lexical match beyond the window is
  disclosed, never silently lost. Projection hits outside the window are
  already re-read from canonical state by the planner.

### 2. Schema ledger (F03, A2-L1-05, F09)

- `initialize()` reads `max(version)` from `schema_migrations` inside the
  initialization transaction. On PostgreSQL that is under the existing
  schema advisory lock. A recorded version above `_SCHEMA_VERSION` raises
  `StoreError` before any DDL. A recorded version equal to `_SCHEMA_VERSION`
  means the schema is complete, so no DDL runs: a repeat initialization
  takes no lock on the outbox. A lower or absent version runs the migration
  and records the current version. No DDL changed after version 9 was
  recorded without a version bump (checked against history from `31dc7b5`),
  so the short-circuit drops no statement.
- Outbox lease columns are added before `idx_outbox_lease` in both SQL stores.
- **Column audit** over the complete PostgreSQL history, from the first
  schema (`ad1b474`, version 4) to version 9:

  | Version | Change | Migration path |
  |---|---|---|
  | 4 | first schema; `memory_records` already has all of its current columns, `references_json` included | none needed: no `memory_records` column postdates it |
  | 5 | `outbox_events.lease_id`, `lease_owner`, `lease_expires_at` | `ADD COLUMN IF NOT EXISTS`, now ahead of the lease index |
  | 6 | new `maintenance_runs`, `maintenance_actions` tables | `CREATE TABLE IF NOT EXISTS` |
  | 7 | `phase_locks.tenant_id` with a tenant-scoped unique key | **was missing on PostgreSQL**: a v4–v6 table survived `CREATE TABLE IF NOT EXISTS` and every lock insert would fail. It is now dropped and recreated, the same way SQLite already does (outstanding legacy locks are invalidated, never given an invented tenant) |
  | 8 | `projection_links` rekeyed by target identity | existing `_migrate_projection_links_to_targets` |
  | 9 | selector, invalidation and revalidation tables | `CREATE TABLE IF NOT EXISTS` plus backfill |

  The SQLite history has no further gap; its `references_json` and lease
  column migrations already existed. UNKNOWN: whether any PostgreSQL
  deployment ever ran schema 4–6 is not recorded in this repository.

### 3. Runtime composition (A2-L1-06, F09, F10)

- `build_store` remains the initialization owner, because the ADR-077
  backend-transition guard reads an initialized store.
  `MemoryService.initialize()` remains the service's lifecycle hook (owned by
  the service lane). Its call into an already-current store runs no DDL.
- `build_runtime` guards all composition after the store is acquired.
  On any failure, including the second initialization, it closes the
  active-memory binding, graph intelligence and the store, in reverse order.
  Each close runs even if an earlier one fails, and the composition error is
  re-raised.

### 4. PostgreSQL connection lifecycle (F04)

Every connection any thread opens is held in a lock-guarded registry, and
`close()` closes all of them. A thread that uses the store after `close()`
reconnects, as it does after a server disconnect. SQLite is unchanged: its
connections refuse use from another thread (`check_same_thread`), and a
SQLite file is a process-local authority (ADR-072).

### 5. Capability coverage (F05)

*Pending the coordinator's decision on how the outbox worker presents the
capability; see the lane PR.* The classification below does not depend on
that decision.

| Store method | Class | Reason |
|---|---|---|
| `complete_deletion` | **canonical** | moves lifecycle state DELETION_PENDING → DELETED, appends to the lifecycle ledger, completes the deletion receipt |
| `save_projection_link` | bookkeeping | records where a derived provider copy lives; never changes record content, state or lifecycle |
| `save_projection_link_if_active` | bookkeeping | the same, atomic against lifecycle, conflict-checked (ADR-092) |
| `delete_projection_link` | bookkeeping | removes the locator of an erased provider copy. Deletion completion still re-checks that no link remains |
| `save_projection_retirement` | bookkeeping | append-only receipt that a derived copy was withdrawn |
| `save_maintenance_run` | bookkeeping | operation ledger of a maintenance run; the run's canonical effects go through `MemoryService.transition_lifecycle` under the capability |
| `update_outbox`, `claim_outbox` | bookkeeping | lease and settle delivery intents. The intents themselves are written under the capability with the canonical change that caused them |

### 6. Tenant-scoped read (F13, protocol half)

`RecordStore.get_record_for_tenant(tenant_id, record_id)` puts the tenant into
each store's predicate, so another tenant's record reads as `None`. The
identity-only `get_record` stays, documented as the read for tenant-less
system processes. The outbox worker's three reads stay on that primitive,
documented at each call site: an outbox event carries no tenant, the worker
serves no principal, and the aggregate id is not caller input, because the
service committed the event in the same transaction as the record. Its
post-provider re-read only re-reads the record the same event resolved. Callers in
`memory_service.py`, `graph/`, `retrieval/` and `curation/` move in a later
assignment.

## Alternatives Considered

- Paging the store window until `limit` post-filtered matches are found. This
  needs the planner's lexical rule inside the store loop, so lexical semantics
  would gain a second owner.
- A fixed larger window, which only moves the cliff.
- Opening PostgreSQL connections per operation instead of per thread. That is
  correct, but it changes latency for every read; a pool can replace the
  registry later without changing the protocol.

## Rejected Alternatives

- Pushing an `ILIKE` lexical predicate into SQL. Case folding and token
  boundaries differ from the ranking tokenizer, and soundness would rest on
  per-engine collation behaviour.
- Removing `service.initialize()` from `build_runtime`. That would skip a
  lifecycle hook another lane owns and may extend.
- An instance-level `if self._initialized: return` in place of the ledger
  check. It would not cover a second process, which is exactly the outbox-lock
  case.

## Invariants

- A tag-selected canonical record is always inside the store window when it
  matches every other store-side selector, whatever the number of newer
  untagged records.
- All stores use the same window for the same request.
- A store never initializes over a schema version newer than its own.
- Initializing an already-current schema runs no DDL.
- `close()` leaves no PostgreSQL backend opened by the store.
- A tenant-scoped read never returns another tenant's record.

## Consequences

- The in-memory store's window grows from `limit * 10` to `limit * 20` and
  now matches the SQL stores.
- A rolled-back older release refuses to start against a newer schema. That
  is the intended fail-closed outcome, and it needs an operator decision
  (roll forward).
- `SearchReceipt` gains one defaulted field, so existing serialized receipts
  still validate.

## Security Impact

Tag confinement is unchanged and now enforced in the store as well. The
scoped read narrows the cross-tenant surface of identity reads. Refusing a
newer schema prevents an older release from writing into tables whose meaning
it cannot know.

## Migration Impact

- No column or table is added to a current (v9) schema, and no version bump.
- PostgreSQL v4–v6 databases: the legacy `phase_locks` table is dropped and
  recreated at upgrade, invalidating outstanding locks (as SQLite already
  did).
- Pre-lease outbox tables (v4) now migrate. Records and pending events
  survive, and reinitialize and reopen are covered by tests.
- Rollback to a release without this change remains possible: the change
  records no new version.

## Validation Requirements

`tests/regression/test_l1_sto_*.py` and
`tests/conformance/test_l1_sto_*.py`, red at `16491ab` and green with this
change, on in-memory, SQLite and PostgreSQL wherever a store is involved,
plus the full conformance suite with `L9_MEMORY_TEST_POSTGRES_DSN` set.

## Rollback Conditions

Revert if a recorded-current schema is found that lacks an object the DDL
would have created, which would mean unversioned DDL drift. Repair by bumping
`_SCHEMA_VERSION`, never by removing the ledger check.

## Supersedes / Superseded By

Amends ADR-036, ADR-072, ADR-073 and ADR-082. Superseded by: none.
