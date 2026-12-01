# Session brief: Memory Layer 3 agent-interaction repair

| Field           | Value                                                                                          |
| --------------- | ---------------------------------------------------------------------------------------------- |
| Repository      | `Quantum-L9/l9-graphiti-memory` (branch `main`)                                                |
| CTO session     | `session_013kCcgPdPdsxF1gU2ULgwmG` (Claude Code cloud, `/lcto` CTO mode)                       |
| Coordinator     | CTO - Memory Layer 1 (`session_013kCcgMyuNJYE2u7kPp8pXt`), owner of cross-layer anti-collision |
| Period          | to 2026-11-30 (UTC)                                                                            |
| Swarm           | 5 coding agents (lanes ADP, SES, GATE, MCP, XL), all archived, none with unpushed work         |
| `main` at close | `8687248` (#184, ADP-27)                                                                       |
| Hand-off        | to L CTO; this campaign has converged                                                          |

## 1. Outcome

Three Layer 3 audits (agent-memory interaction surface) were verified, de-duplicated
and compiled into one campaign pack: 84 audit IDs became 58 work items. Every in-scope
item is merged or closed with a recorded reason.

Operator decisions taken before launch:

| ID  | Decision                                                                                    |
| --- | ------------------------------------------------------------------------------------------- |
| D1  | Enforce group policy (D1′ option A chosen at pack hardening)                                |
| D2  | The store issues and checks leases atomically (Redis Lua compare-and-set)                   |
| D3  | Gate fails closed, with a receipt                                                           |
| D4  | MCP tool failures return `isError`; `remote_client` updated in the same PR                  |
| D5  | Key encoding changes without a migration                                                    |
| D6  | The human door stays a documented presence flag                                             |
| D7  | Plaintext HTTP refused only to public hosts (TS client 3.0.1), so agent access is unchanged |

Operator rule for every fix: surgical, and no fix may create follow-on fixes.

## 2. Shipped PRs

| PR   | Lane              | Merge SHA                | Note                                                         |
| ---- | ----------------- | ------------------------ | ------------------------------------------------------------ |
| #158 | GATE              | `4f2dd46`                | Gate fail-closed receipts                                    |
| #159 | MCP               | `6f68e8e`                | MCP `isError` results + `remote_client`                      |
| #160 | ADP-1             | `addeb23`                | Adapter tranche 1                                            |
| #161 | ADP-2             | `036db26` (squash)       | Squash broke the stack above it; see friction F1             |
| #167 | XL-08             | `75c7b79`                |                                                              |
| #168 | XL-03             | `39b0959`                |                                                              |
| #169 | XL-07             | `9bdc3be`                |                                                              |
| #170 | XL-02             | `95865b2`                |                                                              |
| #180 | ADP-3 (republish) | `3ddb951` (merge commit) | Identical tree to closed #162, without commit `4153e73`      |
| #181 | SES (republish)   | `e66e301`                | Identical tree to closed #163, without commit `4153e73`      |
| #184 | ADP-27            | `8687248`                | Replaces Cursor PR #166; caps presence at the lease's expiry |

Closed without merge: #162 and #163 (superseded by #180 and #181), #166 (closed by
the Layer 1 CTO with a comment crediting its author; its defect is fixed by #184
without reopening A-10).

Closed with no code: XL-01, XL-05. Dropped by the operator: XL-04. Follow-on, not in
this campaign: XL-06 (follows from D1′ option A). Out of scope: G-07, S-01, SDK-003.

## 3. Live state at close

| Item                                         | State                                                                                                                         | Evidence                      |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| `main`                                       | `8687248`                                                                                                                     | git, 2026-11-30               |
| Full suite on `main`, this container         | 3150 passed; ruff and mypy clean; 1 failure, `tests/regression/test_phase6_operator.py`, container-only (passes in `main` CI) | local run                     |
| Integration against PostgreSQL (Layer 1 run) | 3121 passed                                                                                                                   | Layer 1 CTO report            |
| Children                                     | 5 of 5 archived, none with unpushed work                                                                                      | child transcripts             |
| Branches left on the remote                  | `l3/adp-3` (`45739ec`), `l3/ses` (`c545f5e`); their work is merged as #180 and #181                                           | deletion refused by guardrail |

## 4. Open items

1. Delete `l3/adp-3` and `l3/ses`. Needs operator authorization
   (`L9_GIT_DESTRUCTIVE_AUTHORIZED=<reason>`); agents never set it.
2. Flaky Layer 1 test `tests/regression/test_l1_sto_f04_postgres_connection_close.py`
   (race on `pg_stat_activity`), noted by lane XL and seen on #160. **Closed:** fixed by
   Layer 1 STO in #174 (`a5cf163`, 2026-11-24; bounded poll, strict assert). Correction by the
   Layer 1 CTO.
3. `tests/regression/test_phase6_operator.py` fails only in the cloud container (a
   `/tmp` checkout assumption). Operator decision listed in the Layer 1 receipt.
4. Residual risk, not tested: redis-py 5.x reconnect behaviour under the new Lua CAS path.
5. Residual nit: trailing-newline residual at `deployment.py:64`.
6. Tests skipped for environment reasons (PostgreSQL, the SDK) in this container; the
   Layer 1 PostgreSQL run covers the PostgreSQL set.
7. XL-06 follow-on (group policy option A consequences).

## 5. Decisions the operator owes

- Authorize deletion of `l3/adp-3` and `l3/ses`.
- Whether to schedule XL-06 as its own campaign.
