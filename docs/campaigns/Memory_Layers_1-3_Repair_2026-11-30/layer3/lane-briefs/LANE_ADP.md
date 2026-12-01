> Launch brief for lane ADP, as sent by `create_session` on 2026-11-22. Recovered verbatim from the CTO session transcript.

LANE: L3-ADP (active-memory adapters). Lane repository: Quantum-L9/l9-graphiti-memory (attach with add_repo, push). Read the COMMON section at the end first; it is binding.

OWNED FILES (exclusive): src/l9_graphite_memory/active/{redis_adapters,inmemory,null_adapters,models,ports,errors,deployment,credentials}.py, plus lifecycle.py line 24 only (the LifecycleTransitionError base, WI ADP-15; the SES lane owns the rest of lifecycle.py). Docs: ADR amendments to ADR-065, ADR-067 and ADR-068. Existing tests you may edit: tests/conformance/active/* (contract changes D2 forces, e.g. test_store_contract.py register call), tests/unit/active/test_credentials.py, tests/unit/active/test_redis_acl_renderer.py (add a case only).

THREE STACKED PRs: branch l3/adp-1 from fetched origin/main; l3/adp-2 from l3/adp-1; l3/adp-3 from l3/adp-2. Publish adp-2 and adp-3 with PR_STACK=auto. ADP-1 is the P0: publish it first and keep it minimal.

PR ADP-1 (P0):
- ADP-01 P0 takeover: register() overwrites a live foreign lease (redis_adapters.py:296-309, inmemory.py:150-152). Per D2 the store mints the lease (lease_id + issued/expires) and returns it; register refuses with a typed error while a different live lease exists. Update the ActiveStore port contract, keeping a compatibility path so the current client call keeps working until the SES lane switches (SES-01).
- ADP-02 P1: lease authorization is outside the Lua CAS (put_context checks _require_lease, then _CAS at :188 checks presence only); register is 4 commands, renew 5, unregister 3, with a renew/unregister resurrection race. Fix: one Lua script per lifecycle op that verifies lease id, expiry and version inside the script. Unregister stays idempotent.
- ADP-03 P1: key ambiguity. The key builders join with ':' (redis_adapters.py:210-217) and _ID_PATTERN allows ':' (models.py:34), so ("a:b","c") and ("a","b:c") collide. Per D5 use injective length-prefixed segments that stay under the "...:agent:" prefix. Add a test_redis_acl_renderer.py case proving the new keys match the rendered ACL patterns.
- ADP-04 P3: _ID_PATTERN.match accepts a trailing "\n" (models.py:75). Use fullmatch.
- ADP-05 P2: unregister with no stored lease still deletes presence and context (redis_adapters.py:356, inmemory.py:201). Do not delete without a lease match; stay idempotent.

PR ADP-2 (store parity and hardening):
- ADP-06: the CAS version restarts at 1 after context-key TTL eviction in Redis; in-memory keeps counting. Make the semantics identical.
- ADP-07: adapter parity, tested in tests/conformance/active on both adapters:
  - instance_id=None reads (in-memory returns latest, Redis returns None);
  - cursor format (inmemory.py:131,314 vs redis_adapters.py:451,471);
  - ordering (inmemory.py:307 vs redis_adapters.py:459);
  - presence_version scope (inmemory.py:103 global vs redis_adapters.py:286 per-instance);
  - put_context on expired presence (inmemory.py:224 vs redis_adapters.py:374).
- ADP-08: renew never extends the context TTL (default 60 s), and get_context ignores presence. Extend the context TTL on renew, and refuse a read whose presence is gone.
- ADP-09: presence status stays STARTING forever. Add a port operation to update status; SES calls it.
- ADP-10: Redis list_active filters after paging over a re-scored ZSET (redis_adapters.py:459-470). Page by scope with a stable cursor.
- ADP-11 P1 (D1′): the ActiveStore and AwarenessBus ports accept the caller's authorized group set, and AgentScope (models.py:338-354) is extended to carry it. get_context, list_active and subscribe enforce it. The deployment-wide (global) leg must not expose group-private data. Record it in the ADR-065 amendment as SDK-level policy.
- ADP-12: no Redis timeouts (redis_adapters.py:202,559). The store client gets connect and socket timeouts. The bus client gets a connect timeout plus health_check_interval and NO read socket_timeout, because an idle pubsub listen() must not time out. Use constructor defaults; do not add a settings field (config/models.py is forbidden).
- ADP-13: enforce MAX_CONTEXT_BYTES (models.py:36) on the aggregate UTF-8 serialized context, in the draft and both adapters.
- ADP-14: NullActiveStore reads return empty (null_adapters.py:81-95), contradicting its docstring (:16-19). Make them raise ActiveMemoryUnavailableError.
- ADP-15: error taxonomy.
  - DeploymentIdentityError (deployment.py:32), LifecycleTransitionError (lifecycle.py:24) and CredentialResolutionError (credentials.py:47) gain the ActiveMemoryError base and keep ValueError as a mixin.
  - A lease-id mismatch gets its own typed error, a subclass of LeaseExpiredError.
  - The cursor/limit ValueErrors get typed.
- ADP-16: RedisHealth.authentication defaults to "authenticated" (redis_adapters.py:160), so a no-auth server passes readiness. Report what was actually proven.
- ADP-17: the password-file URL is built unescaped (credentials.py:144-148). Percent-encode the userinfo, handle IPv6 hosts, and call _validate_redis_url on the result. Never print the secret.
- ADP-18: regression test only. cjson re-encodes empty arrays as {} and truncates floats in _CAS; the reader must keep returning ().
- ADP-19: the ports.py:16 docstring names a non-existent active.adapters package. Fix the reference.

PR ADP-3 (awareness bus):
- ADP-20: group=None is a wildcard in-memory (inmemory.py:353-358) but .global-only in Redis (redis_adapters.py:564). Define one contract consistent with D1′ and implement it on both adapters.
- ADP-21: a malformed frame raises a raw ValueError/KeyError that ends the subscription (redis_adapters.py:595-607). Skip and count it, or raise a typed error; never yield a fabricated event.
- ADP-22: redis-py 6.x pub/sub silently reconnects and re-subscribes, leaving a gap. ports.py:155-161 requires a typed error or a catch-up marker event; implement the catch-up marker.
- ADP-23: in-memory bus close() (inmemory.py:404-406) leaves subscribers blocked, and set_unavailable (:349-351) never signals running iterators. Wake them with a typed error.
- ADP-24: publish catches every Exception, masking _dump bugs (redis_adapters.py:567-570); narrow it to Redis errors. Bus health must prove SUBSCRIBE (resources/active_memory_redis_capabilities.yaml:29).
- ADP-25: publish does not check event.deployment_id against the bound deployment; refuse a mismatch.
- ADP-26: add a port-level subscribe-ready signal (eager subscribe), so the session can guarantee no loss before the first iteration.

EXTRA GATE: run tests/conformance/active with L9_MEMORY_TEST_REDIS_URL set, so the Redis leg executes (start a local redis-server if available; otherwise CTO-BLOCKER). State the result in each PR body.

=== COMMON (binding for every lane) ===
CAMPAIGN layer3-memory-agent-interaction-repair-v1. Repository Quantum-L9/l9-graphiti-memory, base origin/main 16491ab (release 3.1.0). This is a memory patch-and-repair campaign, not CI work.
OPERATOR DECISIONS (binding):
- D1/D1′: groups are an authorization boundary inside a deployment, enforced in the active store/bus ports and the session as SDK policy. The ADR-065 amendment says it is not a Redis-credential-level boundary.
- D2: the store mints and verifies leases atomically; register refuses a live foreign lease.
- D3: Gate fails closed. A missing, empty, unknown or contradictory status raises; accepted=False raises at the bridge.
- D4 (surgical): only input-value and domain execution failures become MCP isError results. Authorization/authentication refusals keep -32010/-32001.
- D5: the injective key encoding needs no migration and stays inside the ACL patterns {prefix}:v1:{hash}:agent:*|group:*|role:* (no v1 bump).
- D6: the human door stays a documented presence flag.
- D7: the TS client refuses plaintext http only to public hosts.
HARD CONSTRAINTS:
1. SURGICAL RULE (operator): no fix may create work for anyone else.
   - Do not change how agents reach or use memory: MCP tool names and arguments, auth-refusal codes, hook and CLI paths, the Python API Cursor-Governance consumes (pinned 3.0.1), and the bots' vendored TS clients.
   - Existing tests outside your named edit list must pass UNMODIFIED.
   - If a fix needs edits outside your lane, write CTO-QUESTION and do not widen the fix.
2. FORBIDDEN FILES: src/l9_graphite_memory/runtime.py, config/models.py, config/loader.py, contracts/**, authz/policy.py, services/memory_service.py, mcp_tools.py, tools/assurance/render_active_memory_redis_acl.py, docs/adr/ADR-097*, docs/adr/README.md, tools/assurance/validate_adrs.py, tests/conftest.py, tests/unit/test_active_memory_runtime.py, tests/unit/test_mcp_tool_key_error_mapping.py, tests/unit/test_control_plane_transport_parity.py, tests/fixtures/control_plane/*, Makefile, Repo.mk, .l9/repo-workflow.json, AGENTS.md, CONTRIBUTING.md. Any path not in your lane ownership is a CTO-QUESTION BEFORE you edit it.
3. ADRs: only dated sections headed "## Amendment — <topic> (2026-11-22)" appended to your lane's ADRs. No new ADR numbers, no README edit, no rewriting existing text.
4. TESTS: every WI gets a new regression test, tests/regression/test_l3_<lane>_<wi>.py (or tests/conformance/active/test_l3_*.py). It is red on 16491ab and green on your branch, and the PR body says so. Never skip, xfail or weaken a test. Any new skip must match an existing tools/assurance/suite_skip_allowlist.json entry.
5. COMPATIBILITY: public exceptions keep their old bases as mixins; public signatures keep their arity unless your ADR amendment names the break.
6. GATES before publish: make validate (or main's equivalent if PR #157, Core V2 make-v2, has merged first). The PR body states contract impact, migration impact, wiring path, tests, ADR amendment, rollback condition and the WI ids it closes.
7. PUBLISH GATE (collision protocol with the Layer 1 CTO): when a PR is ready, commit it and write
   CTO-STATUS: publish-ready <branch> <head sha> files: <every changed path>
   Then WAIT for a CTO message starting "GATE <branch>" before running authorize-release and PR_REMEDIATE=0 make pr. Meanwhile continue the next PR of your lane if it does not depend on this one. Never merge.
8. Never use rebase, force-push, git add -A/., or bypass flags. Commit with explicit pathspecs.
Start now: bootstrap and register as your system prompt says, then begin ADP-1. Write CTO-STATUS lines as you go.
