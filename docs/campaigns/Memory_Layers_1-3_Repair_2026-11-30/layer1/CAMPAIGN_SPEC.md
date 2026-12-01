# Campaign: layer1-memory-repair-v1

## MANIFEST
- Target: `Quantum-L9/l9-graphiti-memory`, base `main@16491abad7e52f7d84f5a97c56101c314750d7cc` (package `l9-graphite-memory` 3.1.0). Lanes branch from fetched `origin/main`.
- Campaign repository set: `Quantum-L9/l9-graphiti-memory` (write). Session source `Quantum-L9/Cursor-Governance` (bootstrap only, read). Nothing else.
- Inputs: three Layer 1 audits, verified by the CTO session `session_013kCcgMyuNJYE2u7kPp8pXt`.
  27 claims: 22 confirmed, 3 refuted (A3-F02, A3-F07, A3-F08), 1 owner-decided (F06), 1 open proof obligation (PostgreSQL commit/rollback/restart). One new P1 found by the CTO (CTO-A3-01).
- Authority: Cursor-Governance `CANONICAL_LAW.md` → `ops/autonomy/surface_profile.yaml` → target `AGENTS.md` (10 protected invariants) → target `docs/adr/` (ADR-007, ADR-036 + 2026-09-04 amendment, ADR-071, ADR-072, ADR-075, ADR-082, ADR-084, ADR-095, ADR-097).
- CTO-mode technical-coordination digest: `sha256:9c159475edeb9a71b50242f51169675a8badd8a897ea9bf83fdda3eb236c6df4`.
- L9-Ops-MCP kernels: UNKNOWN. The repo is not in this session's GitHub scope and was not read.

## OPERATOR DECISIONS (2026-11-22, verbatim intent)
1. F06: a write whose `supersedes` is non-empty requires MAINTAIN on the namespace.
2. Pool: six concurrent coding agents, overriding the five-agent cap, on condition of no collision. Satisfied by file-disjoint lane ownership below.

## OBJECTIVE
Close every confirmed Layer 1 defect in the canonical memory foundation: contracts, authorization, admission, MemoryService, RecordStore. Each closure has a regression test that fails at `16491ab` and passes at the fix, on in-memory, SQLite and PostgreSQL, with zero PostgreSQL skips.

## NON-GOALS
- Optional layers (Graphiti projection, Neo4j graph, Redis active memory): untouched beyond a forced call-site change.
- Multi-backend law unchanged. SQLite stays lawful locally (ADR-072); A3-F02 is refuted.
- F06 is decided; no lane reopens it.
- No merges by agents. No Dockerfile / deployment / compose edits.
- No edits to any file outside the lane's owned paths. A need outside them is a CTO-QUESTION.

## WORKFLOW — six file-disjoint lanes, six agents
Every lane adds tests only in new files named `tests/regression/test_l1_<lane>_*.py`. Only Lane P edits `tests/conftest.py` and `tests/conformance/test_shared_canonical_store.py`. Each lane adds its own new ADR amendment file (`docs/adr/ADR-NNN-*.md`; take the next free number at publish time, and on a number collision the later lane renumbers). No lane edits `docs/adr/README.md`; the CTO adds index rows after merge.

### Lane SEC — cross-tenant confinement (P1)
Owns: `src/l9_graphite_memory/curation/procedural.py`, `src/l9_graphite_memory/mcp_tools.py`.
| ID | Fix |
|---|---|
| CTO-A3-01 | `memory.synthesize_procedures` copies another tenant's records into the caller's namespace. Repro: tenant-a with PROMOTE on `repo-a` passes tenant-b record ids and reads tenant-b content back. `ProceduralSynthesisWorker.run` / `PatternProceduralSynthesizer.synthesize` must refuse any source record whose `tenant_id != principal.tenant_id` or `namespace != namespace` (`curation/procedural.py:76-84`, `mcp_tools.py:1144-1156`). The report names refused ids; no candidate is built from them. CLI caller `cli.py:857` is not owned; it must keep working through the same worker API. |

### Lane SVC — MemoryService write path
Owns: `src/l9_graphite_memory/services/memory_service.py`.
| ID | Fix |
|---|---|
| F06 | Non-empty `supersedes` requires MAINTAIN on `request.namespace` (supersedes loop `:453-475`; lifecycle table `:136`; ADR-075). A WRITE-only principal is rejected with an authorization reason. |
| L1-001 | Bounded opaque operation key, e.g. `operation:{uuid4}` (`:310-321`); store scope is already tenant+namespace. |
| L1-002 (service side) | One `is not None` rule for key presence: identity `:321`, lookup `:369`, receipts `:394,520,620`. |
| L1-004 | Duplicate dry run carries `DRY_RUN_WARNING` (`:580-584,627-628`), ideally at one return boundary. |
| F12 | Keep denial audit receipts. Do not call `find_by_idempotency` before authorization is known (`:362-371`). Bound denial-receipt growth; record the chosen bound in the lane's ADR amendment. |

### Lane ADM — admission engine
Owns: `src/l9_graphite_memory/admission/`.
| ID | Fix |
|---|---|
| L1-003 | `AdmissionDecision(policy_version=self.policy.policy_version)` (`engine.py:165-170`). |
| L1-005 | Normalized-empty content (whitespace, newline, zero-width) is REJECTED inside `evaluate`. A dry run returns a rejection, not an exception. |

### Lane CON — contract bounds and namespace grammar
Owns: `src/l9_graphite_memory/contracts/{requests,memory,identity,projection}.py`, `src/l9_graphite_memory/authz/policy.py`, plus a new `contracts/limits.py` if needed.
| ID | Fix |
|---|---|
| L1-002, CTO-A1-02 | `MemoryWriteRequest.idempotency_key` gets `min_length=1` (`requests.py:48`, matching `:225`). |
| CTO-A1-01 | One namespace-length constant for requests, records and projection contracts (`projection.py:59,103,168,200,234` = 255 vs 300). Pick the value that every persisted namespace satisfies. |
| L1-03 | `audit_subject` (`identity.py:97-98,166-169`, up to 401) vs `created_by`/`actor` (`memory.py:69,95`, 300). Align without truncation; check persisted columns first. |
| F14 | Namespace grammar on request contracts (reject fnmatch metacharacters). Document grant glob semantics in `authz/policy.py:44-45`. Survey existing namespace forms first; the grammar must admit every real one. |

### Lane STO — RecordStore adapters and runtime
Owns: `src/l9_graphite_memory/ports/record_store.py`, `src/l9_graphite_memory/adapters/{postgres_store,sqlite_store,in_memory_store}.py`, `src/l9_graphite_memory/runtime.py`, `src/l9_graphite_memory/contracts/receipts.py`, `src/l9_graphite_memory/services/outbox_worker.py`, the bypass scanner and its config.
| ID | Fix |
|---|---|
| F01 (P1) | `search_records` caps candidates at `limit*20` by recency before tag/query selection (`postgres_store.py:83-90,889-890`; `sqlite_store.py:797`; in-memory `limit*10`, `in_memory_store.py:288-290`). A tagged record older than 401 newer records disappears with no warning. Push tag selection into SQL, or page until `limit` matches, with one policy in all three stores. Add a truncation signal on `SearchReceipt` (receipts.py), filled in where the service reads it later: the CTO assigns that wiring to SVC after merge. |
| A2-L1-05 (P1) | Add columns before dependent indexes (`postgres_store.py:327-330`). |
| F03 | Read `max(version)` in the init transaction. Refuse when it exceeds `_SCHEMA_VERSION`. Add `ADD COLUMN IF NOT EXISTS` for every column that postdates the first PG schema. |
| A2-L1-06 / F09 / F10 | `runtime.py:314-327`: one store-initialization owner (`build_store` already initializes); a repeat `initialize()` short-circuits when the version is recorded; the cleanup scope covers the whole of `build_runtime` and also closes the graph and active bindings. Do not edit `MemoryService.initialize` (SVC owns that file). |
| F04 | `close()` closes every per-thread connection (registry) or the store uses a bounded pool (`postgres_store.py:166`). |
| F05 | `complete_deletion` takes `ServiceWriteCapability` (ADR-036 2026-09-04 amendment). Update the call site `outbox_worker.py:549` and the scanner guard. Classify the projection/outbox bookkeeping methods as canonical or non-canonical in the lane's ADR amendment. |
| F13 (protocol half) | Add a tenant-scoped read (`get_record(record_id, *, tenant_id)` or `get_scoped_record`) to the protocol and all three stores, keeping the unscoped primitive. Migrate the callers this lane owns (`outbox_worker.py`). Callers in `memory_service.py`, `graph/`, `retrieval/` and `curation/` move in a later CTO ASSIGN. |

### Lane P — PostgreSQL proof harness
Owns: `tests/conftest.py`, `tests/conformance/test_shared_canonical_store.py`, new `tests/conformance/test_l1_pg_*.py`.
| ID | Fix |
|---|---|
| A2-L1-07 | Compose the conninfo with `psycopg2.extensions.make_dsn` (`conftest.py:82`); assert `current_schema()` after connect; cover URI and keyword DSNs. |
| A2-L1-08 | Cold-start test collects every worker outcome; asserts every thread finished; fails on any non-StoreError exception. |
| Open obligation | On PG prove `commit_write` atomic rollback (inject a failing status event: nothing persists), IdempotencyConflict reconciliation across two clients, lost-ack replay, and durability across store close/reopen. |

### Follow-on assignments (CTO ASSIGN after the owning lanes merge)
- F13 caller migration: `memory_service.py`, `graph/evidence.py`, `graph/service.py`, `retrieval/planner.py`, `curation/procedural.py` onto the scoped read. Goes to SVC after STO and SEC merge.
- F01 receipt wiring in `memory_service.py`. Goes to SVC after STO merges.
- ADR index rows. The CTO adds them.

## CONSTRAINTS
- `AGENTS.md` invariants 1–10. MemoryService is the only canonical write path; identity is server-derived.
- Every material change states contract impact, migration impact, exact wiring path and tests (target `AGENTS.md` "Change requirements").
- Test integrity (rule 95): no skip, weakened assertion or mock of the behaviour under test. Every new PG test runs against a real PostgreSQL; a PG skip is a failure.
- Isolation (rules 49, 96): dedicated worktree, branch from fetched `origin/main`, explicit-pathspec staging, owned paths only.
- Publication: scoped commits → `l4_local.py authorize-release` → `PR_REMEDIATE=0 make pr`. No raw push, `gh pr create` or MCP PR-create/push tools. One PR per lane into `main`; do not stack.
- The CTO-A3-01 PR body names the defect class and fix, not exploit steps or tenant data.
- No secrets in tests, fixtures, receipts or PR text.

## DONE-CRITERIA
1. Each confirmed ID has a regression test that fails at `16491ab` and passes at the lane head, on in-memory, SQLite and PostgreSQL where the store is involved.
2. `tests/conformance` on PostgreSQL: zero non-Redis skips.
3. CI green; PR merge-ready (threads resolved, no textual conflict with current main).
4. ADR amendments for F05, F06, F12, F14 and the F01 receipt signal.
5. Integrated verification by the CTO after all merges: every repro rerun and `tests/conformance` against fresh `main`. Green lanes alone are not completion.

## ACTIVATION
- `cto_mode.py launch-spec --cto-session session_013kCcgMyuNJYE2u7kPp8pXt --lane-repo Quantum-L9/l9-graphiti-memory --model claude-opus-5-5 --tag lane:<SEC|SVC|ADM|CON|STO|P> --tag campaign:layer1-memory-repair-v1`, passed unchanged to `create_session`, with the lane brief as `prompt`.
- Merge order for operator approval: SEC → P → ADM → CON → SVC → STO.
