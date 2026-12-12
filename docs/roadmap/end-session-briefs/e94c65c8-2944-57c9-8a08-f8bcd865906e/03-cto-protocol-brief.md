# End-session brief 3 of 3 — CTO protocol brief

Session `e94c65c8-2944-57c9-8a08-f8bcd865906e` · mode `/lcto` · PR #339 · written 2026-12-12 06:12 EST

**Contract.** This brief ranks above briefs 1 and 2 in value. It turns the CTO operating lens on the protocol itself: `/lcto` (`governance/cto-mode/MODE.yaml`) and `/lcto-pec` (`governance/lcto-pec-mode/MODE.yaml`), with their commands, hooks and gates. Proposals here are proposals: none is admitted, and each needs the owner's decision before it changes a MODE file.

## Standing protocol lessons (governance/cto-mode/MODE.yaml protocol_lessons)

1. L-1 [proposal] PROPOSAL: a governed operator-broadcast record, one exact subject that the operator signs or records once (for example a GitHub record such as the merge line authorize_merge.py already checks). Each root session verifies that record instead of asking for its own paste, which ends the N manual confirmations. It needs an owner decision, and it adds no authority until admitted. — `governance/cto-mode/MODE.yaml`
2. L-2 [lane-pr-g] In lane PR-G: in ops/autonomy/coding_agent_binding_gate.py, admit exactly the three CP-1 brief files of one session folder for a CTO, and resolve a relative path at the workspace root. Every other CTO refusal is kept. — `ops/autonomy/coding_agent_binding_gate.py`

## Run outcome and timeline

- Campaign mem-conv-12-10, Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW, reporting to master session_017xwbxwDPvH4MJLZ28guzpY.
- Day 1 (2026-12-11): Memory v3.4.8 published and deployed (#322/#323/#324, receipt #326, tag v3.4.8; release, publish, container and l9-deploy runs all success). Window fix #325; MEM-AUTO-RELEASE #329; Postgres bounds #330; MEM-HANG #331; ADR-109 #328; org namespace #332 (ADR-111) merged by the master at 28e89954.
- Night 2026-12-11/12: operator directive MEM-PR-CONVERGENCE-2026-12-11, typed in this session, closed COMPLETE. All 7 PRs plus the #335 carrier #344 merged via stack_safe_merge at green heads: #334, #338, #336, #337, #341, #335, #344, #339. Final main is 139736256c241ee2183712ccc1b228eb3eb5d715.
- Findings F01 (release idempotency by receipt digest), F02 (finite startup lock bound), F03 (migration keeps correction semantics) and F04 (incomplete migration exits nonzero) are all FIXED AND VERIFIED, each with tests that fail on the pre-fix code.
- Combined validation on 13973625 (#346): make validate PASS (full suite 4793 passed, 189 service-gated skips); focused real-PG16 suites all PASS; main CI green. Production, a live release and a hosted migration are NOT DEMONSTRATED.
- Hosted MCP hang, episode 1: 03:30Z to about 03:53Z, ended by an operator restart (evidence /root/mem-hang-*). Episode 2: from 06:05Z, still hung at 10:50Z with no restart (readyz 200 throughout; authenticated tools/call and tools/list time out). Inferred cause: 3.4.8's unbounded 8-worker tool pool. The fixes #330/#331 are on main but not deployed.
- Cross-agent reuse demonstrated on day 1 (receipts 0c475d4b, 4e5a9e12, 17764d6b). The overnight consumption witness (#350) was blocked by the hang.

## Where coordination stalled

- Merge authority changed at least six times overnight (master merges, auditor, operator-only, no-auditor, sub-CTO merges, the operator's 7-PR directive). Each change needed a builder re-brief, and two briefs were written that never ran.
- This session's auto-mode classifier refused every merge not covered by an operator instruction typed in this session (#333, #340, #342, #346, #347, #348, #349, #350). Relayed rulings never cleared it, so docs-only evidence PRs pile up on the operator list.
- The auditor patch route for #335 failed three ways: text relay with HTML-escaping corruption; a gate requiring the cto-grants entry's cto_session to equal the builder's CTO; and finally the auditor was removed from the Memory lane.
- Hosted MCP hang episode 2 has stalled every live-evidence lane (consumption witness, live hook-write rows, relay flush) for more than 4.5 hours, because a restart needs the operator on C1.

## Waste in time, tokens and sessions

- MEM-AUDITOR and MEM-AUDITOR-GRANT-REBIND (#345, closed) and the 3.4.9 release cut (dropped) were all superseded by rulings.
- Twenty-minute hang-watch sweeps over a hang that only an operator restart can clear; each sweep costs a turn and finds no change.
- Docs evidence PRs cannot merge from this session, so their value waits for the operator.

## What scaled

- With operator merge authority typed in-session, 8 PRs merged in about 2 hours with per-head qualification, finding→test tables and thread resolution with evidence.
- Builder lanes with SPEC, WRITE PATHS, PUBLISH and PR_REMEDIATE=1 self-remediated red CI and produced finding→test tables without prompting.
- Read-only evidence agents (FIXES-LANDED mapping, combined validation) gave row-per-claim proof with NOT DEMONSTRATED stated honestly.

## Gaps in MODE.yaml, commands, hooks and gates

- No machine-readable merge-authority record that both the CTO gates and the host classifier read; relayed operator rulings do not move the classifier.
- The auditor's commission check requires an operator-typed /lcto; a CTO commissioned by a typed mission prompt cannot host an auditor.
- registered_auditors matches only the builder's own CTO, so a master-owned auditor cannot serve a sub-CTO lane without a second grant entry.
- There is no operator-paging path from a CTO session for a production restart: the hang sat for 4.5+ hours while the operator slept.
- /readyz reports ready while the authenticated MCP path is wedged, so readiness does not cover the tool path.

## Changes ranked by leverage, each naming its files

1. Bind readiness to the MCP tool path, so a wedged tool pool fails /readyz and the deploy supervisor restarts it. Ship the undeployed #330/#331 bounds via a release. — `src/l9_graphite_memory/server.py`, `.l9/deployment.yaml`
2. A machine-readable merge-authority record per campaign (operator-signed) that local_execution_gate and the CTO prompt context read, so relayed rulings stop bouncing off the classifier. — `ops/config/merge-authority.json`, `governance/cto-mode/MODE.yaml`, `ops/autonomy/merge_gate.py`
3. registered_auditors accepts an auditor registered by the builder CTO's master (delegation hop), not only the direct CTO. — `ops/autonomy/coding_agent_binding_gate.py`
4. Accept the operator-typed mission event as the auditor commission event when the CTO was adopted by a master (register-cto --reports-to). — `ops/autonomy/cto_mode.py`, `ops/autonomy/session_role.py`

## /lcto vs /lcto-pec: converge or separate

- This session ran /lcto only, with Claude Code builder sessions; /lcto-pec was not run.
- UNKNOWN for anything this session did not run.
