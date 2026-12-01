# CTO and swarm operations brief: memory Layer 1

Governing contract: `governance/cto-mode/MODE.yaml`. Nothing here grants
authority by appearing here.

## 1. Pool record

| Lane | Session                            | Work merged                              | Final state                                                           |
| ---- | ---------------------------------- | ---------------------------------------- | --------------------------------------------------------------------- |
| SEC  | `session_013kCcgLPdZXrZynGL6goTAf` | #148                                     | archived; nothing unpushed                                            |
| SVC  | `session_013kCcgKmg6rG7nRzuhqGtw1` | #151, #172, #188                         | archived; nothing unpushed                                            |
| ADM  | `session_013kCcgPWdqPsAKFYB8TpaUX` | #149, #182, #175, #178, #179, #185, #186 | archived; nothing unpushed                                            |
| CON  | `session_013kCcgLcVyScfwi33K8Vjo7` | #153, #171                               | archived; nothing unpushed                                            |
| STO  | `session_013kCcgMHTmPKA4ArxjiK52s` | #154, #174, #187                         | archived; nothing unpushed                                            |
| P    | `session_013kCcgPjJppUyzcGcTxGZRU` | #150, #157, #165, #164                   | archived; offered phase-6 path fix not started (session brief item 2) |

Repositories: `Quantum-L9/l9-graphiti-memory` (write), `Quantum-L9/Cursor-Governance` (bootstrap).

## 2. How the swarm ran

- Six file-disjoint lanes with a path-lock register; each lane added tests only
  in `tests/regression/test_l1_<lane>_*.py`.
- ADR edits were dated amendments to single-owner ADRs, never new numbers, so no
  two lanes touched `docs/adr/README.md` or one ADR file.
- Follow-on work (F13 callers, F01 wiring, F05 two-step, actor bounds) went to
  the lane that owned the file, by `CTO ASSIGN`, after the blocking PR merged.
- Integration was always the CTO's: a disposable clone, the combined tree of
  every PR in the batch in merge order, real PostgreSQL 16 and Redis, then the
  merge. Totals per batch: 2748, 3062, 3110, 3117, 3202, 3208 passed, 0 PG skips.
- Merges used `stack_safe_merge.py --run` (merge-authority enforcement disabled),
  or a REST merge commit to keep a stack's ancestry (#180).

## 3. Cross-layer coordination

The operator made this CTO sole collision authority for Layers 1–3 and later
merge-train owner. Layer 2 was discovered from its open PRs before it
registered; Layer 3 registered and pre-cleared every path before publishing.
Shared files (`runtime.py`, `server.py`, ADR-075, make-v2 files) were each
sequenced or stacked with a `git merge-tree` check before clearance.

## 4. Proposed amendments

- A1. Path-lock register per repository as a MODE.yaml artifact, consulted
  before dispatch (friction F2).
- A2. Check-ins read child transcripts for questions and blockers first (F6).
- A3. Children push their branch at every green commit (F4).
- A4. A CTO's registers are persisted outside the scratchpad, and no CTO is
  archived before its end-session brief is published (F5).
- A5. Never retarget a stacked child; let GitHub retarget on parent merge (F3).

## 5. Keep

- Verifying every audit claim by repro before building a lane: three refutations
  saved three lanes.
- Combined-tree integration against real PostgreSQL before every merge batch.
- Dated ADR amendments instead of new ADR numbers.

## 6. Stop

- Running an unattended merge watcher while also restructuring stacks.
- Archiving any session before its work and brief are pushed.
