# Decisions and coordination ledger: Layer 2

Working log kept by the Layer 2 CTO (`session_013kCcgKxhNRUhG92WYHzfFa`). Times are
UTC. Later entries supersede earlier ones.

## 1. Operator decisions specific to Layer 2

| Date       | ID  | Decision                                                                                                                                                                                                                             | Effect                                                                                                                                                                                                                                |
| ---------- | --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2026-11-22 | D1  | Distill idempotency key becomes `distill:v2:<sha256(namespace, document digest, normalized sentence)>`, without line numbers. No compatibility window.                                                                               | Fixes X-02 (key over 300 chars aborted distillation mid-run) and X-03 (correcting line numbers would re-key). Sources distilled before the change produce one duplicate per sentence on first re-run; maintenance dedupe merges them. |
| 2026-11-22 | D2  | Automatic supersede never retires two records from the same source document (same `provenance.source_digest`), and never acts on a deterministic-extractor assertion, on either side, unless the source states its own `valid_from`. | Fixes M-01. Conflicting distilled documents are reported by reconcile, which changes nothing. Recorded in the ADR-075 amendment.                                                                                                      |
| 2026-11-22 | D3  | `/readyz` honours each projection target's `required` flag.                                                                                                                                                                          | An optional Graphiti outage no longer takes the canonical service out of rotation; a required target still does. ADR-097 amendment.                                                                                                   |
| 2026-11-22 | D4  | `memory.distill` reads only inside a configured ingest folder (symlinks resolved); on the HTTP transport with no folder it is disabled; local stdio principals keep working.                                                         | Fixes S-01. ADR-048 amendment.                                                                                                                                                                                                        |
| 2026-11-22 | (a) | The repo-wide make-v2 migration is owned by a Layer 2 lane.                                                                                                                                                                          | Superseded the same day: Layer 1 #157 published first and carried it; the Layer 2 lane was retired unpublished.                                                                                                                       |
| 2026-11-30 | —   | Every child finishes and pushes before its session is archived (relayed by the Layer 1 CTO).                                                                                                                                         | L2-r and L2-x archived; L2-m held (see §4).                                                                                                                                                                                           |

## 2. CTO decisions on lane questions

| Date       | Lane      | Question                                                                                                                                                                                                                          | CTO ruling                                                                                                                                                                                                                                 |
| ---------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2026-11-22 | X         | Three edits outside the lane paths: `server.py:119` wiring for the ingest root, a keyword-only `distill_ingest_root` parameter on `MCPToolApplication.__init__`, a fixture fix in `tests/unit/test_mcp_tool_key_error_mapping.py` | Approved. The fixture lacked a field the runtime declares (fixture defect, assertions unchanged). D4 reading confirmed: `local`, `stdio-local`, `stdio-human-door`, `stdio-agent-assertion` keep working without a root.                   |
| 2026-11-22 | X         | Audit 4 additions                                                                                                                                                                                                                 | CTO directive: five extra coordinate test vectors (same line, blank line, leading blanks, markdown, CRLF), X-06 hard-wrap fix in the same PR so the D1 re-key happens once, provider assertion derived from content or candidate rejected. |
| 2026-11-22 | M         | Reading of D2 (same source = `source_digest`; deterministic family excluded both as retired and as successor; no stated-`valid_from` field exists)                                                                                | Approved as written in the ADR-075 amendment; no new contract field.                                                                                                                                                                       |
| 2026-11-22 | R         | `tests/unit/test_active_memory_runtime.py` asserted `ready is False` for any down active target                                                                                                                                   | Test defect: it encoded the rule D3 replaced. Assertion made to follow the binding's `required` flag, both cases covered; the stale comment at `server.py:812-813` updated.                                                                |
| 2026-11-24 | P         | `tests/security/test_legacy_projection_erasure.py:561` asserted DELETED mid-race                                                                                                                                                  | Test defect: that state is reachable only through the concurrent claim P-02 forbids. One assertion changed to DELETION_PENDING; every end-state assertion kept.                                                                            |
| 2026-11-24 | P         | P-03 makes pending ingest never dead-letter                                                                                                                                                                                       | Accepted as fail-closed, with an added requirement: an operator-visible `projection_pending_ingest_overdue` warning once retries pass `outbox_max_attempts`, a test, and the ADR-074 note.                                                 |
| 2026-11-23 | L3 via L1 | XL-03 (`config/models.py` validator) and XL-07 (ADR-097 amendment) on files owned by #155 and #156                                                                                                                                | Stack as separate PRs, not folded in. Both merged as #168 and #169.                                                                                                                                                                        |

## 3. Cross-layer coordination (summary)

- **Before launch (2026-11-22).** The Layer 1 campaign's lane file map was taken from
  the Layer 1 CTO's transcript and checked against every Layer 2 lane; Lane P and R-04
  were gated on Layer 1 work in the same files.
- **Gate corrections.** Layer 1's "Lane E outbox" and "Lane D F05" became one lane
  (STO, #154) plus an F05 follow-on (SVC-2 #172, then STO #187). Lane P launched only
  after #187 merged, from `main` `12effc6`, with its exact hunks cleared by the Layer 1
  CTO. R-04 opened after #172.
- **Central CI.** "Analyze (central Core)" rejected every PR from 2026-11-22 19:15 to
  2026-11-23 18:14: Core parser and classifier gaps (fixed in l9-ci-core #360, #363,
  #364, reported by this CTO with exact repros), then repository-side whole-suite
  pytest on PR events (fixed by Layer 1 #157).
- **Merge train.** From 2026-11-24 the Layer 1 CTO merged for all three layers on the
  operator's instruction; this CTO supplied audited PR number, head and file list for
  each Layer 2 PR, and ran its own combined-tree integration (2,552, 2,568, 2,807 passed
  as `main` moved; one phase-6 failure each time, present on plain `main`).
- **Stall.** L2-x hit a weekly usage limit at 2026-11-24 22:25 with Lane P committed
  but unpublished; it resumed 2026-11-30 after reset and published #193.

## 4. Pool at close

| Agent | Session                            | State                                                                                                                                |
| ----- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| L2-x  | `session_013kCcgMNQgMJpA8TketBRRK` | Archived 2026-11-30 after reporting nothing unpushed or uncommitted                                                                  |
| L2-r  | `session_013kCcgNhc7C3nubtXzxRQrX` | Archived 2026-11-30 (nothing unpushed)                                                                                               |
| L2-m  | `session_013kCcgP2vxKgfS22YpurkTU` | Held: unpushed local commit `b885546` (retired L2-CI-MV2), shown to contain nothing beyond #157; awaits the operator's drop decision |
