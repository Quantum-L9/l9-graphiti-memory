# Campaign spec: `layer2-memory-intelligence-repair-v1`

As compiled by the Layer 2 CTO on 2026-11-22, with the in-campaign amendments it
recorded (Lane P gate correction, L2-CI-MV2). Kept as written; outcomes are in
[`SESSION_BRIEF.md`](SESSION_BRIEF.md) and [`FINDINGS_REGISTER.md`](FINDINGS_REGISTER.md).
Operator approval of D1–D4 and launch of X, M, R: 2026-11-22 19:01 UTC.

Later amendments not in the original text: X-06 (hard-wrapped sentences) folded into
Lane X from audit 4; R-04 gated, then opened 2026-11-24 after Layer 1 #172; L2-CI-MV2
retired unpublished as a duplicate of Layer 1 #157; Lane P launched 2026-11-24 from
main `12effc6` after Layer 1 #187 (F05).

## MANIFEST

- Target `Quantum-L9/l9-graphiti-memory`, base `main@16491abad7e52f7d84f5a97c56101c314750d7cc` (3.1.0). Each lane starts from fetched `origin/main`.
- Inputs: audits A1 (Deep), A2 (Opus), A3 (Grok); merged register `FINDINGS_REGISTER.md` (19 confirmed, 2 refuted).
- Authority: Cursor-Governance CANONICAL_LAW → surface_profile → target AGENTS.md (10 protected invariants) → target docs/adr (ADR-048, 071, 073, 074, 075, 084, 085, 087, 091, 093, 097).
- CTO composition digest: sha256:9c159475edeb9a71b50242f51169675a8badd8a897ea9bf83fdda3eb236c6df4.
- Sibling campaign: layer1-memory-repair-v1 (session_013kCcgMyuNJYE2u7kPp8pXt). Collision map in register.
- L9-Ops-MCP kernels: UNKNOWN (not in session scope).

## OBJECTIVE

Close every confirmed Layer 2 defect (extraction, maintenance, projection erasure, retrieval/readiness, graph support). Each closure: regression test failing at 16491ab, passing at fix; SQLite + in-memory; PostgreSQL via Layer 1 harness where canonical persistence is claimed.

## NON-GOALS

- No Layer 1 file hunks: contracts/, authz/, admission/, memory_service.py, record_store.py, search_records, tests/conftest.py, runtime.py init block, complete_deletion signature.
- No LLM dependency, no new store, no Dockerfile/compose/deploy edits. No merges.

## LANES (4 agents; pool ≤5)

### Lane X — Extraction integrity (free to start)

Owns extraction/atomic.py, extraction/distiller.py, mcp*tools.py `_distill` only, new tests/regression/test_l2_x*\*.py.
X-01 offsets-based line coords; X-02+X-03 key `distill:v2:<sha256(namespace|source_digest|normalized content)>` + per-candidate ValidationError into rejected_items (decision D1); X-04 written_count from committed status and not dry_run, plus replay/duplicate counts; X-05 provider assertion grounded in excerpt or dropped, content must be full clause/excerpt, confidence capped below deterministic; S-01 ingest-root confinement (decision D4).

### Lane M — Maintenance safety (free to start)

Owns maintenance/planner.py, maintenance/service.py, new tests.
M-01 supersede eligibility (decision D2); M-02 per-action Exception capture + receipt saved in finally; M-03 refuse dedupe/refine when consents differ. ADR-071/075 amendment for D2.

### Lane P — Projection erasure (GATED — corrected 2026-11-22 by L1 CTO: on L1 STO PR #154 merged AND the F05 follow-on merged (SVC MemoryService delegator, then STO store signature + outbox_worker switch, after #151 and #154). L1 CTO notifies + merge-tree checks exact hunks before launch. graphiti_projection.py: sequence after L2 #156 merges.)

Owns services/outbox_worker.py project/retire/erase branches, graphiti_projection.py remove path (`_resolve_episode_uuids`, `_delete_projected`), claim_outbox in both stores (coordinate hunk with L1 D via CTO).
P-01 persist pending link before provider call (or keep obligation on post-race retire failure); P-02 per-aggregate exclusion in claim (skip aggregates with PROCESSING); P-03 pending-ingest classified retryable distinct from rejection; DEAD never reports erased. ADR-074/084 amendment.

### Lane R — Retrieval, readiness, graph support (R-02/R-03/R-05/G-02/R-01 free; R-04 GATED on L1 Lane C merge)

Owns graphiti_projection.py search paths, retrieval/budget.py, retrieval/planner.py strategy bookkeeping + sort, runtime.py readiness block, neo4j_graph_templates.py support query, graph/evidence.py docstring.
R-01 required from binding (decision D3); R-02 multi-group call + global cap; R-03 metadata/episode-name identity only; R-04 accurate strategies + record_id tie-break; R-05 truncated warning + dropped count; G-02 docstring + canonical-state-aware support selection.

### Lane L2-CI-MV2 — make-v2 facade migration (operator option (a), 2026-11-22; CTO ASSIGN to L2-m session_013kCcgP2vxKgfS22YpurkTU)

Owns .l9/repo-workflow.json, generated Makefile, Repo.mk (repo-test-fast bounded). Clears REPO_TEST_FULL for all repo PRs (L1 + L2). Layer 1 CTO notified to keep those files out of L1 lanes. Core UNKNOWN_SCRIPT (-q, --cov-branch) reported to Architect - CI Core.

## OWNER DECISIONS (batched, pre-launch)

- D1 distill key v2 drops line coords; previously distilled sources re-distilled once may create duplicates that Lane M's dedupe collapses. Recommend: accept.
- D2 M-01 policy. Recommend: exclude same-source_digest pairs from auto-supersede AND require explicit source valid_from for deterministic-extractor assertions.
- D3 /readyz honours binding.required (optional Graphiti outage no longer pulls canonical service). Recommend: accept.
- D4 S-01: confine memory.distill to configured ingest root; disabled when unset on HTTP transport. Recommend: accept.

## CONSTRAINTS

AGENTS.md invariants 1–10; MemoryService sole canonical write path; rule 95 test integrity, zero PG skips where PG is claimed; publish via `PR_REMEDIATE=0 make pr`; children report by transcript only.

## DONE-CRITERIA

All confirmed register rows closed with fail-before/pass-after tests; refuted rows recorded; CTO integration run on merged tree; register updated with merge SHAs.
