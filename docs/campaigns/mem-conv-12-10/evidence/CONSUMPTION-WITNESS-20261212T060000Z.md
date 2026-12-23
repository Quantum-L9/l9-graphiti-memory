# Consumption witness: hosted 3.4.8 — 2026-12-12T06:00Z

> **Dated 3.4.8 evidence. Consumption on 3.4.10 is NOT DEMONSTRATED.** Hosted Memory had moved to 3.4.10 by 2026-12-15. Memory record `cecc0732-d9b4-497e-bcc4-b9ce13620572` (namespace `l9-graphiti-memory`, recorded 2026-12-15T07:16:18Z) shows only that hosted 3.4.10 admitted one agent write; it records no hydrate, search or plan prefetch, so it does not supersede this witness. No re-run against these targets on 3.4.10 is recorded in this repository, and the plan-prefetch gap stays open.
>
> Only the R6 and R7 results are new here. For the cause of the hosted hang see [CHANGELOG.md](../../../../CHANGELOG.md) `## 3.4.9`, and for the `l9-workspace` refusal see [ADR-111](../../../adr/ADR-111-organization-namespace.md).
>
> Corrected 2026-12-23: this banner used to say that 3.4.10 superseded this witness (CTO assignment MC-A473), and the verdicts below were wider than their runs. The recorded observations are unchanged.

Lane: [MEM-CONSUMPTION-WITNESS](../lanes/MEM-CONSUMPTION-WITNESS.md). This is activation evidence only: nothing was released, deployed or changed.

**Final verdict (3.4.8 only; re-run 14:51Z, after the operator restart):**

| What was tested | Verdict |
|---|---|
| Hydrate over one namespace, with a task sent after the targets had been read | DEMONSTRATED for two of the three targets |
| The hydrate the brief asked for: both namespaces in one request, budget 8000 | NOT DEMONSTRATED: it never completed (probe 8, R4) |
| Plan-prefetch path | NOT DEMONSTRATED |

- **Two single-namespace hydrates served two of the three targets:** `c1f4aa8e` (R6) and `17b1bd30` (R7). The session that ran this witness sent both tasks after it had read the target records (R3), and each task describes its target closely. They do not show what a session that had not seen the targets would retrieve.
- **The plan-prefetch hook reaches hosted memory, but 3.4.8 refuses the whole request.** The hook principal may not read `l9-workspace`, one of the two namespaces the prefetch asks for.
- The details are in [Re-run after restart](#re-run-after-restart-2026-12-12t1451z). The 06:00Z timeouts below are kept as evidence.

**06:00Z run, verdict: BLOCKED.** No retrieval could be demonstrated.

What was observed between 06:00Z and 06:04Z:

- **claude.ai account connector:** all four authenticated calls (probes 1, 2, 3 and 8) got no answer within the connector's 60s.
- **Hook lane:** the one hosted hydrate (probe 7) was cut off by the hook's own 6s per-call cap. That does not show a hang on this lane: healthy hydrates later took ~6.2s and ~10s through the connector (R6, R7). `conflicts` answered.
- **Unauthenticated health:** both checks, at 06:01:40Z, were green.

What is inferred, not observed:

- **Probable cause.** The running server was **3.4.8, which does not contain the MEM-HANG bounds (#331)**. #331 merged as `36dad6dd`, which is not an ancestor of tag `v3.4.8` (`493cd290`). The symptom matches the one MEM-HANG recorded: readyz green while authenticated calls hang. `CHANGELOG.md` `## 3.4.9` names those bounds as the fix for 3.4.8 MCP pool exhaustion, with two incidents on 2026-12-12. The [CTO brief of that night](../../../roadmap/end-session-briefs/e94c65c8-2944-57c9-8a08-f8bcd865906e/03-cto-protocol-brief.md) records two hang episodes, the second from 06:05Z, infers 3.4.8's unbounded 8-worker tool pool as the cause, and says the hang blocked this lane.
- **Where probe 8 stalled: UNKNOWN.** It got no answer at its own 30s read deadline, but that does not place the stall before the read handler. In the 3.4.8 code the planner checks the deadline before it starts each projection strategy, not during the call (`src/l9_graphite_memory/retrieval/planner.py:268` at `v3.4.8`), and each projection request has its own 30s timeout (`src/l9_graphite_memory/transport.py:105`). A stall inside the handler can therefore outlast the deadline. R4 later ran past its deadline too, while other authenticated calls were answering.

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
| 8 | 06:02:50 → 06:03:50 | `memory_hydrate` with `deadline_ms: 30000`, token_budget 8000, max_records 80, namespaces `cursor-governance` and `l9-graphiti-memory` | connector | timed out at the connector's 60s, past the 30s server-side read deadline it asked for. The request did not get the server's own deadline answer. |

## Step by step

1. **Target records: NOT RESOLVED.** Both `memory_list` calls timed out, so the full ids of `6cc56a74…`, `c1f4aa8e…` and the lane's own `17b1bd30-ec4f-4f3a-8ee6-78e3b736184d` (written 03:09Z, read back by `memory_get` then; [LIFECYCLE-WITNESS](LIFECYCLE-WITNESS-20261212T030848Z.md) (present on current `main` after #342 at `docs/campaigns/mem-conv-12-10/evidence/LIFECYCLE-WITNESS-20261212T030848Z.md`)) could not be checked tonight.
2. **Fresh-session hydrate: NOT DEMONSTRATED.**
   - The task was phrased as a next session would phrase it, without quoting any record: "pick up the memory convergence campaign: what is still open and what did the last lanes find about hosted memory".
   - It used both namespaces, token_budget 8000 (10× the budget whose drop was finding 2) and max_records 80.
   - Result: probe 8 timed out. There is no receipt, and the served and dropped ids are UNKNOWN.
3. **Plan-prefetch path: exercised; it fails open as designed; NOT DEMONSTRATED.**
   - The code is `ops/hooks/plan_memory_prefetch.py` in Cursor-Governance (schema `l9.plan_memory_prefetch.v1`).
   - It was run as its CLI form with `L9_PLAN_MEMORY_PREFETCH=1` and `--task "plan the next memory campaign lane: …"`. Its children are `ops.memory.cli --surface plan-prefetch` `hydrate` → `search` → `conflicts`, all reads. It writes only its local gitignored receipt `.l9/memory/plan-prefetch.json`.
   - First run: `BINDING_FAILED` (`fault_class: environment`). This container's session environment pins `L9_MEMORY_INTERPRETER=/home/user/Cursor-Governance/.venv/bin/python`, a stale checkout (`234534e0`) whose `uv.lock` pins `l9-graphite-memory` 3.4.7 against the expected 3.4.8. This is a separate defect: on this surface, plan prefetch cannot bind at all until the interpreter points at a 3.4.8 environment.
   - Second run: the interpreter was pointed at the governance clone's 3.4.8 venv (the binding check still ran and passed). The hosted hydrate was then cut off at the hook's 6s cap, and the hook recorded `state: DEGRADED` and continued, as its fail-open contract says. The context was empty, so no target record appeared.
4. **TLS sessions and connector calls:**
   - Connector calls, observable: 4 (probes 1, 2, 3, 8), all timed out.
   - Hook-lane hosted calls: 1 hydrate, cut off at the 6s client cap. `conflicts` answered; whether over the hosted carrier is UNKNOWN.
   - Unauthenticated HTTPS requests: 4 (probes 4, 5, plus one body read).
   - New TLS sessions on the connector side: UNKNOWN. The connector is operated by claude.ai, and its sessions are not visible from this container.
5. **Decision delta: none could be shown.** No record was retrieved, so no next-task decision was changed by retrieval tonight.
   - The decision this outage itself changes: the "memory is ON" activation (MEMORY_ON_V1) cannot rely on hosted reads until a release containing #331 is deployed. Any consumption witness should be re-run after that deploy, against the same targets.
   - Status on 2026-12-23: 3.4.10 contains #331 and was hosted by 2026-12-15 (`cecc0732`). No such re-run is recorded in this repository.

## Not claimed

- That the target records still exist and are readable. They were last read at 03:09Z (`17b1bd30`), before this outage.
- The root cause of the hang. "#331 not deployed" is the probable cause by symptom match and ancestry only; no server logs were available.
- That the hook lane hung, or where in the server probe 8 stalled.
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
2. **Single-namespace hydrate: DEMONSTRATED for 2 of 3 targets. The hydrate the brief asked for: NOT DEMONSTRATED.**
   - The brief asked for one request over both namespaces, with a budget large enough not to drop the record, and a task phrased as a real next session would phrase it. That request timed out both times (probe 8, R4). The untargeted 06:00Z task never completed.
   - R6 and R7 each named one namespace and used a smaller budget (1200 and 4000). Both were sent after R3 had listed the targets.
   - The full served id lists of R6 and R7, and the ids of the 25 records R6 dropped, were not kept with this evidence. Only the ids named below are recorded. R7 dropped nothing.
   - **R6** used a master-CTO resume task that quotes no record: "resume as master CTO: before I merge or update any open PR, which PRs am I allowed to touch, and who should take the Quantum-L9/.github PRs that are still failing CI".
     - `c1f4aa8e` is **SERVED**: it is the only record in the `decision` section, which has the highest section score (0.776).
     - `6cc56a74` is **NOT SERVED**: it is in neither the served nor the `dropped_record_ids` lists, so it was not among the 40 matches. Its substance does reach the session through the served constraint `b70231ab` (M-DIR-ALL-223: a PR is ours only if its head carries a Claude-Session trailer from the master's tree).
     - Budget: 1188 of 1200 tokens used; the warning says 25 of 40 matches were omitted for budget.
   - **R7** used a lifecycle resume task: "pick up the hosted memory lifecycle checks: did the last witness's write and read-back work, and what did it find".
     - `17b1bd30` is **SERVED** in the `observation` section, which has the highest section score (0.724). The lane's own finding `beae6260` is served beside it.
     - Nothing was dropped: 3279 of 4000 tokens used.
   - **R4:** the combined form, two namespaces at budget 8000, did not return in 60s. Whether that is the large budget, the two-namespace fan-in, or residual load after the restart is UNKNOWN. The served/dropped claims above rest on R6 and R7 only.
3. **Plan-prefetch path: NOT DEMONSTRATED.** The path binds (with `L9_MEMORY_INTERPRETER` pointed at a 3.4.8 environment, as in the 06:00Z run) and reaches the hosted carrier. Hosted 3.4.8 then refuses the whole hydrate, because the hook principal may not read `l9-workspace`, one of the two namespaces the prefetch's namespace resolver asks for (`read_namespace_hints: cursor-governance, l9-workspace`).
   - [ADR-111](../../../adr/ADR-111-organization-namespace.md) quotes this same refusal for the same principal. The lifecycle witness recorded the same whole-request refusal for `quantum-l9` (finding `beae6260`).
   - On 3.4.8, no target record reaches a plan on this surface unless the hook principal is granted `l9-workspace`.
   - The change is ADR-111 filter-and-report (#332): a read is refused whole only when none of its namespaces is authorized. 3.4.9 carries it but has no image and cannot be deployed (`CHANGELOG.md` `## 3.4.10`). **3.4.10** is the release that brought it to the hosted service.
   - By that rule 3.4.10 should no longer refuse this request whole. R8 and R9 have not been repeated there, so whether a target record reaches a plan on 3.4.10 is NOT DEMONSTRATED.
   - One later data point covers timing only. Cursor-Governance `ops/hooks/plan_memory_prefetch.py:46-50` (at `2cc08074`) records a 2026-12-19 measurement on hosted 3.4.10: hydrate took 13-19s, so the 6s per-call cap used in these runs always recorded `DEGRADED` there. It does not say what those hydrates served. The hook's cap is now 25s.
4. **Calls:**
   - Connector tool calls in the re-run: 7 (R1, R2, R3, R4, R5-health, R6, R7). Of these, 6 completed and 1 (R4) timed out.
   - Hook-lane hosted calls: 2 hydrates (R8, R9), both REJECTED; `conflicts` returned CLEAN.
   - New TLS sessions: UNKNOWN. The connector's HTTPS sessions belong to claude.ai and are not visible here. Each hook-lane CLI process opens its own client, so there is at least one connection per process; that count is inferred, not observed.
5. **Decision delta (from R6, citing the served record):** a next master session that asks R6's question, where the failing Quantum-L9/.github PRs go, gets `c1f4aa8e`: "every Quantum-L9/.github PR still red is handed to the master's governed auditor session_017xwbxuWQKEDcfE8zDpi1Zd, not back to the Foundation CTO; nothing moves before that round ends."
   - Without it, the default routing would send a red Foundation PR back to its owning CTO.
   - With it, the session holds those PRs until M-ASN-FND-244's T8 report, then routes them to the auditor. That is a changed decision.
   - From R7, the served `beae6260` changes a second decision: a 3.4.8 hydrate must name only readable namespaces. That is exactly the constraint R8 and R9 then broke, on the plan-prefetch path.

### Not claimed

- That a session which has not already read the targets would be served them. Both completed tasks were sent after R3.
- That one hydrate over both namespaces at budget 8000 works. It never completed.
- Which other records R6 and R7 served, or which 25 records R6 dropped. The receipt ids cannot be used to check: the server writes a hydrate receipt only to its log, and no MCP tool on 3.4.8 or 3.4.10 returns a past one.
- That plan prefetch can retrieve anything on 3.4.8 for this principal.
- Anything about consumption on 3.4.10.
- Why R4 stalled.
- Production qualification.
