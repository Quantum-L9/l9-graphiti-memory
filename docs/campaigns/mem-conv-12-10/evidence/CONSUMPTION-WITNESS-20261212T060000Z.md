# Consumption witness: hosted 3.4.8 — 2026-12-12T06:00Z

> **Superseded by 3.4.10 (2026-12-16, CTO assignment MC-A473).** Hosted Memory now runs 3.4.10, and its witness is Memory record `cecc0732`. This document stays as the dated 3.4.8 evidence that nothing else records: the hang, the R6/R7 receipts and the plan-prefetch `l9-workspace` refusal.

Lane: [MEM-CONSUMPTION-WITNESS](../lanes/MEM-CONSUMPTION-WITNESS.md). This is activation evidence only: nothing was released, deployed or changed.

**Final verdict (re-run 14:51Z, after the operator restart): fresh-session hydrate DEMONSTRATED; plan-prefetch path NOT DEMONSTRATED.**

- **Fresh-session hydrate served two of the three targets:** `c1f4aa8e` and `17b1bd30`.
- **The plan-prefetch hook reaches hosted memory, but 3.4.8 refuses the whole request.** The hook principal may not read `l9-workspace`, one of the two namespaces the prefetch asks for.
- The details are in [Re-run after restart](#re-run-after-restart-2026-12-12t1451z). The 06:00Z hang below is kept as evidence.

**06:00Z run, verdict: BLOCKED.** No retrieval could be demonstrated. Every authenticated read against hosted memory hung between 06:00Z and 06:04Z, through both carriers: the claude.ai account connector and the hook-principal hosted transport. Unauthenticated health was green throughout.

The probable cause is that the running server is **3.4.8, which does not contain the MEM-HANG bounds (#331)**. #331 merged as `36dad6dd`, which is not an ancestor of tag `v3.4.8` (`493cd290`). The symptom is the one MEM-HANG recorded: readyz green while every authenticated call hangs.

## Probes

| # | When (UTC) | Probe | Carrier | Result |
|---|---|---|---|---|
| 1 | ~06:00 | `memory_list` of `cursor-governance` since 2026-12-11T18:00Z, limit 200 | connector | timed out at 60s; outcome unknown |
| 2 | ~06:00 | `memory_list` since 2026-12-12T00:00Z, limit 50 | connector | timed out at 60s |
| 3 | 06:00:29 → | `memory_health` | connector | timed out at 60s |
| 4 | 06:01:40 | `GET /readyz`, `GET /healthz` | unauthenticated HTTPS | 200 in 0.84s and 0.79s. `package_version` 3.4.8, store postgres healthy, projection healthy, `degraded_reasons: []` |
| 5 | 06:01:40 | `POST /mcp` without credentials | unauthenticated HTTPS | 401 in 0.48s: the edge and app answer |
| 6 | 06:01:55 | plan prefetch (step 3 below), first run | hook / CLI | `BINDING_FAILED`, an environment fault in this container; see step 3 |
| 7 | ~06:02:40 | plan prefetch after the binding was fixed | hook / hosted | hosted `hydrate` killed at the hook's 6s per-call cap (`timed_out: true`, exit 124); `conflicts` CLEAN with 0 records checked |
| 8 | 06:02:50 → 06:03:50 | `memory_hydrate` with `deadline_ms: 30000`, token_budget 8000, max_records 80, namespaces `cursor-governance` and `l9-graphiti-memory` | connector | timed out at the connector's 60s, past the 30s server-side read deadline it asked for. The request did not get the server's own deadline answer, which places the stall before the read handler. |

## Step by step

1. **Target records: NOT RESOLVED.** Both `memory_list` calls timed out, so the full ids of `6cc56a74…`, `c1f4aa8e…` and the lane's own `17b1bd30-ec4f-4f3a-8ee6-78e3b736184d` (written 03:09Z, read back by `memory_get` then; [LIFECYCLE-WITNESS](LIFECYCLE-WITNESS-20261212T030848Z.md) (present on current `main` after #342 at `docs/campaigns/mem-conv-12-10/evidence/LIFECYCLE-WITNESS-20261212T030848Z.md`)) could not be checked tonight.
2. **Fresh-session hydrate: NOT DEMONSTRATED.**
   - The task was phrased as a next session would phrase it, without quoting any record: "pick up the memory convergence campaign: what is still open and what did the last lanes find about hosted memory".
   - It used both namespaces, token_budget 8000 (10× the budget whose drop was finding 2) and max_records 80.
   - Result: probe 8 hung. There is no receipt, and the served and dropped ids are UNKNOWN.
3. **Plan-prefetch path: exercised; it fails open as designed; NOT DEMONSTRATED.**
   - The code is `ops/hooks/plan_memory_prefetch.py` in Cursor-Governance (schema `l9.plan_memory_prefetch.v1`).
   - It was run as its CLI form with `L9_PLAN_MEMORY_PREFETCH=1` and `--task "plan the next memory campaign lane: …"`. Its children are `ops.memory.cli --surface plan-prefetch` `hydrate` → `search` → `conflicts`, all reads. It writes only its local gitignored receipt `.l9/memory/plan-prefetch.json`.
   - First run: `BINDING_FAILED` (`fault_class: environment`). This container's session environment pins `L9_MEMORY_INTERPRETER=/home/user/Cursor-Governance/.venv/bin/python`, a stale checkout (`234534e0`) whose `uv.lock` pins `l9-graphite-memory` 3.4.7 against the expected 3.4.8. This is a separate defect: on this surface, plan prefetch cannot bind at all until the interpreter points at a 3.4.8 environment.
   - Second run: the interpreter was pointed at the governance clone's 3.4.8 venv (the binding check still ran and passed). The hosted hydrate then timed out at the 6s cap, and the hook recorded `state: DEGRADED` and continued, as its fail-open contract says. The context was empty, so no target record appeared.
4. **TLS sessions and connector calls:**
   - Connector calls, observable: 4 (probes 1, 2, 3, 8), all timed out.
   - Hook-lane hosted calls: 1 hydrate, timed out. `conflicts` answered; whether over the hosted carrier is UNKNOWN.
   - Unauthenticated HTTPS requests: 4 (probes 4, 5, plus one body read).
   - New TLS sessions on the connector side: UNKNOWN. The connector is operated by claude.ai, and its sessions are not visible from this container.
5. **Decision delta: none could be shown.** No record was retrieved, so no next-task decision was changed by retrieval tonight.
   - The decision this outage itself changes: the "memory is ON" activation (MEMORY_ON_V1) cannot rely on hosted reads until a release containing #331 is deployed. Any consumption witness should be re-run after that deploy, against the same targets.

## Not claimed

- That the target records still exist and are readable. They were last read at 03:09Z (`17b1bd30`), before this outage.
- The root cause of the hang. "#331 not deployed" is the probable cause by symptom match and ancestry only; no server logs were available.
- Production qualification.

## Re-run after restart (2026-12-12T14:51Z)

The re-run started on the CTO's go (master M-ANS-MEM-311: hosted Memory recovered; health at 14:49Z complete, 3.4.8, outbox 0). It was read-only, with no new memory writes. Hosted calls were paused from 06:07Z until this go.

### Probes

Latencies are wall-clock from this container, including connector overhead.

| # | When (UTC) | Probe | Carrier | Result |
|---|---|---|---|---|
| R1 | 14:51:36 | `memory_health` | connector | complete in ~2.9s: 3.4.8, store healthy, 905 records, outbox 0, `degraded_reasons: []` |
| R2 | 14:51:4x | `memory_list` of `cursor-governance` after 2026-12-11T20:00Z, limit 100 | connector | complete: 100 records (20:05Z–23:29Z), `next_cursor` set |
| R3 | 14:51:5x | `memory_list` after 2026-12-12T00:00Z, limit 200 | connector | complete: 94 records; both cursor-governance targets resolved |
| R4 | 14:52:09 → 14:53:09 | `memory_hydrate`: both namespaces, token_budget 8000, max_records 80, `deadline_ms` 30000 | connector | **timed out at the connector's 60s; outcome unknown.** It ran past its own 30s server deadline while R1–R3 and R6–R7 answered. Not retried in that form. |
| R5 | 14:53:15 | `GET /readyz`; `memory_health` | HTTPS; connector | 200 in 0.78s; health complete in ~1.1s (960 records, outbox 4) |
| R6 | 14:53:16 → 14:53:23 | `memory_hydrate`: `cursor-governance` only, default budget 1200, `deadline_ms` 20000 | connector | complete in ~6.2s, receipt `64ef15af-b15f-479d-9489-0fdba607548c` |
| R7 | → 14:53:33 | `memory_hydrate`: `l9-graphiti-memory` only, token_budget 4000, `deadline_ms` 20000 | connector | complete in ~10s, receipt `ac0f5e08-0f7c-4b03-8efa-fb1981b794e2` |
| R8 | ~14:54 | plan prefetch (`ops/hooks/plan_memory_prefetch.py`), fresh plan task | hook / hosted | 8.3s; hydrate `REJECTED` over `hosted-mcp`; `conflicts` CLEAN (0 records checked); context empty; `state: DEGRADED`, fail-open |
| R9 | ~14:55 | the prefetch's hydrate child run alone, to read the rejection (`ops.memory.cli --surface plan-prefetch hydrate`) | hook / hosted | `REJECTED` in 4.0s: `JSON-RPC error -32010: principal 'hook-surface:claude-code:client:af0dd8fc884f' is not authorized to read 'l9-workspace'`; requested namespaces `cursor-governance`, `l9-workspace` |

### Step results

1. **Targets resolved** (R3):
   - `6cc56a74-2a3c-4ae1-b99b-edff35b17245`: observation, 03:53:44Z. The merge loop merged Cursor-Governance#2047 and likely updated #2048 before the hands-off rule; the master's tree now applies a Claude-Session ownership test before any merge or catch-up.
   - `c1f4aa8e-25ce-4f2e-8cfe-d2d6a0f11495`: decision, 04:09:03Z. After M-ASN-FND-244's round, every red Quantum-L9/.github PR goes to the governed auditor `session_017xwbxuWQKEDcfE8zDpi1Zd`, not back to the Foundation CTO.
   - `17b1bd30-ec4f-4f3a-8ee6-78e3b736184d`: observation, 03:09:07Z, namespace `l9-graphiti-memory` (the lifecycle-witness probe).
2. **Fresh-session hydrate: DEMONSTRATED for 2 of 3 targets.**
   - **R6** used a master-CTO resume task that quotes no record: "resume as master CTO: before I merge or update any open PR, which PRs am I allowed to touch, and who should take the Quantum-L9/.github PRs that are still failing CI".
     - `c1f4aa8e` is **SERVED**: it is the only record in the `decision` section, which has the highest section score (0.776).
     - `6cc56a74` is **NOT SERVED**: it is in neither the served nor the `dropped_record_ids` lists, so it was not among the 40 matches. Its substance does reach the session through the served constraint `b70231ab` (M-DIR-ALL-223: a PR is ours only if its head carries a Claude-Session trailer from the master's tree).
     - Budget: 1188 of 1200 tokens used; the warning says 25 of 40 matches were omitted for budget.
   - **R7** used a lifecycle resume task: "pick up the hosted memory lifecycle checks: did the last witness's write and read-back work, and what did it find".
     - `17b1bd30` is **SERVED** in the `observation` section, which has the highest section score (0.724). The lane's own finding `beae6260` is served beside it.
     - Nothing was dropped: 3279 of 4000 tokens used.
   - **R4:** the combined form, two namespaces at budget 8000, did not return in 60s. Whether that is the large budget, the two-namespace fan-in, or residual load after the restart is UNKNOWN. The served/dropped claims above rest on R6 and R7 only.
3. **Plan-prefetch path: NOT DEMONSTRATED.** The path binds (with `L9_MEMORY_INTERPRETER` pointed at a 3.4.8 environment, as in the 06:00Z run) and reaches the hosted carrier. Hosted 3.4.8 then refuses the whole hydrate, because the hook principal may not read `l9-workspace`, one of the two namespaces the prefetch's namespace resolver asks for (`read_namespace_hints: cursor-governance, l9-workspace`).
   - This is the same whole-request refusal the lifecycle witness recorded for `quantum-l9` (finding `beae6260`). ADR-111 filter-and-report (#332) is on main and ships with 3.4.9.
   - No target record reaches a plan on this surface until either 3.4.9 is deployed or the hook principal is granted `l9-workspace`.
4. **Calls:**
   - Connector tool calls in the re-run: 7 (R1, R2, R3, R4, R5-health, R6, R7). Of these, 6 completed and 1 (R4) timed out.
   - Hook-lane hosted calls: 2 hydrates (R8, R9), both REJECTED; `conflicts` returned CLEAN.
   - New TLS sessions: UNKNOWN. The connector's HTTPS sessions belong to claude.ai and are not visible here. Each hook-lane CLI process opens its own client, so there is at least one connection per process; that count is inferred, not observed.
5. **Decision delta (from R6, citing the served record):** a next master session asking where the failing Quantum-L9/.github PRs go gets `c1f4aa8e`: "every Quantum-L9/.github PR still red is handed to the master's governed auditor session_017xwbxuWQKEDcfE8zDpi1Zd, not back to the Foundation CTO; nothing moves before that round ends."
   - Without it, the default routing would send a red Foundation PR back to its owning CTO.
   - With it, the session holds those PRs until M-ASN-FND-244's T8 report, then routes them to the auditor. That is a changed decision.
   - From R7, the served `beae6260` changes a second decision: a 3.4.8 hydrate must name only readable namespaces. That is exactly the constraint R8 and R9 then broke, on the plan-prefetch path.

### Not claimed

- That plan prefetch can retrieve anything on 3.4.8 for this principal.
- Why R4 stalled.
- Production qualification.
