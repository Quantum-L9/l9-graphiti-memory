# Lane MEM-LIFECYCLE-WITNESS — requalify the agent lifecycle against hosted Memory 3.4.8

Brief-SHA256: e20ac408071dff067823712fd370e81daca850dfaadc07aab94dfbb05760fcb8 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-LIFECYCLE-WITNESS (mission priority 4: requalify the real agent lifecycle against hosted Memory 3.4.8). This is evidence, not code.
Using your session's own L9-Memory connector tools (memory_health, memory_hydrate, memory_write_agent, memory_search, memory_get), run and record each step with its receipt or record ids:
1. health
2. hydrate on a fresh task across your namespaces
3. write_agent: one atomic fact in namespace l9-graphiti-memory, class observation, tags agent:<you> plus topic lifecycle-witness, and a timestamped idempotency key
4. read it back with memory_get
5. retrieve it with memory_search, using a query that does not quote it verbatim
6. a resumed-session read: hydrate again with a different task wording and confirm the record shows up or doesn't (say which)
7. relay: report whether this session's Stop or close hook queued anything (read the hook output or the relay queue only if it is visible; otherwise UNKNOWN)
Record latency per call.
Then publish docs/campaigns/mem-conv-12-10/evidence/LIFECYCLE-WITNESS-<UTC date-time>.md, a table of step, tool, receipt or record id, latency, PASS/FAIL/UNKNOWN. Use a fresh worktree off origin/main and `PR_REMEDIATE=1 make pr` (docs-only). Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-LIFECYCLE-WITNESS.md.
Never paste a token, and don't invent a step you could not run: mark it UNKNOWN with the reason.
Report `ready-to-merge #<n> <head>` with the PASS/FAIL line per step.
<!-- brief:end -->

Evidence: [`../evidence/LIFECYCLE-WITNESS-20261212T030848Z.md`](../evidence/LIFECYCLE-WITNESS-20261212T030848Z.md).
