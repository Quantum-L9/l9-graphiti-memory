> Launch brief for lane SES, as sent by `create_session` on 2026-11-22. Recovered verbatim from the CTO session transcript.

LANE: L3-SES (active-memory session facade). Lane repository: Quantum-L9/l9-graphiti-memory (attach with add_repo, push). Read the COMMON section at the end first; it is binding.

OWNED FILES (exclusive): src/l9_graphite_memory/active/client.py; active/lifecycle.py except line 24 (the LifecycleTransitionError base, which ADP owns); active/__init__.py; docs/ACTIVE_MEMORY_SDK.md; an ADR-067 amendment appended after ADP's ADR-067 amendment (you get that through the stack). Existing tests you may edit: tests/unit/active/test_lifecycle.py, tests/unit/active/test_public_subscription.py.
NOT YOURS: making ActiveMemoryBinding.store/.bus private (A-03) is held until another layer's PR merges. Do not do it.

BRANCH: l3/ses from fetched origin/main. The ADP lane builds three stacked branches:
- l3/adp-1: store-minted leases, atomic Lua.
- l3/adp-2: store parity, group-scoped ports, status op, paging, error taxonomy.
- l3/adp-3: bus contract, ready signal, reconnect marker.
How to work:
- Do the INDEPENDENT items first.
- When the CTO sends "CTO DIRECTIVE merge l3/adp-N", run git fetch then git merge origin/l3/adp-N into l3/ses (merge, never rebase), then do the dependent items.
- Publish with PR_STACK=auto on top of l3/adp-3.

INDEPENDENT (start now):
- SES-06: close() from REGISTERING, RESYNCHRONIZING or RE_REGISTERING never reaches CLOSED. LifecycleTransitionError is swallowed at client.py:617-642, and lifecycle.py:44-70 lacks the edges. Add the edges so close() always reaches CLOSED. Release the lease orphaned when close() is cancelled after store.register returns but before self._lease is set (client.py:386-387).
- SES-07: a non-ActiveMemoryUnavailableError in the heartbeat ends the loop permanently, and writes stay rejected (client.py:433-442). Restart with a bound, or go to FAILED with a typed signal the consumer can observe. Never die silently.
- SES-08: _reregister (client.py:480-508) silently drops the old context and resets expected_version. Publish AGENT_UNREGISTERED for the old instance, and surface the context loss to the consumer through a typed signal or callback.
- SES-11:
  - resync_backoff_seconds is unused (client.py:72,120,223); wire it in or remove it compatibly.
  - ActiveAgentClient.close skips the bus close when the store close raises (client.py:269-270); use try/finally.
  - ActiveMemoryBinding.health says "never raise" but catches one type (client.py:150,178-181); make it honour that.
  - The assert guards at client.py:449,533 become explicit checks.

DEPENDENT (after the CTO directive):
- SES-01 (P0, needs adp-1): the client stops minting leases (client.py:378-385) and uses the lease the store issues.
- SES-02 (P1, D1′, needs adp-2): get_peer_context, list_active and subscribe are limited to the session's authorized groups (client.py:544-593), via the group-scoped ports.
- SES-03 (needs adp-2): list_active drains cursor pages up to a stated bound and reports truncation explicitly (client.py:576 reads one page of 100).
- SES-04 (needs adp-3): subscribe refuses CLOSED/FAILED/NEW, uses the ready signal, and close() terminates the iterators the session handed out.
- SES-05 (needs adp-2): the session publishes ACTIVE and DRAINING status through the new port op.
- SES-09 (needs adp-3): fan-out legs (client.py:401-412) share one logical event id or de-dup key.
- SES-10 (needs adp-2): replace_context can also set observations and graph_references (ActiveContextDraft, models.py:279-284).

=== COMMON (binding for every lane) ===
CAMPAIGN layer3-memory-agent-interaction-repair-v1. Repository Quantum-L9/l9-graphiti-memory, base origin/main 16491ab (release 3.1.0). This is a memory patch-and-repair campaign, not CI work.
OPERATOR DECISIONS (binding):
- D1/D1′: groups are an authorization boundary inside a deployment, enforced in the active store/bus ports and the session as SDK policy (not a Redis-credential boundary).
- D2: the store mints and verifies leases atomically; register refuses a live foreign lease.
- D3: Gate fails closed.
- D4 (surgical): only input/domain execution failures become MCP isError results; auth refusals keep -32010/-32001.
- D5: the injective key encoding needs no migration and stays inside the ACL patterns.
- D6: the human door stays a documented presence flag.
- D7: the TS client refuses plaintext http only to public hosts.
HARD CONSTRAINTS:
1. SURGICAL RULE (operator): no fix may create work for anyone else.
   - Do not change how agents reach or use memory: MCP tool names and arguments, auth-refusal codes, hook and CLI paths, the Python API Cursor-Governance consumes (pinned 3.0.1), and the bots' vendored TS clients.
   - Existing tests outside your named edit list must pass UNMODIFIED.
   - If a fix needs edits outside your lane, write CTO-QUESTION and do not widen the fix.
2. FORBIDDEN FILES: src/l9_graphite_memory/runtime.py, config/models.py, config/loader.py, contracts/**, authz/policy.py, services/memory_service.py, mcp_tools.py, adapters/factory.py, tools/assurance/render_active_memory_redis_acl.py, docs/adr/ADR-097*, docs/adr/README.md, tools/assurance/validate_adrs.py, tests/conftest.py, tests/unit/test_active_memory_runtime.py, tests/unit/test_mcp_tool_key_error_mapping.py, tests/unit/test_control_plane_transport_parity.py, tests/fixtures/control_plane/*, Makefile, Repo.mk, .l9/repo-workflow.json, AGENTS.md, CONTRIBUTING.md. Any path not in your lane ownership is a CTO-QUESTION BEFORE you edit it.
3. ADRs: only dated sections headed "## Amendment — <topic> (2026-11-22)" appended to your lane's ADRs. No new ADR numbers, no README edit, no rewriting existing text.
4. TESTS: every WI gets a new regression test, tests/regression/test_l3_ses_<wi>.py. It is red on 16491ab and green on your branch, and the PR body says so. Never skip, xfail or weaken a test.
5. COMPATIBILITY: public exceptions keep their old bases as mixins; public signatures keep their arity unless your ADR amendment names the break. python tools/assurance/check_active_memory_public_api.py must keep passing.
6. GATES before publish: make validate (or main's equivalent if PR #157 has merged first). The PR body states contract impact, migration impact, wiring path, tests, ADR amendment, rollback condition and the WI ids.
7. PUBLISH GATE: when ready, commit and write
   CTO-STATUS: publish-ready <branch> <head sha> files: <every changed path>
   Then WAIT for a CTO message starting "GATE <branch>" before running authorize-release and PR_REMEDIATE=0 make pr. Never merge.
8. Never use rebase, force-push, git add -A/., or bypass flags. Commit with explicit pathspecs.
Start now: bootstrap and register as your system prompt says, then begin the independent items. Write CTO-STATUS lines as you go.
