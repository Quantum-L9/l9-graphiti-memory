# Findings register: Layer 2 (base `16491ab`)

Every audit claim with the CTO's verdict, severity and evidence, as kept during the
campaign; later sections supersede earlier ones. Final disposition of every confirmed
row: **closed** by the PRs in the merge record at the end (#152, #155, #156, #183,
#193). Refuted rows were not changed.

Audits: A1 = Deep (layer2_audit_handoff), A2 = Opus (l9-layer2-audit-16491ab), A3 = Grok (layer2_memory_intelligence_audit).
Audit 4 = focused extraction audit (A4). Verification: CTO session, source reads at 16491ab plus SQLite runtime probes ([`repro/`](repro/)) and each audit's supplied regression tests ([`inputs/`](inputs/)). PostgreSQL, Neo4j and Graphiti were not run by the CTO; PostgreSQL was run by lane agents and the Layer 1 merge train.

| Reg ID                                                 | Sources                          | CTO sev             | Verdict                                    | Evidence                                                                                                                                                                                                                                   |
| ------------------------------------------------------ | -------------------------------- | ------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| X-01 line ranges                                       | A1 EXT-001, A2 L2-003            | P1                  | CONFIRMED, reproduced                      | extraction/atomic.py:31,110-116. Live via cli.py:559, mcp_tools.py:1136.                                                                                                                                                                   |
| X-02 distill key >300 aborts mid-run                   | A2 L2-004                        | P1                  | CONFIRMED, reproduced                      | distiller.py:95-99 embeds content; requests.py:48 max 300. Probe: ValidationError, 1 record committed, no receipt.                                                                                                                         |
| X-03 key embeds line coords                            | CTO-L2-01                        | P2 (fix obligation) | CONFIRMED                                  | Fixing X-01 changes keys; dedupe is key-based (admission/engine.py:71-73) → re-distill duplicates. Resolved together with X-02 by one key redesign.                                                                                        |
| X-04 written_count                                     | A1 EXT-003, A2 L2-007, A3 L2-001 | P2                  | CONFIRMED, reproduced, wider               | distiller.py:118. Dry run → 1; replay of duplicates → 2.                                                                                                                                                                                   |
| X-05 provider grounding                                | A1 EXT-002, A2 L2-005, A3 L2-002 | P2 latent           | CONFIRMED source-level                     | atomic.py:175,181-184. Substring grounding admits negation-stripped fragments; assertion/class/confidence ungrounded. No production caller constructs EvidenceBoundProviderExtractor.                                                      |
| M-01 auto-supersede of distinct true facts             | A2 L2-006                        | P1                  | CONFIRMED, reproduced                      | atomic.py:32-40 makes "X is Y" structured; planner.py:244-289 supersedes; distiller leaves valid_from default. Probe: "The deployment is scheduled for Monday" SUPERSEDED by "The deployment is complete" from the same document.          |
| M-02 run aborts on non-listed exception, no receipt    | A2 L2-012                        | P2                  | CONFIRMED source-level                     | maintenance/service.py:507 catches only StoreError/AuthorizationError/AdmissionError; save_maintenance_run at :541 outside finally.                                                                                                        |
| M-03 dedupe/refine keeps newest consent                | A2 L2-013                        | P2                  | CONFIRMED source-level (impact unexecuted) | service.py:191 consent=primary.consent; planner.py:124 dedupe groups by class+digest, no consent key.                                                                                                                                      |
| M-04 watermark drops failed actions                    | A3 L2-006                        | —                   | REFUTED                                    | Watermark is an upper bound only (service.py:83-111); re-eligibility is by applied digests (planner.py:555-557). Failed actions are re-planned.                                                                                            |
| P-01 orphan Graphiti episode on lifecycle race         | A2 L2-001, A3 L2-004 (part)      | P1                  | CONFIRMED source-level                     | outbox_worker.py:366-383 retire with name locator → graphiti_projection.py:324-365 raises not-found while queued → RETRY → retry hits :312 skip → DELIVERED, no link. Erase :491-500 noop → complete_deletion. Provider keeps memory:<id>. |
| P-02 no per-aggregate claim serialization              | A2 L2-002                        | P1 (multi-worker)   | CONFIRMED source-level                     | postgres_store.py:1255-1259 ORDER BY created_at FOR UPDATE SKIP LOCKED, no aggregate exclusion. Worker count in production: UNKNOWN.                                                                                                       |
| P-03 not-yet-ingested vs absent share one retry budget | A3 L2-004                        | P2                  | CONFIRMED source-level                     | Retire/erase with an existing name-locator link while ingest pending → RETRY → DEAD (outbox_worker.py:569-575). A3's "always dead-letters" is wrong for the project-race path (that one ends DELIVERED, see P-01).                         |
| R-01 readiness ignores target required flag            | A2 L2-011                        | P2                  | CONFIRMED source-level                     | runtime.py:149-161 required=projection_selected; bindings carry required (projections/runtime.py:55, contracts.py:83).                                                                                                                     |
| R-02 per-namespace graph hit starvation                | A2 L2-010                        | P2                  | CONFIRMED source-level                     | graphiti_projection.py:494,588 limit//len(namespaces), serial calls.                                                                                                                                                                       |
| R-03 record_id regex over content/fact                 | A2 L2-009                        | P3                  | CONFIRMED source-level                     | graphiti_projection.py:33,453-457. In-namespace ranking influence only; hydration still filters.                                                                                                                                           |
| R-04 planner receipt + sort tie-break                  | A2 L2-014, A3 L2-005             | P3                  | CONFIRMED source-level                     | retrieval/planner.py:165-169 marks lexical/temporal succeeded on store success; :301-304 no record_id tie-break.                                                                                                                           |
| R-05 budget truncation silent                          | A2 L2-015                        | P3                  | CONFIRMED source-level                     | retrieval/budget.py:78-81.                                                                                                                                                                                                                 |
| G-01 episode identity law contradiction                | A3 L2-003                        | —                   | REFUTED as contradiction                   | Adapter maps memory:<record_id> → record_id (neo4j_graph_templates.py:55-58); unresolved ids pass through and fail closed in the linker. Residual stale docstring → G-02.                                                                  |
| G-02 stale docstring + lexical support truncation      | A2 L2-016, A3 L2-003 residual    | P3                  | CONFIRMED source-level                     | graph/evidence.py:13; neo4j_graph_templates.py:129-130 ORDER BY support [..50] before canonical filter (support_limit=50, neo4j_graph_intelligence.py:286).                                                                                |
| S-01 memory.distill reads any server path              | A2 L2-008                        | P2                  | CONFIRMED source-level                     | mcp_tools.py:1133-1140; registered tool :474/:587. Admin-only; OAuth refuses admin grants (authz/oauth.py:596-598); signed-agent grants can carry admin.                                                                                   |

## Audit 4 (L2 Extraction P1 Focused) — folded 2026-11-22 into Lane X by CTO DIRECTIVE

| Reg ID   | A4 adds                                                                                                           | Verdict                                                                                             |
| -------- | ----------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| X-01     | +test vectors: leading blanks, markdown, CRLF; 7/18 candidates wrong; persisted wrong range on in-memory + SQLite | CONFIRMED (adds vectors)                                                                            |
| X-03     | reproduced: corrected coords → ['duplicate','admitted'] second active record                                      | CONFIRMED (already D1)                                                                              |
| X-05     | planner proposes SUPERSEDE of grounded record from ungrounded provider assertion (planned, not applied)           | CONFIRMED source-level; stays P2 latent (no production caller)                                      |
| X-06 NEW | `\n+` splits hard-wrapped sentences into non-atomic fragments (atomic.py:31)                                      | CONFIRMED (regex run) — P2, Lane X same PR                                                          |
| baseline | "14 unit failures on main"                                                                                        | REFUTED: env (py3.14, no extras); 94 passed under uv --frozen --extra dev --extra server at 16491ab |

Totals (A1–A3): 21 claim rows, 19 confirmed (3 runtime-reproduced, 1 latent), 2 refuted (M-04, G-01). With A4: 20 confirmed (adds X-06), 3 refuted (adds the A4 baseline claim).

## Layer 1 collision map (campaign layer1-memory-repair-v1; live: PR #148 = curation/procedural.py + 1 test)

| L2 item      | Files                                                                                                  | Layer 1 owner touching same file                                                                   | Rule                                                      |
| ------------ | ------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| X-\*, S-01   | extraction/\*.py, mcp_tools.py:1133-1140                                                               | L1 E planned mcp_tools.py:1144-1156 (adjacent)                                                     | Disjoint hunk; merge-tree at publish.                     |
| M-\*         | maintenance/\*.py                                                                                      | none                                                                                               | Free.                                                     |
| P-01..03     | outbox_worker.py, graphiti_projection.py (remove path), postgres_store.py/sqlite_store.py claim_outbox | L1 E owns outbox_worker.py (F13); L1 D owns postgres_store.py + complete_deletion capability (F05) | GATED: start after L1 E outbox change and L1 D F05 merge. |
| R-01         | runtime.py:125-176                                                                                     | L1 D owns runtime.py:314-327                                                                       | Disjoint hunk.                                            |
| R-04         | retrieval/planner.py:155-169                                                                           | L1 C (search_records / SearchReceipt), L1 E retrieval callers                                      | GATED on L1 C merge.                                      |
| R-02/R-03    | graphiti_projection.py search paths                                                                    | none (L2 P-lane shares file, disjoint hunks)                                                       | Free.                                                     |
| G-02         | graph/evidence.py:13 docstring, neo4j templates                                                        | L1 E moves graph/ get_record callers (evidence.py:113)                                             | Docstring hunk disjoint; templates free.                  |
| PG witnesses | tests                                                                                                  | L1 P owns tests/conftest.py                                                                        | Consume L1 P harness; never edit conftest.py.             |

## Merge record (2026-11-24, merge train run by CTO - Memory Layer 1 on operator instruction; combined tree 3062 tests vs PostgreSQL per L1 CTO)

| PR        | Lane | Merge SHA        | Closes                                                |
| --------- | ---- | ---------------- | ----------------------------------------------------- |
| #152      | M    | fe8f6c8 (squash) | M-01, M-02, M-03 (+ ADR-075 D2 amendment)             |
| #155      | X    | ce2aee4          | X-01..X-06, S-01 (+ ADR-048 D1/D4)                    |
| #156      | R    | 96693f6          | R-01, R-02, R-03, R-05, G-02 (+ ADR-097 D3)           |
| #157 (L1) | —    | 483e8e7          | make-v2 / bounded CI (L2-CI-MV2 retired as duplicate) |

Open: Lane P (P-01..P-03) gated on F05 (L1 SVC-2 then STO); R-04 gated on L1 retrieval/planner.py edits; phase6 hardening test failing on main since #147 (owner decision pending); uncovered audit scope (recall benchmark, Neo4j template confinement/GDS cleanup, maintenance concurrency, outbox lease fencing / provider dedupe).
Branch cleanup: delete fix/l2-x-extraction-integrity and lane-r/retrieval-readiness-graph-support after L3 #168/#169 merge.

## Merge record, final (2026-11-30)

| PR   | Lane     | Merge     | Closes                                               |
| ---- | -------- | --------- | ---------------------------------------------------- |
| #152 | M        | `fe8f6c8` | M-01, M-02, M-03; ADR-075 amendment (D2)             |
| #155 | X        | `ce2aee4` | X-01..X-06, S-01; ADR-048 amendment (D1, D4)         |
| #156 | R        | `96693f6` | R-01, R-02, R-03, R-05, G-02; ADR-097 amendment (D3) |
| #183 | R (R-04) | `40e0c60` | R-04                                                 |
| #193 | P        | `1c18d4f` | P-01, P-02, P-03; ADR-074 amendment                  |

Layer 1 merge train integration before #193: `main` + #193 at `3170b1e` on PostgreSQL 16
and Redis, 3246 passed, 0 failed, 0 PostgreSQL skips, 1 deselected (phase-6 `/tmp`
checkout artifact).
