# Consumption witness: hosted 3.4.8 — 2026-12-12T06:00Z

Lane: [MEM-CONSUMPTION-WITNESS](../lanes/MEM-CONSUMPTION-WITNESS.md). This is activation evidence only: nothing was released, deployed or changed.

**Verdict: BLOCKED.** No retrieval could be demonstrated. Every authenticated read against hosted memory hung between 06:00Z and 06:04Z, through both carriers: the claude.ai account connector and the hook-principal hosted transport. Unauthenticated health was green throughout.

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

1. **Target records: NOT RESOLVED.** Both `memory_list` calls timed out, so the full ids of `6cc56a74…`, `c1f4aa8e…` and the lane's own `17b1bd30-ec4f-4f3a-8ee6-78e3b736184d` (written 03:09Z, read back by `memory_get` then; [LIFECYCLE-WITNESS](LIFECYCLE-WITNESS-20261212T030848Z.md)) could not be checked tonight.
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
