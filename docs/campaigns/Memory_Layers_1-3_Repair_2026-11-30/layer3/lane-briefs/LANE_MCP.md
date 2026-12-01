> Launch brief for lane MCP, as sent by `create_session` on 2026-11-22. Recovered verbatim from the CTO session transcript.

LANE: L3-MCP (MCP server error shape, Python and TS remote clients). Lane repository: Quantum-L9/l9-graphiti-memory (attach with add_repo, push). Read the COMMON section at the end first; it is binding.

OWNED FILES (exclusive):
- src/l9_graphite_memory/server.py, ONLY inside MCPServer.handle (~L143-189) and the _human_door_principal docstring (L295-313). Any other server.py line is a CTO-QUESTION first, because two other open PRs edit server.py at L119 and L813.
- src/l9_graphite_memory/remote_client.py (whole file).
- clients/typescript/** (source, tests, package.json version).
- docs/REMOTE_MCP_CONTRACT.md.
- ADR amendments to ADR-014, ADR-098, ADR-103, ADR-108 and ADR-083.
Existing tests you may edit: tests/integration/test_remote_mcp_http.py, tests/integration/test_remote_mcp_oauth.py, tests/unit/test_remote_client.py, clients/typescript/tests/**. Only assertions that D4 makes obsolete may change; never edit tests/unit/test_mcp_tool_key_error_mapping.py.
READ-ONLY: Quantum-L9/Cursor-Governance is this session's source checkout ($HOME/.cursor-governance). Never commit or push there.

BRANCH l3/mcp from fetched origin/main. One PR.

WORK ITEMS:
- MCP-01 (P1, D7): the TS client sends Authorization: Bearer over plaintext http to any host (clients/typescript/src/index.ts:107,231). Refuse http: only for PUBLIC hosts. Keep allowed:
  - loopback;
  - single-label hostnames (Docker service names);
  - .local, .internal and .lan names;
  - RFC1918, link-local and ULA IP literals.
  The repo's own tests use http://memory.local, and the bots (SEO-Bot, Website-Bot, LLM-Router) vendor this client and read L9_MEMORY_URL; none may break. Bump package.json 3.0.0 → 3.0.1. Run `npm run verify:all` and state the result.
- MCP-02 (D4, surgical): MCPServer.handle returns tool execution failures as JSON-RPC errors (server.py:170-189). Change ONLY input-value and domain execution failures (ValueError/TypeError raised by a handler, and non-authorization L9MemoryError) into tools/call results with isError:true and a text content item carrying the error type and message. These keep their current JSON-RPC codes:
  - authorization and authentication refusals (-32010 with AuthorizationError, -32001);
  - envelope and params-shape errors (-32602 for params not an object, missing tool name, arguments not an object);
  - unknown tool.
  In the same PR, remote_client.py (~564-575, 672-675) maps the new isError results back to the SAME exception types and RemoteFailureKind it produces today, so RemoteMemoryClient callers see no difference. The TS client already reads isError (index.ts:224).
  PROOF: run Cursor-Governance's tests/ops/memory/test_cross_repo_lifecycle.py unmodified against your branch's server, if it can target a local checkout. Otherwise explain why it is unaffected; its refusal case at :1292 is an authorization refusal that keeps -32010.
- MCP-03 (P1): remote_client.py speaks only the signed-agent assertion (:223-298), but since ADR-100 only OAuth is a hosted door (ARCHITECTURE.md:29-43). Add an optional bearer token-provider credential source (a callable returning an access token; no refresh logic). Keep the signed-agent path the unchanged default.
- MCP-04: RemoteFailureKind (remote_client.py:134-147) has no "outcome unknown". Add OUTCOME_UNKNOWN for a timeout or 5xx after a write request was sent. Generate an idempotency_key client-side for write calls that lack one, and leave one the caller supplied untouched. Existing kinds keep their meaning.
- MCP-05: only notifications/initialized returns None (server.py:158). Any other request without an id is a notification and must get no response, per the MCP/JSON-RPC spec.
- MCP-06 (D6, docs only): correct the _human_door_principal docstring to say it is a local-stdio presence flag whose value is not compared. Add an ADR-083 amendment saying the same and noting that HTTP never consults it (server.py:401-415). No behaviour change.

=== COMMON (binding for every lane) ===
CAMPAIGN layer3-memory-agent-interaction-repair-v1. Repository Quantum-L9/l9-graphiti-memory, base origin/main 16491ab (release 3.1.0). This is a memory patch-and-repair campaign, not CI work.
OPERATOR DECISIONS (binding):
- D1/D1′: groups are an authorization boundary, enforced as SDK policy.
- D2: the store mints and verifies leases atomically.
- D3: Gate fails closed.
- D4 (surgical): only input/domain execution failures become MCP isError results; auth refusals keep -32010/-32001.
- D5: the injective key encoding needs no migration.
- D6: the human door stays a documented presence flag.
- D7 (surgical): the TS client refuses plaintext http only to public hosts; TS 3.0.1.
HARD CONSTRAINTS:
1. SURGICAL RULE (operator): no fix may create work for anyone else.
   - Do not change how agents reach or use memory: MCP tool names and arguments, auth-refusal codes, hook and CLI paths, the Python API Cursor-Governance consumes (pinned 3.0.1), and the bots' vendored TS clients.
   - Existing tests outside your named edit list must pass UNMODIFIED.
   - If a fix needs edits outside your lane, write CTO-QUESTION and do not widen the fix.
2. FORBIDDEN FILES: src/l9_graphite_memory/runtime.py, config/models.py, config/loader.py, contracts/**, authz/policy.py, services/memory_service.py, mcp_tools.py, tools/assurance/render_active_memory_redis_acl.py, docs/adr/ADR-097*, docs/adr/README.md, tools/assurance/validate_adrs.py, tests/conftest.py, tests/unit/test_active_memory_runtime.py, tests/unit/test_mcp_tool_key_error_mapping.py, tests/unit/test_control_plane_transport_parity.py, tests/fixtures/control_plane/*, Makefile, Repo.mk, .l9/repo-workflow.json, AGENTS.md, CONTRIBUTING.md. Any path not in your lane ownership is a CTO-QUESTION BEFORE you edit it.
3. ADRs: only dated sections headed "## Amendment — <topic> (2026-11-22)" appended to your lane's ADRs. No new ADR numbers, no README edit, no rewriting existing text.
4. TESTS: every WI gets a new regression test, tests/regression/test_l3_mcp_<wi>.py (TS tests in clients/typescript/tests). It is red on 16491ab and green on your branch, and the PR body says so. Never skip, xfail or weaken a test.
5. COMPATIBILITY: public signatures keep their arity unless your ADR amendment names the break.
6. GATES before publish: make validate (or main's equivalent if PR #157 has merged first) plus npm run verify:all. The PR body states contract impact, migration impact, wiring path, tests, ADR amendment, rollback condition and the WI ids.
7. PUBLISH GATE: when ready, commit and write
   CTO-STATUS: publish-ready <branch> <head sha> files: <every changed path>
   Then WAIT for a CTO message starting "GATE <branch>" before running authorize-release and PR_REMEDIATE=0 make pr. Never merge.
8. Never use rebase, force-push, git add -A/., or bypass flags. Commit with explicit pathspecs.
Start now: bootstrap and register as your system prompt says, then begin. Write CTO-STATUS lines as you go.
