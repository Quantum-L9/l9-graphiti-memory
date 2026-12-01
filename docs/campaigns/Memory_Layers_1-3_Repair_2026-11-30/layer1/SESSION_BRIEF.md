# Session brief: memory campaign "Layer 1 memory repair"

| Field             | Value                                                                                                                                                                 |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Campaign          | `layer1-memory-repair-v1`                                                                                                                                             |
| Repository        | `Quantum-L9/l9-graphiti-memory` (branch `main`)                                                                                                                       |
| CTO session       | `session_013kCcgMyuNJYE2u7kPp8pXt` (Claude Code cloud, `/lcto` CTO mode)                                                                                              |
| Period            | 2026-11-22 to 2026-11-30 (UTC)                                                                                                                                        |
| Base              | `main@16491ab` (package `l9-graphite-memory` 3.1.0)                                                                                                                   |
| `main` at close   | `1c18d4f` (#193)                                                                                                                                                      |
| Swarm             | 6 coding agents (Opus 5.5, medium effort), all archived after their work merged                                                                                       |
| Extra role        | Operator-appointed collision authority, and from 2026-11-24 merge-train owner, for Layers 1, 2 and 3                                                                  |
| Sibling campaigns | `layer2-memory-intelligence-repair-v1` (CTO `session_013kCcgKxhNRUhG92WYHzfFa`), `layer3-memory-agent-interaction-repair-v1` (CTO `session_013kCcgPdPdsxF1gU2ULgwmG`) |

## 1. Outcome

Three external audits of the Layer 1 memory foundation were verified by
reproduction before any lane started: 27 claims, 22 confirmed, 3 refuted
(A3-F02 SQLite default, A3-F07 previous-state CAS, A3-F08 PostgreSQL absent from
CI), 1 operator-decided (F06), 1 open proof obligation (PostgreSQL commit,
rollback and restart). The CTO found one further P1: CTO-A3-01, a cross-tenant
read through `memory.synthesize_procedures`.

Every confirmed item is fixed on `main` and has a regression test.

| Lane | Delivered                                                                                                                                                                                                                                                                 | PRs                                      |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| SEC  | CTO-A3-01: procedural synthesis refuses source records outside the caller's tenant and namespace                                                                                                                                                                          | #148                                     |
| P    | PostgreSQL proof harness (DSN composition, cold-start oracle, atomic rollback, idempotency across clients, durability across reopen); make-v2 facade and bounded CI PR lane; Core refs pinned to `ff4d6c9a # v2`, actions SHA-pinned, Dependabot; phase-6 manifest digest | #150, #157, #165, #164                   |
| ADM  | L1-003 policy version on decisions; L1-005 normalized-empty content rejected; Dependabot compatibility reviews and one combined CodeQL v4 PR                                                                                                                              | #149, #182, #175, #178, #179, #185, #186 |
| CON  | Idempotency key minimum length; one namespace length; actor and audit-subject bounds aligned (401); namespace grammar rejects glob metacharacters                                                                                                                         | #153, #171                               |
| SVC  | F06 supersede needs MAINTAIN; L1-001 opaque operation key; L1-002 key presence rule; L1-004 dry-run warning; F12 bounded denial receipts; F13 tenant-scoped reads in callers; F01 truncation signal wired                                                                 | #151, #172, #188                         |
| STO  | F01 search window across all three stores; A2-L1-05 column-before-index DDL; F03 downgrade guard; F04 connection close; L1-06 single init owner; F05 `complete_deletion` takes the write capability; F04 test race fixed                                                  | #154, #174, #187                         |

Verification: before each merge batch, the CTO ran the combined tree against a
real PostgreSQL 16 (and Redis where present) in a disposable clone. Final run
`main` + #188: 3208 passed, 0 failed, 0 PostgreSQL skips, one test deselected
(see open item 2). Every audit repro was re-run on merged `main` and no longer
reproduces.

## 2. Merge train (all three layers)

The operator appointed this CTO to run the merge train for Layers 1, 2 and 3 on
2026-11-24. Merged in that capacity, besides the Layer 1 PRs above: Layer 2
#152, #155, #156, #183, #193; Layer 3 #158, #159, #160, #161, #167, #168, #169, #170,
#180, #181, #184. #162 and #163 were closed and republished as #180 and #181
after the incident in the operations brief. #166 (an unregistered Cursor PR on
Layer 3 files) was closed as superseded by #184. #176 and #177 were closed as
superseded by #182.

## 3. Live state at close

| Item                                | State                                                                                                           |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| `main`                              | `1c18d4f` (#193), all required checks green                                                                     |
| Layer 1 lanes                       | All merged; six child sessions archived, each reported nothing unpushed                                         |
| Layer 3 lanes                       | All merged; five child sessions archived, each reported nothing unpushed                                        |
| Layer 2 lane P (projection erasure) | Merged as #193 (`1c18d4f`) after integration of `main` + #193: 3246 passed, 0 failed, 0 PostgreSQL skips        |
| Layer 2 child L2-m                  | Holds unpushed `b885546`; confirmed to contain nothing beyond #157. Kept until the operator decides on the drop |
| SonarCloud                          | Cancelled on `main` and PRs; not a required check                                                               |

## 4. Open items and decisions owed

1. Layer 2 child L2-m: operator decision owed on dropping `b885546` (nothing unique; duplicates #157).
2. One phase-6 test (`tests/regression/test_phase6_operator.py::test_pack_adversarial_hardening_suite_passes`) fails when the repository is checked out under `/tmp` and passes from `/root`. Classified as an environment-dependent test defect; not fixed. Operator decision owed: reopen lane P or assign fresh.
3. Remote branches `l3/adp-3` and `l3/ses` remain; deletion needs operator authorization.
4. A temporary clone `/root/cto-integ-phase6` was left in the CTO container; the guardrail refused its removal. It disappears with the container.
5. Open PRs outside the campaign: #189, #190 (Dependabot), #191, #192 (operator's).
6. F14 by design: grant globs still span `/` (`team-*` covers `team-a/secret`); documented in ADR-006, not changed.

## 5. Operator decisions recorded

- F06: strict MAINTAIN for any non-empty `supersedes`, no exception (2026-11-22).
- Six concurrent agents, overriding the five-agent cap, on condition of file-disjoint lanes (2026-11-22).
- Core `Analyze` failure deferred to the Core team; then the repo-side make-v2 fix given to lane P (2026-11-22/23).
- CI PR lane bounded, full suite on schedule (2026-11-23).
- Core refs pinned to `ff4d6c9a # v2`, actions SHA-pinned, Dependabot added; L9-Ops-MCP retired as drift (2026-11-23).
- CTO owns the merge train for all three layers (2026-11-24); campaign not closeable while any PR is red (2026-11-24).
- Children finish and push before archive (2026-11-30).
