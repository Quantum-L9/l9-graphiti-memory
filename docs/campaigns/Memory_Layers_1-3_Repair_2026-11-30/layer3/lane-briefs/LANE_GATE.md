> Launch brief for lane GATE, as sent by `create_session` on 2026-11-22. Recovered verbatim from the CTO session transcript.

LANE: L3-GATE (Gate bridge, attribution, SDK facade). Lane repository: Quantum-L9/l9-graphiti-memory (attach with add_repo, push). Read the COMMON section at the end first; it is binding.

OWNED FILES (exclusive): src/l9_graphite_memory/integrations/{gate_client,constellation,transport_packet,session}.py; services/generated_data.py (line 62 only); sdk.py; ports/constellation.py (only if needed); ADR amendments to ADR-026 and ADR-060. Existing tests you may edit: tests/unit/test_canonical_gate_client.py, tests/unit/test_constellation_bridge.py, tests/unit/test_canonical_transport_packet.py. Never edit tests/fixtures/control_plane/* or tests/unit/test_control_plane_transport_parity.py; put any fixture you need inside your new tests/regression/test_l3_gate_*.py.

BINDING CONTRACT FROM LAYER 1:
- F06 is strict MAINTAIN with no exception: a write carrying `supersedes` needs MAINTAIN, hook principals included. integrations/session.py must not rely on hook supersession.
- Upcoming from L1: an opaque operation key `operation:<hex>` and a namespace grammar with no fnmatch metacharacters. Do not conflict with either.

PINNED SDK: constellation-node-sdk 1.0.1 @ a770e85 (uv.lock). The SDK is NOT installed in CI:
- test receipt and bridge logic with SDK-free fakes;
- also run once locally with `uv sync --extra constellation` and state the result in the PR body.
SDK facts (packet.py at a770e85):
- root correlation_id defaults to str(packet_id) (:282), and derive preserves it (:121);
- native TransportLineage root_id/generation exists (:38,141-144);
- create_transport_packet accepts idempotency_key (:258) and provenance: RoutingProvenance (:261), and always sets packet_id = uuid4() (:264).

BRANCH l3/gate from fetched origin/main. One PR.

WORK ITEMS:
- GATE-01 (P1, D3): _status_of defaults a missing or empty status to "accepted" (gate_client.py:102-104), and :123 accepts when the status is in the accepted set or accepted is True. Today {}, None and {'error':..} yield accepted=True. Raise GateMalformedReceiptError on a missing, empty or non-mapping payload, on an unknown status, and on a status contradicting the accepted field.
- GATE-02 (D3): GateMemoryBridge._dispatch returns an accepted=False receipt as a normal value (constellation.py:124-134). Raise instead.
- GATE-03 (P1): response correlation is copied but never checked, and receipt.packet_id is synthesized from the request (gate_client.py:133,140), so the bridge's packet check is tautological. Require response.header.correlation_id == request.header.correlation_id, and stop synthesizing evidence from the request.
- GATE-04: the lineage check is tautological, because the adapter appends its own tuple (transport_packet.py:125-156) and the bridge checks it (constellation.py:105-114). Read the SDK-native lineage.
- GATE-05: error mapping (gate_client.py:60,84-93) must distinguish:
  - a pre-send policy ValueError, which gets its own pre-send error, not "malformed receipt";
  - 404 and 429, distinct from unavailable;
  - a timeout or 5xx after send, which becomes "outcome unknown";
  - a ValidationError from GateDispatchReceipt construction (gate_client.py:132-141), which must be wrapped;
  - TransportValidationError and stray OSError, which must be mapped.
  New types subclass the existing ones, so existing except clauses still catch them.
- GATE-06: pass the request's idempotency_key into the packet (transport_packet.py:182-187). Do NOT promise a stable packet_id; de-duplicate by key.
- GATE-07: ahealth treats any dict as healthy (gate_client.py:228-242). Read ok/status from the body.
- GATE-08: dispatch_root passes the raw trace_id (constellation.py:93,121), but the factory strips it (transport_packet.py:186,197). Normalize or reject padding once, in dispatch_root.
- GATE-09: caller-supplied source_agent_id overrides the principal at integrations/session.py:68 and services/generated_data.py:62, contradicting ADR-083:205. The authenticated principal.agent_id wins. Keep the field accepted for compatibility (ignored, or validated equal) so no caller breaks.
- GATE-10: evaluate SDK provenance=RoutingProvenance against ADR-026:61-65. Attach it if it fits without a breaking change to what Gate receives; otherwise write the ADR-026 amendment stating that per-agent authority does not cross the boundary. Record the decision either way.
- GATE-11: MemorySDK.principal is publicly writable (sdk.py:62), but its docstring promises it binds once. Make it a read-only property.

=== COMMON (binding for every lane) ===
CAMPAIGN layer3-memory-agent-interaction-repair-v1. Repository Quantum-L9/l9-graphiti-memory, base origin/main 16491ab (release 3.1.0). This is a memory patch-and-repair campaign, not CI work.
OPERATOR DECISIONS (binding):
- D1/D1′: groups are an authorization boundary, enforced as SDK policy.
- D2: the store mints and verifies leases atomically.
- D3: Gate fails closed. A missing, empty, unknown or contradictory status raises; accepted=False raises at the bridge.
- D4 (surgical): only input/domain execution failures become MCP isError results; auth refusals keep -32010/-32001.
- D5: the injective key encoding needs no migration.
- D6: the human door stays a documented presence flag.
- D7: the TS client refuses plaintext http only to public hosts.
HARD CONSTRAINTS:
1. SURGICAL RULE (operator): no fix may create work for anyone else.
   - Do not change how agents reach or use memory: MCP tool names and arguments, auth-refusal codes, hook and CLI paths, the Python API Cursor-Governance consumes (pinned 3.0.1), and the bots' vendored TS clients.
   - Existing tests outside your named edit list must pass UNMODIFIED.
   - If a fix needs edits outside your lane, write CTO-QUESTION and do not widen the fix.
2. FORBIDDEN FILES: src/l9_graphite_memory/runtime.py, config/models.py, config/loader.py, contracts/**, authz/policy.py, services/memory_service.py, mcp_tools.py, tools/assurance/render_active_memory_redis_acl.py, docs/adr/ADR-097*, docs/adr/README.md, tools/assurance/validate_adrs.py, tests/conftest.py, tests/unit/test_active_memory_runtime.py, tests/unit/test_mcp_tool_key_error_mapping.py, tests/unit/test_control_plane_transport_parity.py, tests/fixtures/control_plane/*, Makefile, Repo.mk, .l9/repo-workflow.json, AGENTS.md, CONTRIBUTING.md. Any path not in your lane ownership is a CTO-QUESTION BEFORE you edit it.
3. ADRs: only dated sections headed "## Amendment — <topic> (2026-11-22)" appended to your lane's ADRs. No new ADR numbers, no README edit, no rewriting existing text.
4. TESTS: every WI gets a new regression test, tests/regression/test_l3_gate_<wi>.py. It is red on 16491ab and green on your branch, and the PR body says so. Never skip, xfail or weaken a test. Any new skip must match an existing tools/assurance/suite_skip_allowlist.json entry.
5. COMPATIBILITY: public exceptions keep their old bases; public signatures keep their arity unless your ADR amendment names the break.
6. GATES before publish: make validate (or main's equivalent if PR #157 has merged first). The PR body states contract impact, migration impact, wiring path, tests, ADR amendment, rollback condition and the WI ids.
7. PUBLISH GATE: when ready, commit and write
   CTO-STATUS: publish-ready <branch> <head sha> files: <every changed path>
   Then WAIT for a CTO message starting "GATE <branch>" before running authorize-release and PR_REMEDIATE=0 make pr. Never merge.
8. Never use rebase, force-push, git add -A/., or bypass flags. Commit with explicit pathspecs.
Start now: bootstrap and register as your system prompt says, then begin. Write CTO-STATUS lines as you go.
