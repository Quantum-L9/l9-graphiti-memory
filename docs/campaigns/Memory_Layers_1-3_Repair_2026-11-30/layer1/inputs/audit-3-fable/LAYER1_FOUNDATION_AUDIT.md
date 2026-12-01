# Layer 1 Mandatory Foundation Audit

Repository: Quantum-L9/l9-graphiti-memory
Revision: 16491abad7e52f7d84f5a97c56101c314750d7cc (main, 2026-11-21, release 3.1.0, PR #145)
Audit date: 2026-11-22
Mode: source inspection through the GitHub connector. Nothing was executed and nothing was changed.

## Bottom line

**INSUFFICIENT_EVIDENCE.**

No critical (P0) or high (P1) defect was found in the source that was read. A PASS or CONDITIONAL_PASS cannot be given, for three reasons:

1. About two thirds of `memory_service.py` and `postgres_store.py` could not be read. The connector truncates file bodies near 30 KB, and the repository is private, so there was no clone or raw download.
2. No test or runtime scenario was executed. Every isolation and conformance statement is a reading of source.
3. The ADRs were not read. AGENTS.md names `docs/adr/README.md` as the governing authority, so compliance conclusions that depend on an ADR are left UNKNOWN.

The write path that was read is sound: authorization is decided before the duplicate check, a rejected write persists no record, a store failure is never turned into a success receipt, and there is no backend fallback.

## Critical foundation defects

None demonstrated. 8 medium and 6 low findings, of which 3 are UNVERIFIED and need the unread source.

| ID | Sev | Status | Component | Actual behaviour |
|---|---|---|---|---|
| L1-F01 | P2 | SOURCE_LEVEL_PROVEN | RecordStore (PostgreSQL) | The SQL has no query-text or tag predicate and is bounded by 'ORDER BY recorded_at DESC LIMIT %s' with params.append(request.limit * 20). Any query/ta... |
| L1-F02 | P2 | CONTRACT_CONTRADICTION | Runtime assembly / RecordStore selection | store_backend: Literal['sqlite','postgres'] = 'sqlite'. SQLite is a first-class canonical backend and the default; build_store constructs SQLiteRecord... |
| L1-F03 | P2 | SOURCE_LEVEL_PROVEN | RecordStore (PostgreSQL) schema/migrations | initialize() runs CREATE ... IF NOT EXISTS, then inserts version 9 into schema_migrations with ON CONFLICT DO NOTHING. It never reads the maximum reco... |
| L1-F04 | P2 | SOURCE_LEVEL_PROVEN | RecordStore (PostgreSQL) connection lifecycle | Connections live in threading.local(), one per thread, with no pool or cap. close() reads only the calling thread's connection, so connections opened... |
| L1-F05 | P2 | CONTRACT_CONTRADICTION | Contracts / RecordStore protocol | Seven mutating protocol methods take no ServiceWriteCapability. complete_deletion changes a record's lifecycle state (DELETION_PENDING to DELETED) and... |
| L1-F06 | P2 | UNVERIFIED | MemoryService / Authorization | _admit authorizes with the caller's action (WRITE for write()) and then emits SUPERSEDED status events for the named records. _LIFECYCLE_TRANSITIONS r... |
| L1-F07 | P2 | UNVERIFIED | MemoryService / RecordStore transaction integrity | The prior record's state is read with get_record before the transaction and carried as previous_state. Whether PostgresRecordStore.commit_write verifi... |
| L1-F08 | P2 | UNVERIFIED | Test and runtime verification | Code search finds PostgresRecordStore referenced in only two test files (conftest and one unit test), consistent with a parametrized conformance fixtu... |
| L1-F09 | P3 | SOURCE_LEVEL_PROVEN | Runtime assembly | Only projection/graph/active construction sits inside the try that closes the store. Failures after it leave the store connection, graph adapter and a... |
| L1-F10 | P3 | SOURCE_LEVEL_PROVEN | Runtime assembly / RecordStore | build_store calls store.initialize(); MemoryService.initialize() calls it again. Each run executes the full DDL list, including three ALTER TABLE outb... |
| L1-F11 | P3 | SOURCE_LEVEL_PROVEN | Contracts / MemoryService | MemoryWriteRequest allows the empty string. _operation_identity treats it as absent and mints a key, the duplicate lookup is skipped, but the receipt... |
| L1-F12 | P3 | SOURCE_LEVEL_PROVEN | MemoryService / Authorization | A denied write is REJECTED by the admission engine and the receipt is persisted with commit_write(SERVICE_WRITE_CAPABILITY, None, receipt). find_by_id... |
| L1-F13 | P3 | SOURCE_LEVEL_PROVEN | Contracts / Authorization | get_record takes only a record id. Isolation depends on each caller comparing tenant_id and namespace afterwards. _admit's supersedes path does. Other... |
| L1-F14 | P3 | SOURCE_LEVEL_PROVEN | Authorization / Contracts | Request namespaces are validated for length only (1..300). Grants are fnmatchcase patterns, so '*' spans any character including separators, and '?',... |

## Mandatory dependency correctness

- `build_runtime` builds the store first, then projection, graph and active memory, then `MemoryService(store, projections)`.
- `build_store` has three branches: sqlite, postgres, and `ConfigurationError`. A postgres selection without a DSN fails. There is no fallback after failure.
- The default backend is **sqlite**, not PostgreSQL (L1-F02). The implementation treats PostgreSQL as required for the shared deployment only (`full_capability`). This contradicts the supplied hypothesis, not the code's own comments.
- `MemoryService` needs only a store and a projection runtime. Policy, admission, clock, retrieval and retention are defaulted.
- `runtime.py`, `factory.py` and `memory_service.py` import in-repo optional packages (active, graph, retrieval, curation, lineage, projections) at module top. No third-party optional driver is imported eagerly.

## Contracts and authorization findings

- `MemoryWriteRequest` forbids extra fields, carries no identity field, and requires UTC coordinates.
- An empty `idempotency_key` is accepted and then treated as absent, while the receipt says it was supplied (L1-F11).
- Namespaces are validated for length only; grants are fnmatch globs (L1-F14).
- `NamespacePolicy` is namespace-only. `is_admin` allows every action in every namespace. Tenant confinement comes from `principal.tenant_id` in store queries and from post-checks after `get_record`, which takes no tenant (L1-F13).
- Seven mutating `RecordStore` methods take no write capability, including `complete_deletion` (L1-F05). AGENTS.md invariant 6 says canonical mutations require it.
- Principal derivation (OAuth, hook principal, signed assertions) was not read.

## Admission and MemoryService findings

- Order in `AdmissionEngine.evaluate`: authorization denial, then duplicate, then class, size, confidence, consent and evidence. An unauthorized caller cannot use the duplicate path to learn that a record exists.
- REJECTED: the receipt is persisted with `record=None`. DUPLICATE: the original record stays authoritative and payload drift is named on the receipt.
- Persistence failure: `commit_write` exceptions propagate. Only `IdempotencyConflict` is caught, and it resolves to a DUPLICATE receipt for the winning record.
- Dry run: nothing is committed and the receipt carries a warning.
- Retry without an idempotency key creates a second record. The request contract documents this as intended (ADR-071).
- Supersession runs under WRITE while the lifecycle table asks MAINTAIN for the same state change (L1-F06).
- The superseded record's state is read before the transaction (L1-F07, UNVERIFIED).
- Denied writes still append a receipt row (L1-F12).
- Read, delete, promote, archive, hydrate and health paths were not read.

## PostgreSQL RecordStore contract conformance

Verified in source: lazy driver import, DSN redaction on connection errors, autocommit off, rollback on any exception, advisory-locked schema initialization, unique `(tenant_id, namespace, idempotency_key)`, in-transaction phase-lock re-verification.

Deviations: search recall window (L1-F01), no newer-schema guard and thin column migrations (L1-F03), per-thread connections not released by `close()` (L1-F04), double initialization (L1-F10).

Unresolved: every `commit_*` method, reads other than search, outbox leasing, deletion completion. See `recordstore_contract_compliance.yaml`.

## Optional infrastructure isolation

By source, canonical writes do not call Graphiti, Neo4j, Redis or Constellation Gate. Disabled backends bind null adapters. An unreachable Neo4j or Redis is not a construction error. Readiness reports each family separately; an optional family degrades to PARTIAL and a required one fails.

Two qualifications. A selected optional backend that cannot be constructed (missing driver, URI or credential) stops the whole runtime whatever its `*_required` flag; the factory docstrings state this is deliberate. A projection with an active target is treated as required for readiness.

No scenario was executed. See `foundation_isolation.yaml`.

## Highest-priority root-cause corrections

1. WU-01: prove the PostgreSQL conformance suite runs, unskipped, in the required CI lane.
2. WU-02: in-transaction previous-state check in `commit_write`, if it is missing.
3. WU-03: move search selectors ahead of the recency window.
4. WU-04: schema version guard and explicit column migrations.
5. WU-06: three owner decisions (backend policy, capability scope, supersession authority).

## Validation evidence

- Executed tests: none.
- Runtime witnesses: none. All 14 minimum behavioural witnesses are NOT_EXECUTED.
- Source read completely: `AGENTS.md`, `src/l9_graphite_memory/ports/record_store.py`, `src/l9_graphite_memory/adapters/factory.py`, `src/l9_graphite_memory/runtime.py`, `src/l9_graphite_memory/admission/engine.py`, `src/l9_graphite_memory/authz/policy.py`, `src/l9_graphite_memory/contracts/requests.py`, `src/l9_graphite_memory/errors.py`.
- Source read partially: `memory_service.py`, `postgres_store.py` (first ~30 KB each).
- Search fragments: `config/models.py`, `active/redis_adapters.py`, `adapters/neo4j_graph_intelligence.py`, `graph/service.py`.
- Line numbers are not given. The connector returns none, so findings are anchored by symbol name.
- The HEAD commit message reports 2208 passed and 205 skipped with no PostgreSQL in that environment. This is the author's claim and was not reproduced.

## Remaining unknowns

- All ADR content, including ADR-036, 071, 072, 079, 084 and 097.
- The unread parts of `memory_service.py` and `postgres_store.py`.
- `normalization.py`, admission `policy.py`, contracts for records, principals and receipts.
- Authentication and principal derivation.
- CI service configuration and all test assertions.
- `sqlite_store.py` (out of scope as an implementation, relevant as the default backend).
- The server's threading model.

## Remediation artifacts

- `layer1_findings.yaml`
- `layer1_dependency_graph.yaml`
- `recordstore_contract_compliance.yaml`
- `foundation_isolation.yaml`
- `layer1_remediation.yaml`
- `layer1_coverage.yaml`

To finish the audit, run it from a checkout with a PostgreSQL instance, starting with the files listed as unread in `layer1_coverage.yaml`.
