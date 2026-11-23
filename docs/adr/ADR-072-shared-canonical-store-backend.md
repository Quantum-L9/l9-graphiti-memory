# ADR-072: Shared Canonical Store Backend

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-072-shared-canonical-store-backend.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-08-20
/L9_META -->


**Date:** 2026-08-20
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.3+

## Status

Accepted

## Context

`build_store` constructed a `SQLiteRecordStore` unconditionally. Canonical
memory therefore lived in one file, and the set of agents that shared a memory
was exactly the set of processes that could open that path.

That is correct for a single developer on one machine and wrong for every other
deployment. Two agents on different hosts each had their own canonical store and
each believed it was authoritative. A scheduled maintenance run on a CI runner
would operate on an empty database created by its own checkout. Once ADR-070
removed local queueing as a way to paper over an unreachable store, the
durability and reachability of canonical state became a first-order requirement
rather than an implementation detail.

`RecordStore` was audited for SQLite-specific semantics before this decision.
It has none: every method is expressed in records, receipts, status events,
outbox events, projection links, and phase locks. A conforming shared adapter
was therefore possible without changing the port.

## Decision

`MemorySettings.store_backend` selects the canonical backend: `"sqlite"`
(default) or `"postgres"`. `PostgresRecordStore` implements `RecordStore` with
the same transaction boundaries as the SQLite adapter, so a canonical write
still commits the record, its lifecycle status event, its receipt, and its
projection outbox event atomically or not at all.

Selecting `"postgres"` requires an explicit `postgres_dsn`
(`L9_MEMORY_POSTGRES_DSN`). Configuration validation and `build_store` both
reject a shared backend without one, so a misconfigured deployment fails at
startup instead of silently writing to a process-local file.

The driver is imported lazily and ships in the `postgres` extra, so the base
package keeps its two runtime dependencies.

SQLite remains fully supported for local and test operation. It is not a
distributed authority and is not presented as one: `MemorySettings.is_shared_store`
reports which class of backend is in force.

The store conformance suite is parameterized over `memory`, `sqlite`, and
`postgres`. The PostgreSQL cases run whenever `L9_MEMORY_TEST_POSTGRES_DSN` is
set and skip loudly otherwise, so a missing database is visible as a narrowed
matrix rather than a silent pass.

## Alternatives Considered

- Keep SQLite everywhere and share the file over a network filesystem
- Add a synchronization or replication layer over SQLite files
- Adopt an ORM to abstract both backends
- Add a second `RecordStore` implementation on PostgreSQL

## Rejected Alternatives

- SQLite over NFS or SMB has documented locking failure modes and would make
  canonical durability depend on filesystem semantics the process cannot verify.
- File synchronization makes every replica an independent writer with
  last-writer-wins conflict resolution, which silently destroys canonical
  records; ADR-025 already forbids treating a derivation as authority.
- An ORM would hide exactly the transaction and locking semantics this store
  depends on, and would add a large dependency to a package that currently has
  two.

## Invariants

- `RecordStore` has no backend-specific semantics
- A canonical write is atomic across record, status, receipt, and outbox on
  every backend
- `store_backend: postgres` without a DSN fails at configuration and at
  construction
- No backend selection silently falls back to another backend
- SQLite is never described or configured as shared authority

## Consequences

Positive: Multi-agent and scheduled deployments have one canonical authority.
Maintenance can run anywhere with credentials rather than only where the file
lives. Concurrency primitives the outbox needs (`FOR UPDATE SKIP LOCKED`) are
available.

Negative: Shared deployments gain an operational dependency with its own
backup, migration, and availability requirements. The conformance matrix needs
a live database, so CI must provision one to exercise the shared backend.

## Security Impact

The DSN carries credentials and is resolved through the existing runtime secret
path; it is never committed. Reaching the store now crosses a network boundary,
so deployments must restrict access to the database and use TLS in the DSN.
Statement timeouts are bounded (`postgres_statement_timeout_ms`) so a hostile or
pathological query cannot hold a connection indefinitely.

## Migration Impact

Existing SQLite deployments are unaffected and require no action; the default is
unchanged. Moving to the shared backend is an explicit operator decision.
Migrating existing canonical data between backends is a separate, evidence-bound
operation and is not authorized by this decision.

## Validation Requirements

- The store conformance suite passes on all three backends
- Configuration tests prove a DSN-less shared backend is rejected
- Tests prove two SQLite files are independent authorities
- Tests prove two independent clients of the shared backend observe one
  canonical state without file synchronization

## Rollback Conditions

Set `store_backend` back to `sqlite`. Records written to the shared backend stay
there; they are not copied back, so rollback after shared writes requires an
explicit data migration.

## Supersedes / Superseded By

Extends ADR-025: the canonical store remains the single source of truth, and
this decision only widens where that store may live.

No later ADR supersedes this decision as of 2026-08-20.

## Amendment 2026-11-22 — Schema ledger, initialization ownership, connection lifecycle, tenant-scoped read

Campaign `layer1-memory-repair-v1`, lane STO, findings A2-L1-05, F03,
A2-L1-06 / F09 / F10, F04 and F13 (protocol half). Everything above stands.

**Outbox lease migration (A2-L1-05).** Both SQL stores created
`idx_outbox_lease` on `lease_expires_at` before adding that column, so a
database whose outbox predated leasing could not initialize. The lease columns
are now added before the index in both stores.

**Schema ledger (F03).** `initialize()` reads `max(version)` from
`schema_migrations` inside the initialization transaction (on PostgreSQL under
the existing schema advisory lock). If the recorded version is above
`_SCHEMA_VERSION`, it raises `StoreError` before any DDL. On the current or an
older version, initialization stays fully idempotent: every statement
re-asserts its column, index or table, so it also repairs drift, such as lease
columns missing under a current ledger.

Column audit over the complete PostgreSQL history, from the first schema
(`ad1b474`, version 4) to version 9:

| Version | Change | Migration path |
|---|---|---|
| 4 | first schema; `memory_records` already has all of its current columns, `references_json` included | none needed: no `memory_records` column postdates it |
| 5 | `outbox_events.lease_id`, `lease_owner`, `lease_expires_at` | `ADD COLUMN IF NOT EXISTS`, now ahead of the lease index |
| 6 | `maintenance_runs`, `maintenance_actions` tables | `CREATE TABLE IF NOT EXISTS` |
| 7 | `phase_locks.tenant_id` with a tenant-scoped unique key | **was missing on PostgreSQL**: a v4–v6 table survived `CREATE TABLE IF NOT EXISTS` and every lock insert would fail. It is now dropped and recreated, the same way SQLite already does (outstanding legacy locks are invalidated, never given an invented tenant) |
| 8 | `projection_links` rekeyed by target identity | existing rekey migration |
| 9 | selector, invalidation and revalidation tables | `CREATE TABLE IF NOT EXISTS` plus backfill |

The SQLite history has no further gap. UNKNOWN: whether any PostgreSQL
deployment ever ran schema 4–6 is not recorded in this repository.

**Initialization ownership (A2-L1-06, F09, F10).** `build_store` is the
single initialization owner, because the ADR-077 backend-transition guard
reads an initialized store. `build_runtime` no longer calls
`MemoryService.initialize()` afterwards, which only initialized the store a
second time and re-ran every DDL statement, including the outbox
`ALTER TABLE` a live worker contends with. `MemoryService.initialize()` is
unchanged for composers that build a service around a store they have not
initialized. All composition after the store is acquired is guarded: on any
failure `build_runtime` closes the active-memory binding, graph intelligence
and the store, in reverse order. Each close runs even if an earlier one fails,
and the composition error is re-raised. Initialization stays idempotent rather
than short-circuiting on a recorded version, so a second process starting on
an initialized schema still re-asserts it. That costs DDL locks at startup,
and drift repair takes precedence.

**Connection lifecycle (F04).** PostgreSQL connections are per thread. Every
connection a thread opens is now held in a lock-guarded registry, and
`close()` closes all of them, from whichever thread calls it. A thread that
uses the store afterwards reconnects, as after a server disconnect. SQLite is
unchanged: its connections refuse use from another thread, and a SQLite file
is a process-local authority.

**Tenant-scoped read (F13, protocol half).**
`RecordStore.get_record_for_tenant(tenant_id, record_id)` puts the tenant into
each store's predicate, so another tenant's record reads as `None`. The
identity-only `get_record` stays, documented as the read for tenant-less
system processes. The outbox worker's three reads stay on it, with the reason
at each call site: an outbox event carries no tenant, the worker serves no
principal, and the aggregate id is not caller input, because the service
committed the event in the same transaction as the record. Callers that serve
a principal move to the scoped read in a later change.

**Migration impact.** No table or column is added to a current (v9) schema,
and the version is not bumped. PostgreSQL v4–v6 databases have their legacy
`phase_locks` table dropped and recreated at upgrade. Pre-lease outbox tables
now migrate, with records and pending events preserved. An older release
refuses to start against a newer schema; rolling forward is the operator's
decision.

**Validation.** `tests/regression/test_l1_sto_a2_l1_05_outbox_lease_migration.py`,
`test_l1_sto_f03_schema_version.py`, `test_l1_sto_f04_postgres_connection_close.py`,
`test_l1_sto_f09_f10_runtime_initialization.py` and
`tests/conformance/test_l1_sto_f13_tenant_scoped_read.py`, on SQLite and
PostgreSQL (and in memory where a store-agnostic contract applies).
