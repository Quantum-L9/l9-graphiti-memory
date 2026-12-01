# CTO and swarm operations brief: Memory Layer 3

Governing contract: `governance/cto-mode/MODE.yaml`. Amendments below are proposals;
none grants authority by appearing here.

## 1. What the CTO did

| Duty             | How it ran                                                                                                    |
| ---------------- | ------------------------------------------------------------------------------------------------------------- |
| Intake           | Three audits read one at a time; 84 audit IDs verified against the code, merged into 58 work items            |
| Pack hardening   | Campaign pack audited and revised once before launch; operator rule "surgical, no follow-on fixes" applied    |
| Anti-collision   | Every launch and every publish checked with the Layer 1 CTO, who owns cross-layer collision; never Layer 2    |
| Lane design      | Five lanes, disjoint paths; stacking used where an item depended on an open PR (operator: stack, do not wait) |
| Dispatch         | `create_session`; child prompt carried the CTO preamble plus the lane brief                                   |
| Reading children | `list_events` / `get_session` on `CTO-STATUS`, `CTO-QUESTION`, `CTO-BLOCKER` lines                            |
| Merge            | Under operator instruction, via the Layer 1 CTO's merge train                                                 |

## 2. Pool record

| Lane | Session                            | Scope                                    | Final state                | PRs                                  |
| ---- | ---------------------------------- | ---------------------------------------- | -------------------------- | ------------------------------------ |
| ADP  | `session_013kCcgKpyHoRZaFzNiry6wQ` | Adapter, leases, presence, Redis Lua CAS | archived, nothing unpushed | #160, #161, #180 (#162 closed), #184 |
| SES  | `session_013kCcgNwayqkAvQzc7WcPXR` | Session / awareness                      | archived, nothing unpushed | #181 (#163 closed)                   |
| GATE | `session_013kCcgNHq8PZmtHxLx6hHVQ` | Gate fail-closed receipts                | archived, nothing unpushed | #158                                 |
| MCP  | `session_013kCcgPjncFjXiiKrfCBuNq` | MCP `isError`, `remote_client`           | archived, nothing unpushed | #159                                 |
| XL   | `session_013kCcgMJBgFurE3TN78pTfM` | Cross-layer items XL-01..08              | archived, nothing unpushed | #167, #168, #169, #170               |

## 3. Operator approval cost

| Approval                                    | What it paid for                      |
| ------------------------------------------- | ------------------------------------- |
| D1–D5 (one message)                         | Design decisions the audits left open |
| Pack hardening with D6/D7 and surgical rule | Locked scope before launch            |
| "launch and own the swarm"                  | Launch                                |
| "stack, don't wait"                         | Unblocked dependent lanes             |
| "drop it (XL-04), stack, finish"            | Final scope                           |
| Still owed: branch deletion                 | `l3/adp-3`, `l3/ses`                  |

## 4. Protocol amendments proposed

1. **Merge method for stack parents.** A CTO-run stack records parent links so a
   retarget cannot turn a parent into a squash candidate (friction F1).
2. **Coordinator powers.** State which actions the coordinating CTO performs for other
   layers (closing a superseded foreign PR with credit, a scoped overlap ignore) and
   which go to the operator (destructive git) (F3, F4).
3. **Check-in hygiene.** Delete pending `send_later` check-ins on each merge (F6).
4. **Republish over history rewrite.** When history carries a false-positive secret,
   republish the identical tree on a fresh branch; never rewrite or force-push. This
   worked once here and should be the documented default (F2).
5. **Shared close-out PR.** Multiple CTOs of one programme commit their briefs to one
   PR owned by the coordinator, as done for #1191.
