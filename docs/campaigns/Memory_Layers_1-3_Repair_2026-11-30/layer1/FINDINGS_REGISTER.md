# CTO finding register — Quantum-L9/l9-graphiti-memory @ 16491ab (3.1.0)
Repro: scratchpad/repro/repro_a1.py (in-memory + SQLite; PostgreSQL NOT RUN)

## Audit 1 — Layer 1 foundation (l9-layer1-audit, 5 findings)
| ID | Verdict | Audit sev | CTO sev | Evidence | Lane |
|---|---|---|---|---|---|
| L1-001 | CONFIRMED runtime | P1 | P2 | memory_service.py:310-321; memory.py:64; requests.py:31; ns 254/300 -> ValidationError | A bounds |
| L1-002 | CONFIRMED runtime (SDK/in-process); MCP coerces "" -> None at mcp_tools.py:988 | P1 | P2 | requests.py:48 (no min_length), memory_service.py:321,369,394 | A bounds |
| L1-003 | CONFIRMED runtime | P2 | P2 | engine.py:165-170; receipts.py:65 | B admission |
| L1-004 | CONFIRMED runtime | P2 | P3 | memory_service.py:580-584, 617-628 | B admission |
| L1-005 | CONFIRMED runtime; dry-run also raises | P2 | P2 | requests.py:33; normalization.py; memory.py:53 | B admission |
| CTO-A1-01 | SOURCE-OBSERVED, runtime NOT RUN | — | P2 | projection.py:59,103,168,200,234 namespace max 255 vs canonical 300 | A bounds |
| CTO-A1-02 | SOURCE-OBSERVED | — | P3 | requests.py:225 has min_length=1 on a sibling request; requests.py:48 lacks it (inconsistent) | A bounds |
| WU-05 (PG proof) | OPEN obligation, not a finding | — | — | postgres_store.py commit path unread by auditor | C proof |
Overlap: PR #147 none (files disjoint). Campaign canonical-memory-lifecycle-convergence-v1: no match.

## Audit 2 — Layer 1 partial (layer1-audit-16491ab, 8 findings; 3 duplicates, 5 novel)
Duplicates: A2 L1-01 = L1-002; A2 L1-02 = L1-001; A2 L1-04 = L1-005.
Repro: scratchpad/repro/repro_a2.py; disposable PG16 at 127.0.0.1:55432 (/var/tmp/l9audit-pg)
| ID | Verdict | Audit sev | CTO sev | Evidence | Lane |
|---|---|---|---|---|---|
| A2-L1-03 actor length | CONFIRMED runtime | P2 | P2 | identity.py:97-98,166-169 (200+1+200) vs memory.py:69,95 (300); 300 ok, 301/401 ValidationError | A bounds |
| A2-L1-05 legacy outbox DDL order | CONFIRMED runtime on PG16 | P1 | P1 (reachability UNKNOWN: shallow clone, no pre-lease PG schema in visible history) | postgres_store.py:327 index before :330 ADD COLUMN; StoreError "column lease_expires_at does not exist"; fresh schema ok | D schema |
| A2-L1-06 double init / no cleanup | CONFIRMED runtime | P2 | P2 | runtime.py:314-327; memory_service.py:261-262; 2 init calls; store.close not called when service.initialize raises | D schema/runtime |
| A2-L1-07 PG test fixture DSN | CONFIRMED runtime | P2 | P2 (validation-harness, blocks PG proof for URI DSNs) | tests/conftest.py:82; URI DSN -> "database does not exist"; keyword DSN ok | C proof |
| A2-L1-08 cold-start oracle | CONFIRMED source; stronger than reported: pyproject filterwarnings does not escalate thread exceptions | P2 | P2 | test_shared_canonical_store.py (no is_alive / non-StoreError capture); pyproject.toml:153 | C proof |
PG baseline (keyword DSN): tests/conformance 86 passed, 26 skipped (all Redis). Not a pass verdict.

## Audit 3 — Layer 1 (l9-layer1-audit-16491ab, 14 findings; 3 duplicates, 11 novel)
Duplicates: F09,F10 = A2-L1-06; F11 = L1-002.
Repro: repro_a3.py, repro_a3_f01.py, repro_cto_xtenant.py
| ID | Verdict | Audit sev | CTO sev | Evidence | Lane |
|---|---|---|---|---|---|
| F01 search window | CONFIRMED runtime, all 3 stores (broader than claimed) | P2 | P1 | postgres_store.py:83-90,889-890; sqlite_store.py:797 (x20); in_memory_store.py:288-290 (x10, divergent); tagged record lost after 401 newer, no warning | C retrieval |
| F02 sqlite default | REFUTED as defect (ADR-072 permits SQLite locally; hosted requirement is ADR-097 readiness) | P2 | — | config/models.py; runtime.py | — |
| F03 no downgrade guard | CONFIRMED runtime PG16 | P2 | P2 | postgres_store.py:445-452; v10 db + v9 binary initializes silently | D schema |
| F04 thread conns survive close | CONFIRMED runtime PG16 | P2 | P2 | postgres_store.py:166 threading.local; 5 live conns after close() | D schema |
| F05 complete_deletion lacks capability | CONFIRMED vs ADR-036 2026-09-04 amendment ("covers every canonical mutation") | P2 | P2 | ports/record_store.py:413-428; outbox_worker.py:549 | D schema |
| F06 supersede by WRITE | CONFIRMED behaviour; DECISION REQUIRED | P2 | owner | memory_service.py:123,136,453-475; WRITE-only supersedes; MAINTAIN denied for same principal | — |
| F07 previous_state CAS | REFUTED: FOR UPDATE + CAS in-transaction, all 3 stores | P2 | — | postgres_store.py:703-717; sqlite_store.py:598; in_memory_store.py:317 | — |
| F08 PG not in CI | REFUTED: ci.yml PR lane has postgres:16 + DSN | P2 | — | .github/workflows/ci.yml:71-103 | — |
| F12 denied writes persist receipts | CONFIRMED runtime (50 denied -> 50 rows); ingress rate limit on write path not found | P3 | P3 | memory_service.py:385-401; rate_limiter used only in transport.py (outbound) | E security |
| F13 identity-only get_record | CONFIRMED; ESCALATED by CTO-A3-01 | P3 | P1 (with A3-01) | ports/record_store.py get_record(record_id); curation/procedural.py:79 | E security |
| F14 glob grants span separators | CONFIRMED runtime | P3 | P3 | authz/policy.py:44-45; team-* grants team-a/secret, team-[x] | A bounds/grammar |
| CTO-A3-01 cross-tenant read via memory.synthesize_procedures | CONFIRMED runtime: tenant-a with PROMOTE on own ns copied tenant-b content | — | P1 SECURITY | mcp_tools.py:1144-1156; curation/procedural.py:76-84 | E security |

## Pool (launched 2026-11-22 ~18:45Z, campaign layer1-memory-repair-v1)
| Lane | Session | Branch |
|---|---|---|
| SEC | session_013kCcgLPdZXrZynGL6goTAf | l1-repair/sec |
| SVC | session_013kCcgKmg6rG7nRzuhqGtw1 | l1-repair/svc |
| ADM | session_013kCcgPWdqPsAKFYB8TpaUX | l1-repair/adm |
| CON | session_013kCcgLcVyScfwi33K8Vjo7 | l1-repair/con |
| STO | session_013kCcgMHTmPKA4ArxjiK52s | l1-repair/sto |
| P   | session_013kCcgPjJppUyzcGcTxGZRU | l1-repair/p |
Merge order: SEC -> P -> ADM -> CON -> SVC -> STO. Follow-ons after merge: F13 caller migration + F01 receipt wiring -> SVC.

## Check-in 1 (2026-11-22 ~19:25Z)
PRs: SEC #148 a8eaead; ADM #149 0780389; P #150 8cd6613; SVC #151 ce254d2. CON ea2e138 local; STO 8+ commits local.
Shared blocker: required check "Analyze (central Core)" (org ruleset; only required check) fails on every PR: l9-ci-core@60f0ee9 tools/pr_expense_guard.py -> UNKNOWN_SCRIPT Repo.mk:67 `export L9_SUITE_PROFILE`, unresolved "$ROOT_REAL"/validation, ZERO_TESTS. PR #147 passed 2026-11-21 on older Core. -> OPERATOR.
CTO decisions sent: no new ADR numbers, dated amendments to single-owner ADRs (table in L1_path_lock.md); SonarCloud not required, not a blocker; P (c) one DUPLICATE receipt is the contract; STO F05 deferred (no scanner allowlist widening) -> follow-on after SVC (MemoryService delegator); STO keeps initialize() idempotent, no short-circuit (fixture drift repair stays green), single init owner in runtime; CON actor bounds receipts.py/maintenance.py -> follow-on after CON merges; SVC 7 existing test edits accepted as SVC-held.
F06 hook-lane conflict -> OPERATOR.
Mode evidence: all six report ACTIVE only in narration; asked for verbatim mode+digest.
Follow-ons queued: F13 callers + F01 receipt wiring (SVC, after STO+SEC); F05 (SVC then STO, after SVC); actor-bound alignment receipts.py+maintenance.py (after CON).
OPERATOR 2026-11-22 ~19:30Z: (1) Analyze (central Core) — "defer that scan it's already being fixed" -> external blocker, lanes hold for GATE, no Repo.mk/Core change. (2) F06 — strict MAINTAIN, no exception (hook principals cannot supersede; capsules accumulate).
21:06Z Core architect session_013kCcgM6ZRbf8UgCwVRXFtg: Core fix live (l9-ci-core 9564394, #360). CTO re-ran #148 Analyze: Repo.mk now parses; still fails REPO_TEST_FULL (Repo.mk:116-117 repo-test = whole-tree pytest) + UNKNOWN_SCRIPT pytest options -q / --cov-branch. Fix = make-v2 migration (.l9/repo-workflow.json facade make-v2 + test-fast phase, regenerated Makefile, repo-test-fast bounded selection). Paths Repo.mk, Makefile, .l9/repo-workflow.json: unowned; no open PR (L1/L2/#147) touches them. -> OPERATOR: owner.
