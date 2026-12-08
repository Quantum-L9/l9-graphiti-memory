Brief-Kind: builder

# CTO ASSIGN MEM-I4 to pool slot P1 (MEM-ISSUES) — a quarantined reuse is never reported as success, at the operation-result contract

This lane comes from the master's directive, relaying operator input: "Truthful outcomes: a quarantined reuse must not be reported as success, at the operation-result contract."

Facts the CTO established at memory main 405639f. Re-verify them:
- #274 (unreleased; tag v3.4.5 precedes it) made `GeneratedDataService.record_reuse` (`src/l9_graphite_memory/services/generated_data.py` around 282-305) map write status quarantined → `MemoryReuseStatus.QUARANTINED`. `tests/unit/test_reuse_status_mapping.py` covers the service level.
- The fallthrough `else: status = MemoryReuseStatus.RECORDED` maps ANY other write status (admitted, superseded, any future or unknown status) to RECORDED. That is a denylist. Only `admitted` is a recorded reuse.
- The operation-result contract is what the caller of the MCP tool `memory.record_reuse` (`src/l9_graphite_memory/mcp_tools.py:618`, `:1478-1482`) and any HTTP route for it receives. Whether that envelope reports success (an `ok`/`isError`/operation-status field, or the HTTP status) for a quarantined or rejected reuse has NOT been verified.

## WORK
1. Service: map by allowlist.
   - admitted → RECORDED, duplicate → DUPLICATE, quarantined → QUARANTINED, rejected → REJECTED.
   - Any other write status is not reported as RECORDED. Map it to REJECTED with a reason naming the unrecognized status. Add no new enum value; this is no new semantic primitive.
2. Operation-result contract: trace `memory.record_reuse` from the MCP tool, and any HTTP route found in `server.py` or the routers, to what the caller receives.
   - A QUARANTINED or REJECTED reuse must not be presented as success by any success-indicating field of that envelope.
   - If it is, fix the result shaping at the narrowest point, in the paths below, and keep every other tool's behaviour unchanged.
3. Witness tests `tests/unit/test_reuse_operation_result.py`, driven through the MCP tool dispatcher (and the HTTP route if one exists), with admission faked to return each write status. They prove:
   - admitted → recorded and success;
   - duplicate → duplicate;
   - quarantined → status quarantined and NOT success;
   - rejected → NOT success;
   - unknown → NOT recorded.
4. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I4.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I4.md`
- `src/l9_graphite_memory/services/generated_data.py`
- `src/l9_graphite_memory/mcp_tools.py`
- `tests/unit/test_reuse_operation_result.py`

## NON-GOALS
- No admission-policy, grant, namespace or hook change. No release, tag or deploy. No C1 action. Never a secret value.
- `tests/unit/test_reuse_status_mapping.py` stays byte-identical. No change to other MCP tools' results.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I4.md`
- record_reuse reports RECORDED only for an admitted write status; an unknown status yields REJECTED with a reason, proven by a test.
- Through the MCP tool `memory.record_reuse`, a quarantined reuse carries status quarantined and no success indication; a rejected one likewise. Both are proven by tests at the tool boundary.
- If an HTTP route for record_reuse exists, the same holds there, proven by a test; if none exists, the PR states so with the search that showed it.
- tests/unit/test_reuse_status_mapping.py is byte-identical to main, and the PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge. You still own memory#285 until it merges.

## OPERATOR DECISIONS (binding)
The operator-decision block in your launch brief still binds. New since launch: MEM7 A, MEM8, MEM9 A, MEM10 then MEM14 (own auditor), MEM11 (deployment profile unchanged pending operator), MEM12, MEM13.
