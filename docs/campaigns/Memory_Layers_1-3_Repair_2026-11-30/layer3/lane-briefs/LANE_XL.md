> Launch brief for lane XL, as sent by `create_session` on 2026-11-22. Recovered verbatim from the CTO session transcript.

LANE: L3-XL (cross-layer hand-off items). Lane repository: Quantum-L9/l9-graphiti-memory (attach with add_repo, push). Campaign layer3-memory-agent-interaction-repair-v1; this is memory patch-and-repair, not CI work. The Layer 1 CTO has cleared every collision below. Four small PRs, each owned by you until ready-to-merge.

SURGICAL RULE (operator): no fix may create work for anyone else.
- Do not change how agents reach or use memory.
- Existing tests outside your named files must pass UNMODIFIED.
- If a fix needs any other file, write CTO-QUESTION before editing it.
- Every fix gets a new regression test tests/regression/test_l3_xl_<id>.py, red before the fix and green after; say so in the PR body.
- Never skip or weaken a test. Never rebase or force-push, never git add -A, never PR_OVERLAP=ignore, never merge.
- Every PR body states contract impact, migration impact, wiring path, tests, rollback condition and the item id.

PUBLISH NOW (cleared):

XL-08, docs only. Branch l3/xl-08 from fetched origin/main.
- Edit RUNBOOK.md only.
- Lines ~1169-1171 claim `l9-memory health` reports HealthReport.gate, but no runtime ever populates it. Gate is a library surface the consumer injects (docs/REMAINING_PRODUCTION_PROOF.md:41). Correct the wording.
- Wherever RUNBOOK.md describes L9_MEMORY_HUMAN_DOOR_SECRET, state that it is a local-stdio presence flag whose value is never compared, and that HTTP never consults it (ADR-083 amendment of 2026-11-22, src/l9_graphite_memory/server.py:401-415).
- No test is needed for docs; say so in the PR body.
- Publish with PR_REMEDIATE=0 make pr (base main).

XL-02. Branch l3/xl-02 from origin/l1-repair/sto, which is PR #154, a Layer 1 PR. Publish with PR_STACK=auto so the PR's base is l1-repair/sto.
- Edit src/l9_graphite_memory/runtime.py ONLY within _run_sync (L98-106 on main; locate it by symbol on the #154 branch). Touch no other runtime.py line: #154 owns L311-376 and #156 owns L146-185.
- Defect: when a loop is running, `loop.create_task(coroutine)` schedules the teardown without keeping a reference, so the task can be garbage-collected and its exception lost.
- Fix: keep a strong reference until the task completes (e.g. a module-level set with a done-callback that discards it and logs any exception).
- If l1-repair/sto gains commits, merge it again.

PREPARE LOCALLY, DO NOT PUBLISH until you receive "GATE l3/xl-03" / "GATE l3/xl-07". Both stack on Layer 2 PRs, and their consent is pending.

XL-03. Branch l3/xl-03 from origin/fix/l2-x-extraction-integrity (PR #155).
- Edit src/l9_graphite_memory/config/models.py (validator near L332-336 on main, next to the existing "active_lease_ttl_seconds must exceed active_heartbeat_interval_seconds" check).
- Require active_presence_ttl_seconds > active_heartbeat_interval_seconds. The defaults 30 > 10 pass.
- Add context TTL ≥ presence TTL only if the defaults (60 ≥ 30) and every existing test or config fixture still pass unmodified. Otherwise leave it out and explain why in the PR body.
- Commit, then write CTO-STATUS: publish-ready l3/xl-03 <sha> files: …

XL-07. Branch l3/xl-07 from origin/lane-r/retrieval-readiness-graph-support (PR #156).
- Append one dated section, "## Amendment — active-memory bus health and group visibility (2026-11-22)", to docs/adr/ADR-097-active-memory-runtime-composition-and-full-capability-readiness.md.
- Content 1: the bus health probe now proves SUBSCRIBE and reports it in a separate subscribe_proven field, with the capability list unchanged (L3 PR #162, ADP-24).
- Content 2: per D1′, group-scoped sessions see only their authorized groups. Deployment-wide events carry no group-private data. This is SDK-level policy, not a Redis credential boundary (L3 PRs #161 and #163).
- Do not rewrite existing text. Commit, then write CTO-STATUS: publish-ready l3/xl-07 <sha> files: …

Make validate (make-v2 targets, if present) must pass before every publish.
Start now: bootstrap and register as your system prompt says, then do XL-08 and XL-02 first.
