# Memory Layers 1–3 repair: standalone handoff

This folder is the complete handoff for three campaigns that ran together on this
repository from 2026-11-22 to 2026-11-30. A reader who has only this repository
should be able to understand what was found, what was decided, what shipped, how it
was verified, and what is still owed, without opening any agent session.

| Campaign                                    | CTO session                        | Folder               |
| ------------------------------------------- | ---------------------------------- | -------------------- |
| `layer1-memory-repair-v1`                   | `session_013kCcgMyuNJYE2u7kPp8pXt` | [`layer1/`](layer1/) |
| `layer2-memory-intelligence-repair-v1`      | `session_013kCcgKxhNRUhG92WYHzfFa` | [`layer2/`](layer2/) |
| `layer3-memory-agent-interaction-repair-v1` | `session_013kCcgPdPdsxF1gU2ULgwmG` | [`layer3/`](layer3/) |

The Layer 1 CTO was also the operator-appointed collision authority and, from
2026-11-24, merge-train owner for all three layers.

## 1. Where things stand

| Item                 | State                                                                                                                                   |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `main` at close      | `1c18d4f` (#193)                                                                                                                        |
| Last integration run | `main` + #193 on PostgreSQL 16 and Redis: 3246 passed, 0 failed, 0 PostgreSQL skips, 1 deselected (see open item 2)                     |
| Campaign code        | All lane PRs merged; no campaign PR open                                                                                                |
| Child sessions       | All archived after reporting nothing unpushed, except Layer 2 child L2-m (open item 1)                                                  |
| Governance copies    | The three end-session briefs are also on Quantum-L9/Cursor-Governance `main` (#1191, `35161cf`), `docs/end-session-briefs/2026-11-30-*` |

## 2. Open items and decisions still owed by the operator

1. Layer 2 child L2-m holds an unpushed commit `b885546` on local branch `l2-ci/make-v2-facade`. It contains nothing beyond #157 (verified file by file). Decision: drop it, then archive L2-m.
2. `tests/regression/test_phase6_operator.py::test_pack_adversarial_hardening_suite_passes` fails when the repository is checked out under `/tmp` and passes from another path. Environment-dependent test defect; not fixed. Decision: fix, or keep recorded.
3. Remote branches `l3/adp-3` and `l3/ses` remain. Deleting them needs operator authorization.
4. Further Layer 3 follow-ons (XL-06, redis-py 5.x reconnect check): see [`layer3/`](layer3/).
5. By design, not a defect: grant globs still span `/` (`team-*` covers `team-a/secret`); documented in ADR-006 (F14).

## 3. Operator decisions recorded during the campaigns

| Date       | Decision                                                                                                 |
| ---------- | -------------------------------------------------------------------------------------------------------- |
| 2026-11-22 | F06: any non-empty `supersedes` requires MAINTAIN on the namespace, no exception                         |
| 2026-11-22 | Six concurrent coding agents allowed, overriding the five-agent cap, on condition of file-disjoint lanes |
| 2026-11-22 | Required Core `Analyze` failure deferred to the Core team                                                |
| 2026-11-22 | make-v2 repository migration owned by Layer 1 lane P (#157)                                              |
| 2026-11-23 | CI PR lane bounded; the full suite runs on schedule and dispatch                                         |
| 2026-11-23 | Core references pinned to `ff4d6c9a # v2`; all GitHub Actions SHA-pinned; Dependabot added               |
| 2026-11-23 | L9-Ops-MCP retired as drift; not part of this repository's CI                                            |
| 2026-11-24 | Layer 1 CTO owns the merge train for all three layers                                                    |
| 2026-11-24 | No campaign is closeable while any PR is red                                                             |
| 2026-11-24 | #166 (unregistered Cursor PR on Layer 3 files) closed; superseded by Layer 3 ADP-27 (#184)               |
| 2026-11-30 | Children finish and push before their session is archived                                                |
| 2026-11-30 | All briefs, receipts, specs and decisions published here as one standalone handoff                       |

Each layer folder records the decisions specific to it.

## 4. How to re-verify

The CTO's integration recipe, run before every merge batch:

1. Build the combined tree in a disposable clone: fetch `main` and every PR head, merge in merge order.
2. Start PostgreSQL 16 and Redis locally.
3. Run, with `L9_MEMORY_TEST_POSTGRES_DSN` (keyword DSN) and `L9_MEMORY_TEST_REDIS_URL` set:
   `pytest -q tests/unit tests/regression tests/security tests/conformance tests/integration tests/external_runtime`
4. Require 0 failures and 0 skips that name PostgreSQL. Redis, Neo4j and optional-SDK skips are expected without those services.

Per-finding repro scripts for Layer 1 are in [`layer1/repro/`](layer1/repro/).

## 5. Layout

Each `layerN/` folder holds:

| File                            | Content                                                                                     |
| ------------------------------- | ------------------------------------------------------------------------------------------- |
| `SESSION_BRIEF.md`              | outcome, shipped PRs with merge SHAs, live state, open items                                |
| `GOVERNANCE_FRICTION_BRIEF.md`  | friction met and the fix proposed for each                                                  |
| `CTO_SWARM_OPERATIONS_BRIEF.md` | pool record (each child session, lane, PRs, final state) and proposed protocol amendments   |
| `CLOSE_OUT_RECEIPT.md`          | `session_debt.py handoff` receipt at close                                                  |
| `CAMPAIGN_SPEC.md`              | the campaign as compiled: manifest, objective, non-goals, lanes, constraints, done-criteria |
| `lane-briefs/`                  | the brief each child agent was launched with                                                |
| other registers                 | findings, arbitration and decision ledgers kept by that CTO                                 |

`layer1/inputs/` holds the three external audits the campaign verified. Script files
in `inputs/` and `repro/` carry a `.txt` suffix so they are archived, not linted or
run; contents are unchanged, so an audit's `SHA256SUMS` names the file without the
suffix.

These documents are records, not authority. Binding rules live in `AGENTS.md`,
`docs/adr/` and the governance law they cite.
