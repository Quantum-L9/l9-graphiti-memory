# MEM-LIFECYCLE-WITNESS evidence: one agent lifecycle against hosted Memory 3.4.8

Campaign mem-conv-12-10, lane MEM-LIFECYCLE-WITNESS (mission priority 4). Spec:
[`../lanes/MEM-LIFECYCLE-WITNESS.md`](../lanes/MEM-LIFECYCLE-WITNESS.md).

Witness: Claude Code web builder session `session_017xwbxwTXUqiaYSpHpuhxXM`. It used its own
L9-Memory connector (OAuth, HTTPS `/mcp`) on 2026-12-12 between 03:08:48Z and 03:09:26Z. No
token was handled or pasted.

**Verdict: the agent lifecycle works on 3.4.8, with two findings.** Health, write, get,
search and hydrate all answered. The written record was returned by get and by a paraphrased
search. Findings:

- A hydrate that names a namespace this principal cannot read is refused as a whole. ADR-111's
  filter-and-report behaviour (#332) is on `main` but not yet deployed.
- The resume read matched the probe record, but the 800-token budget dropped it from the
  served context.

## Steps

Latency is the client-side wall time between `date -u` stamps taken just before and just
after each tool call. It includes harness overhead, so it is an upper bound on service time.
Where no stamp was taken just before a call, the bound shown is from the previous stamp.

| # | Step | Tool | Receipt or record id | Latency | Result |
|---|---|---|---|---|---|
| 1 | health | `memory_health` | `checked_at` 2026-12-12T03:08:48.839842Z; package 3.4.8, schema 2.2.0, `memory-control-plane/v1`; postgres healthy (772 records, schema 9); projection `facts:v9:graphiti_mcp:primary` healthy, circuit closed; outbox backlog 0; no degraded reasons | 1.22 s | PASS |
| 2a | hydrate, fresh task, namespaces `l9-graphiti-memory`, `quantum-l9`, `cursor-governance` | `memory_hydrate` | no receipt; refused: `principal 'google-oauth2\|…' is not authorized to read 'quantum-l9'` | ≤ 4.3 s (no stamp just before the call) | FAIL (finding 1) |
| 2b | hydrate, same task, readable namespaces `l9-graphiti-memory`, `cursor-governance` | `memory_hydrate` | receipt `85b71a11-bca6-4d6f-9cac-8d82e5eaad05`, search receipt `77dd3de3-7419-400d-a587-29061653bde2`; status complete; 7 of 10 matches served (budget 800) | 2.19 s | PASS |
| 3 | write one atomic fact: namespace `l9-graphiti-memory`, class `observation`, tags `agent:claude-code` and `lifecycle-witness`, key `agent:l9-graphiti-memory:lifecycle-witness:20261212T030904Z` | `memory_write_agent` | receipt `9253e4af-162a-45e7-afd6-cf0b9c4eac87`; record `17b1bd30-ec4f-4f3a-8ee6-78e3b736184d`; admitted (`memory-admission/v4`); authz `c4be3d95-c8d9-46f5-9d2f-253aa1686946`; outbox event `190c7308-7e60-4547-8530-de2f84a9c5df` | ≤ 6.1 s (no stamp just before the call); server authz to commit 18 ms (03:09:07.277 to 03:09:07.295) | PASS |
| 4 | read back by id | `memory_get` | `found: true`, record `17b1bd30-…`; same digest (`f041013c…`), tags and idempotency key as written | 1.19 s | PASS |
| 5 | retrieve by a paraphrase (query "probe proving the web builder can write and read back on the live hosted service", tag filter `lifecycle-witness`) | `memory_search` | receipt `7c7c44b0-9179-4162-8401-c7063121b609`; one hit `17b1bd30-…`, matched by canonical store, lexical and tag; projection semantic search succeeded (7 hits, 0 contributed); `candidate_window_truncated: false` | 1.60 s | PASS |
| 6 | resumed-session read: hydrate with a different task wording | `memory_hydrate` | receipt `74b4a9b5-eb93-4997-a9be-4105269aebc8`, search receipt `fd28816a-7a3d-4ef9-97dd-8afd57fddbf5`; the probe `17b1bd30-…` is among the matches but in `dropped_record_ids` of the observation section (budget 800; 3 of 10 matches omitted) | 1.93 s | PARTIAL (finding 2: matched, not served) |
| 7 | relay: did a Stop or close hook queue anything | on-disk relay queue (`ops/memory/relay.py`, `<workspace>/.l9/memory/relay/`) | worktree `claude-memtriage__MEM-OPEN-TRIAGE`: 2 queued writes (`55c18467f3a8b9d7`, `9b221cb41466f0f2`), both acked admitted (receipts `59e2a1a2-9438-4730-a5a1-c4acf4dfe7b1`, `095e8e3e-b51e-4aa9-bf92-75f2166683f7`). Worktree `claude-memaud__MEM-AUDITOR-GRANT`: 1 queued write (`4b8b9e64b04b384a`, 02:36:21Z, "batched until the session close"), not yet acked at 03:09Z. The connector calls in steps 1 to 6 did not use the relay. | n/a | PASS (queue visible and draining); the unacked entry waits for its session close |

## Findings

1. **A refused namespace refuses the whole hydrate on 3.4.8.** `quantum-l9`, the ADR-111
   organization namespace, is not readable by this principal on the deployed service, and
   naming it fails the call instead of filtering it out and reporting it. ADR-111 (#332,
   `28e89954`) adds filter-and-report (`namespaces_refused`) for reads, so this should change
   when 3.4.9 is deployed. Re-run step 2a then.
2. **A matched record can be dropped from a resume.** In step 6 the probe record matched, but
   the token budget (800) and the class allocation left it out of the served sections. The
   hydrate warns about both the budget and the truncated candidate window. A resume that has
   to surface a specific fact needs a larger `token_budget`, a class filter, or a direct
   search.

## Not claimed

- No hook-lane call (hook principal) was made. Step 7 only reads the on-disk relay queue that
  hook-lane writes go through.
- Latency is wall time measured from the client, not server timing, except the authz-to-commit
  interval in step 3, which comes from the receipt's own timestamps.
