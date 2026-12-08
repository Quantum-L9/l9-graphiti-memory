# MEM-C1 — lane spec (campaign memory-12-07-26)

Recorded verbatim from the CTO lane brief (launch-spec brief sha256
`77bc20c066733e88e6ddc3e8152a8c56a2a5d02a13b8b9c2798b78958199e164`).

## LANE MEM-C1 — reconcile the SCU_2026_12_MEMORY consumer requirements with current law and live state

The Memory repo's campaign docs carry two claims that current evidence contradicts.
- (a) `docs/campaigns/SCU_2026_12_MEMORY/M0_BASELINE.md` (around lines 39-50) says the hosted service still runs 3.0.0. On 2026-12-08 at 00:37 UTC, the live public `https://memory.quantumaipartners.com/healthz` reported `package_version` 3.4.5, store postgres healthy, projection facts healthy, no degraded reasons. Re-probe it yourself; it is public and unauthenticated.
- (b) `docs/campaigns/SCU_2026_12_MEMORY/M1_CONSUMER_REQUIREMENTS.md` (around lines 37-52) asks for R1: bind hook `search`/`hydrate` with a read grant, so that SessionStart reads reach eligible namespaces. That conflicts with Cursor-Governance CANONICAL_LAW §8.9 (SessionStart is memory health-only; read it at Quantum-L9/Cursor-Governance main, around line 1396) and with operator decision MEM3 below (no automatic retrieve-before-work; all automatic Memory I/O disabled until separately qualified and authorized). Its class list also names `session_continuation`/`session_summary`, which the server refuses in a hook binding. Verify both claims against `src/l9_graphite_memory/authz/hook_principal.py`.

Work (docs only; append-only corrections, history preserved):
1. M0_BASELINE.md: add a dated "Correction 2026-12-08" note under the stale statement, giving the live healthz evidence. Keep the original text. Mark the image digest and the deployed source UNKNOWN unless you can cite them.
2. M1_CONSUMER_REQUIREMENTS.md: add a dated status block to R1 marking it CONFLICTS WITH CG §8.9 AND OPERATOR DECISION MEM3. Restate the permitted form: explicit, authorized agent-lane `memory.search`/`memory.hydrate` through the existing hosted service, with no hook read-grant widening and no automatic retrieval. Add a note on R2 that hook bindings use stored MemoryClass names, citing hook_principal.py. Delete nothing.
3. Commit the lane spec (this lane section, verbatim) at `docs/campaigns/memory-12-07-26/lanes/MEM-C1.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-C1.md`
- `docs/campaigns/SCU_2026_12_MEMORY/M0_BASELINE.md`
- `docs/campaigns/SCU_2026_12_MEMORY/M1_CONSUMER_REQUIREMENTS.md`

## NON-GOALS
- No code, no workflow, no deployment profile, no grant/namespace/admission change, nothing in Cursor-Governance.
- No C1 access of any kind. Never read, print or copy a secret.
- Do not touch `docs/receipts/` (another lane owns a receipt there).

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-C1.md`
- M0_BASELINE.md keeps its original 3.0.0 sentence and gains a dated correction citing the live healthz package_version observed by the builder, with the probe time.
- M1_CONSUMER_REQUIREMENTS.md R1 carries a dated status block naming the CG §8.9 conflict and operator decision MEM3, plus the permitted explicit agent-lane form.
- The R2 note cites hook_principal.py by file and line for the stored-class vocabulary.
- No existing line is deleted (the diff is additions only), and only the three WRITE PATHS change.
