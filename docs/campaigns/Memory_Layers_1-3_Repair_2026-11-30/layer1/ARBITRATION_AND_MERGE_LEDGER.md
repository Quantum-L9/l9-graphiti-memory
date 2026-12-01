# Layer 1 path lock — Quantum-L9/l9-graphiti-memory (campaign layer1-memory-repair-v1)
Held from 2026-11-22 ~18:45Z until each lane's PR merges. A Layer 2 change to a held path is sequenced after the owning lane merges, or stacked on its branch with CTO agreement. Never edited concurrently.

| Held path | Lane | Releases on |
|---|---|---|
| src/l9_graphite_memory/curation/procedural.py | SEC | SEC merge |
| src/l9_graphite_memory/mcp_tools.py | SEC | SEC merge |
| src/l9_graphite_memory/services/memory_service.py | SVC (+ follow-on F13 callers, F01 wiring) | SVC follow-on merge |
| src/l9_graphite_memory/admission/** | ADM | ADM merge |
| src/l9_graphite_memory/contracts/{requests,memory,identity,projection}.py, contracts/limits.py (new) | CON | CON merge |
| src/l9_graphite_memory/authz/policy.py | CON | CON merge |
| src/l9_graphite_memory/ports/record_store.py | STO | STO merge |
| src/l9_graphite_memory/adapters/{postgres_store,sqlite_store,in_memory_store}.py | STO | STO merge |
| src/l9_graphite_memory/runtime.py | STO | STO merge |
| src/l9_graphite_memory/contracts/receipts.py | STO | STO merge |
| src/l9_graphite_memory/services/outbox_worker.py | STO | STO merge |
| bypass scanner + config | STO | STO merge |
| tests/conftest.py, tests/conformance/test_shared_canonical_store.py | P | P merge |
| tests/regression/test_l1_*.py, tests/conformance/test_l1_*.py | all L1 | — (namespace reserved) |
| docs/adr/ new amendment files (next free numbers) | SVC, CON, STO, SEC | merge; ADR number collisions renumber the later PR |

Pending follow-on (reserved for L1): get_record callers in graph/evidence.py, graph/service.py, retrieval/planner.py (F13 tenant-scoped read migration).
Interface changes Layer 2 must build on, not around: tenant-scoped get_record (STO); SearchReceipt truncation field (STO); namespace length/grammar constant (CON); opaque operation key format (SVC); complete_deletion capability (STO); supersedes requires MAINTAIN (SVC).

## ADR ownership (CTO decision 2026-11-22 ~19:20Z, collision-free: amend existing ADRs with dated sections, no new ADR numbers, no README/validator edits)
| ADR file | Lane |
|---|---|
| docs/adr/ADR-075-scheduled-canonical-memory-maintenance.md | SVC (F06) |
| docs/adr/ADR-007-admission-and-quarantine.md | SVC (F12) |
| docs/adr/ADR-006-namespace-authorization.md | CON (F14, bounds) |
| docs/adr/ADR-036-canonical-write-bypass-enforcement.md | STO (F05) |
| docs/adr/ADR-072-shared-canonical-store-backend.md | STO (L1-05, F03, F04, L1-06, F13) |
| docs/adr/ADR-039-retrieval-planning-and-tier-fusion.md | STO (F01) |
| docs/adr/README.md, tools/assurance/validate_adrs.py | nobody (frozen) |

## Arbitration registry (CTO is sole collision authority for Layers 1, 2, 3 on Quantum-L9/l9-graphiti-memory)
| Layer | Agent/session | Claimed paths | Status |
|---|---|---|---|
| L1 | six lanes above | as listed | active |
| L2 | (not yet registered) | — | pending contact |
| L3 | (not yet registered) | — | pending contact |
Rule: first registered owner holds a path until its PR merges; a later layer sequences after it or stacks on its branch with CTO agreement. Interfaces listed above are build-on, never build-around.

## Update 2026-11-22 20:40Z — Layer 2 discovered from open PRs (it did NOT contact the CTO)
| L2 PR | Lane | Paths |
|---|---|---|
| #152 l2-m/maintenance-safety | M | docs/adr/ADR-075 (RELEASED to L2-M; SVC moved F06 to ADR-007), maintenance/planner.py, maintenance/service.py, tests/regression/test_l2_m_* |
| #155 fix/l2-x-extraction-integrity | X | docs/adr/ADR-048, config/{loader,models}.py, extraction/{atomic,distiller}.py, mcp_tools.py (SEC hold released: #148 never edited it), server.py, tests/regression/test_l2_x_*, tests/unit/test_mcp_tool_key_error_mapping.py |
| #156 lane-r/retrieval-readiness-graph-support | R | docs/adr/ADR-097, adapters/{graphiti_projection,neo4j_graph_intelligence,neo4j_graph_templates}.py, graph/evidence.py, retrieval/budget.py, runtime.py, server.py, tests/regression/test_l2_r_*, tests/unit/test_active_memory_runtime.py |
Shared-file pairs (merge-tree clean at 20:40Z): runtime.py L1-STO #154 x L2-R #156; server.py L2-X #155 x L2-R #156; ADR-075 resolved by move.
Sequencing: L1 F13 caller follow-on (graph/evidence.py) waits for #156 merge. CON actor-bound follow-on touches contracts/{receipts,maintenance}.py: no L2 claim.
CON folds limits.py into identity.py (no edit to tools/assurance/generate_validation_evidence.py — V-011 pin 149 stays).
Core: Analyze (central Core) still failing on #154/#155/#156 as of 19:30Z. No GATE.
L3: not yet registered.

## Update 21:15Z — make-v2 migration (operator: lane P)
| Path | Owner | Releases on |
|---|---|---|
| Repo.mk | L1 lane P-CI (branch l1-repair/p-ci) | P-CI merge |
| Makefile (generated) | L1 lane P-CI | P-CI merge |
| .l9/repo-workflow.json | L1 lane P-CI | P-CI merge |
Merge order now: P-CI FIRST, then SEC -> P(#150) -> ADM -> CON -> SVC -> STO; each merges origin/main after P-CI. L2 PRs #152/#155/#156 also need main merged after P-CI to pass Analyze.

## Check-in 3 (21:27Z)
Open PRs: L1 #148 a8eaead8, #149 07803890, #150 8cd66131, #151 4f9cb2fd (ADR-075 dropped), #153 1e4780b1, #154 d5befa36; L2 #152 90198eb1, #155 7bb37cf0, #156 b308727d; #147 d557bc74.
Shared files now: runtime.py (#154 L1-STO x #156 L2-R), server.py (#155 x #156, both L2). ADR-075 no longer shared.
P received CTO ASSIGN P-CI at 21:26:55Z; P-CI PR not yet open. P mode evidence: "mode": "ACTIVE", bundle @f8e44d1536cb, projection_sha256 b432ab63...
No GATE: Analyze still fails repo-side (REPO_TEST_FULL) until P-CI merges.

## 21:28Z COLLISION RESOLVED — make-v2
L2 CTO session_013kCcgKxhNRUhG92WYHzfFa announced L2 Lane M (session_013kCcgP2vxKgfS22YpurkTU) owns make-v2 (Repo.mk, Makefile, .l9/repo-workflow.json), "with the operator's approval". L1 had assigned P the same, also under an operator decision. Neither had published. CTO decision: L2 Lane M is SOLE owner; L1 P stood down. Operator may reverse.
L2 CTO is registered: session_013kCcgKxhNRUhG92WYHzfFa. L2 agents: Lane M session_013kCcgP2vxKgfS22YpurkTU (+ X, R unknown sessions).
21:29Z L2 future claim (not started): L2 Lane P (projection erasure P-01..03): services/outbox_worker.py (project/retire/erase branches), adapters/graphiti_projection.py (remove path), claim_outbox hunk in postgres_store.py + sqlite_store.py. GATED on: L1 STO #154 merged AND F05 follow-on (SVC delegator then STO) merged. L2 CTO will send exact hunks for merge-tree check before launch. L2 make-v2 owner renamed L2-CI-MV2 (session_013kCcgP2vxKgfS22YpurkTU).

## 21:45Z make-v2 ownership REVERSED (final)
P published #157 (l1-repair/p-ci, c21e844, 21:34Z) racing the stand-down. L2 CTO found the overlap at its gate, did NOT publish, and retired L2-CI-MV2; L2 claims none of the three files. Owner: L1 lane P, PR #157: Repo.mk, Makefile, .l9/repo-workflow.json + CONTRIBUTING.md, tools/assurance/check_recursive_alignment.py, docs/adr/ADR-104 amendment, AGENTS.md append-only correction (if needed).
#157 Core run (Core 09ad36b): REPO_TEST_FULL cleared (BOUNDED). Residual pre-existing on main: UNKNOWN_SCRIPT -q) scripts/validate_release.sh:191; UNKNOWN_SCRIPT --cov-branch ci.yml:150; ZERO_TESTS l9-repository-corpus-projection.yml:149. Sent to Core architect as judge gaps by L2 CTO. Those three files: unowned, frozen.
Merge order: #157 first.

## 21:52Z LAYER 3 REGISTERED — CTO L3 session_013kCcgPdPdsxF1gU2ULgwmG — CLEARANCE GRANTED (conditional)
L3 owns: active/{redis_adapters,inmemory,null_adapters,models,ports,errors,deployment,credentials,client,lifecycle,__init__}.py; integrations/{gate_client,constellation,transport_packet,session}.py; services/generated_data.py:62; sdk.py; ports/constellation.py; server.py ONLY handle() L143-189 + _human_door_principal L295-313; remote_client.py; clients/typescript/**; docs/{REMOTE_MCP_CONTRACT,ACTIVE_MEMORY_SDK}.md; tests/conformance/active/**; tests/unit/active/**; tests/unit/test_{canonical_gate_client,constellation_bridge,canonical_transport_packet,remote_client}.py; tests/integration/test_remote_mcp_*; tests/regression/test_l3_*; ADR-014,026,060,065,067,068,083,098,103,108 (amendments).
Conditions: tests/unit/test_control_plane_transport_parity.py held by L1 SVC #151 -> after merge or new test_l3 file (asked which file).
Held items: XL-01 already fixed in #154 (drop); XL-02 runtime.py after #154+#156; XL-03 config/models.py after #155 (or L2 takes); XL-04 factory.py + test_active_memory_runtime.py after #156; XL-05 after #155; XL-07 ADR-097 after #156 (or L2 takes).
L3 must pre-clear new paths and send file lists before publish.
21:51Z L3 accepted all conditions. Fixtures -> new tests/regression/test_l3_gate_*.py; does NOT touch tests/unit/test_control_plane_transport_parity.py or tests/fixtures/control_plane/**. L3 launching ADP, SES, GATE, MCP; XL lane held until blockers merge (XL-02 after #154+#156; XL-03/XL-05 after #155; XL-04/XL-07 after #156).

## Check-in 4 (21:55Z)
#157 c2385726: Repo.mk, Makefile, .l9/repo-workflow.json, CONTRIBUTING.md, ADR-104, tools/assurance/check_recursive_alignment.py, AGENTS.md (+10/-0, append-only verified). Analyze still red on Core 09ad36b, ONLY pre-existing judge gaps: UNKNOWN_SCRIPT -q) (validate_release.sh:191), --cov-branch (ci.yml:150), ZERO_TESTS (corpus-projection.yml:149). With Core architect via L2 CTO.
All other open PRs: validate green, Analyze red. No L3 PR yet. No new shared files beyond runtime.py (#154/#156), server.py (#155/#156). No GATE.
22:15Z #157 re-run on Core 7657bbf (run 45073940734): UNKNOWN_SCRIPT/ZERO_TESTS cleared; new FULL_PYTEST x2 + COLLECT_ONLY, suite_pass=false, verification skipped -> still red. REMEDIATE sent to lane P; evidence to L2 CTO for Core. Other checks on #157 all green, mergeable=true.

## 22:54Z L3 published + cleared
#158 l3/gate c3cc7bf1 — integrations/**, ports/constellation.py, sdk.py, services/generated_data.py, tests/unit/test_canonical_gate_client.py, test_l3_gate_*, ADR-026/060. No shared file.
#159 l3/mcp 2a5f1fd4 — server.py (@@143-205, @@296 docstring), remote_client.py, clients/typescript/**, docs/REMOTE_MCP_CONTRACT.md, ADR-014/083/098/103/108, test_l3_mcp_*. merge-tree x #155, x #156 clean.
l3/adp-1 ac9a97c cleared (active/* subset, ADR-067/068, tests/conformance/active/test_l3_adp_*, tests/unit/active/test_redis_acl_renderer.py).
#157 remaining blocker: ci.yml validate "Collect coverage report" = full-suite pytest on pull_request (FULL_PYTEST). ci.yml + scripts/validate_release.sh unowned; OPERATOR decision pending (how to bound the PR lane).
Core architect 22:31Z: Core main 3d81c60; same make-v2 recipe issued to CEG#550, EIE#402, Gate_SDK#84, Constellation.Gate#48 (not this campaign).
23:20Z L3: #160 = l3/adp-1. Cleared l3/adp-2 4153e73 (stacked on #160; active/{credentials,deployment(base only),errors,inmemory,lifecycle(import + base),models,null_adapters,ports,redis_adapters}.py, ADR-065/067/068, test_l3_adp_06..19) and l3/adp-3 671d3d5 (stacked on adp-2). SES: tests/external_runtime/test_concurrent_heartbeat.py cleared. No collision with L1/L2.
23:55Z L3: #160 adp-1, #161 adp-2, #162 adp-3 published (stacked). l3/ses 61fc742 cleared (stacked on #162; ADR-067 + lifecycle.py shared only within L3 stack). #157 still open; ci.yml PR-lane decision still pending with operator.

## 2026-11-23 ~16:00Z
#147 merged by operator 15:50Z (main 26da73f). Operator: "either way we need to do that" -> land repo-side fix. CTO chose option (a): bounded PR lane incl PG (tests/unit regression security conformance integration) + own cov floor; full suite on schedule/dispatch + nightly cron. Owner: L1 lane P in #157; scope widened to .github/workflows/ci.yml + scripts/validate_release.sh (no open PR touches them).
2026-11-23 operator approved P-PIN follow-on (after #157 merges): Core refs 89c9bc4e -> ff4d6c9a (# v2) in release-container.yml + the analyze-semgrep caller; SHA-pin all GitHub-owned actions with version comments. Owner lane P. Paths: .github/workflows/* (sequenced after #157, which holds ci.yml).
Operator: L9-Ops-MCP is retired drift; not in this repo's CI. Refs remain in config/group_registry.yaml:205-207 (memory namespace) + historical docs/ADRs.

## 2026-11-23 18:15Z STACK ON #157
#157 faf13b12 GREEN (Analyze success 16:22Z, validate success, 16 success/4 skipped/Sonar cancelled; mergeable; 0 threads) -> awaiting operator merge.
Operator ruling relayed by L3: no waiting; stack. L1 #148/#149/#150/#151/#153/#154 merge-tree x #157 clean -> GATE sent (merge origin/l1-repair/p-ci, retarget base, make pr). L3 #158/#159/#160 cleared to stack on #157. delete_branch_on_merge=true -> auto-retarget to main on #157 merge.
L3 XL-02 cleared stacked on #154 (runtime.py L98-106). XL-03 (#155) and XL-07 (#156) need L2 CTO consent. XL-08 RUNBOOK.md cleared on main. XL-04 proposed drop (operator). XL-05 closed (no change).
18:15Z L2 consent: XL-03 = L3 PR stacked on #155 (validator only; not ingest-root hunk; base after #155 merges p-ci+main). XL-07 = L3 PR stacked on #156 (own ADR-097 section after D3). Orders: #157->#155->XL-03; #157->#156->XL-07. Relayed to L3.
18:20Z #157 MERGED 18:14:11Z (483e8e7; main facade make-v2; ci.yml SHA-pinned by faf13b1). p-ci branch deleted. GATE UPDATE all L1 lanes: merge origin/main, no retarget. L2/L3 CTOs informed. P-PIN ASSIGNED (remaining workflows + Core refs ff4d6c9a #v2 + dependabot github-actions). L1 PRs x main: all merge-tree clean.
18:40Z XL-08/02/03/07 cleared. New PRs: #164 fix/phase6-resolve-cached-paths (tools/phase6/tests/test_hardening.py; no collision), #165 l1-repair/p-pin (dependabot.yml, codeql.yml, nightly-maintenance.yml, release-container.yml; no collision), #166 fix/lapsed-lease-clears-presence base l3/ses — Cursor agent (Co-authored-by Cursor) under operator identity, UNREGISTERED writer on L3 ADP files (active/{client,inmemory,ports,redis_adapters}.py, ADR-067, test_l3_adp_05.py), reverses part of ADP-05 -> OPERATOR.

## Check-in 6 (18:45Z)
L1 all on main 483e8e7, Analyze+validate SUCCESS, 0 unresolved threads: #148 d5231804, #150 78860f96, #149 2b673dea, #153 de79d990, #151 5c9adcab, #154 e1bd6c06.
Combined tree (main + all 6, merge order) builds conflict-free (integ e72dc38); bounded PR set running vs PG.
#165 P-PIN red: tests/deployment/carrier/test_release_workflow.py pins CORE_REVISION 89c9bc4e = deployment-request/v2 producer -> REMEDIATE: prove compat or keep 89c9bc4e for container-release.
18:55Z INTEGRATION (main 483e8e7 + #148,#150,#149,#153,#151,#154 = e72dc38): bounded PR set vs PG16: 2748 passed, 0 failed, 115 skipped (Redis/Neo4j/zep/constellation_node_sdk/semantic-authority only; zero PG skips), 1 deselected (test_phase6_operator hardening: fails identically on plain main in this /tmp env). L1 READY FOR OPERATOR MERGE in order SEC->P->ADM->CON->SVC->STO.

## 2026-11-23 19:15Z L1 MERGE TRAIN COMPLETE (operator-instructed; merge-authority enforcement disabled)
#148 squash 24c0f43 | #150 squash 7f588a5 | #149 squash 4dd5abe | #153 squash 7bf1a75 | #151 squash 8e5b48f | #154 merge 31be0d9 (child XL-02 #170 auto-retargeted to main).
FINAL VERIFICATION on main 31be0d9 (repros, PG16): L1-001/002/003/004/005, L1-03, A2-L1-05, F03, F04, F06, F12 (bounded 10/50), F01 (hit kept on all 3 stores), CTO-A3-01 (0 candidates) FIXED. L1-07 via P's conninfo tests (URI DSN) 15 passed; L1-06 via STO regression 4 passed. F14: request grammar rejects glob metachars; team-* still covers team-a/secret by design (documented, not changed).
Follow-ons ASSIGNED: SVC-2 (F13 callers in memory_service/retrieval/planner/curation/procedural/graph/service; F01 receipt wiring; F05 step-1 delegator) ; CON-2 (actor bounds receipts.py, contracts/maintenance.py). Queued: STO F05 step-2 after SVC-2; F13 graph/evidence.py after L2 #156; P-PIN #165 remediation. SEC/ADM idle.
19:50Z FLAKE: tests/regression/test_l1_sto_f04_postgres_connection_close.py L73-74/80-81 race on pg_stat_activity after close() (seen on L3 #160 validate 19:37Z). Classified test-defect/race. ASSIGNED STO-F04 (branch l1-repair/sto-f04; bounded poll, strict assert, 50x local run). F05 step2 still after SVC-2.

## 2026-11-24 OPERATOR: CTO owns the merge train for ALL 3 layers ("proceed safely merging")
main fa3fa22 (#173 Sonar fix merged outside train).
Train plan (all green, 0 threads): #174 STO-F04 flake fix -> #165 P-PIN (container-release tree b80cf42a identical at 89c9bc4e and ff4d6c9a, verified) -> #171 CON-2 -> #152 L2-M -> #155 L2-X -> #168 XL-03 -> #156 L2-R -> #169 XL-07 -> #170 XL-02 -> #167 XL-08 -> #158 L3-gate -> #159 L3-mcp -> #160 -> #161 -> #162 -> #163 (L3 ADP/SES stack).
EXCLUDED: #166 (Cursor PR, operator decision pending), #172 SVC-2 (red), #164 (red, operator's phase6).
Combined tree 5743a0c: all 16 merge conflict-free; full test run vs PG in progress.
2026-11-24 TRAIN: combined tree (16 PRs) 3062 passed / 0 failed / 0 PG skips. MERGED: #174 a5cf163, #165 8035a50, #171 ba4555d, #152 fe8f6c8, #155 ce2aee4 (merge; child kept), #156 96693f6 (merge), #170 95865b2, #167 75c7b79, #158 4f2dd46, #159 6f68e8e, #160 addeb23 (merge).
Retargeted to main: #168, #161, #162, #163 (#169 auto). Need fresh push (merge main) to get required Analyze -> asked L3. Then merge #168, #169, #161, #162, #163.
Dependabot PRs #175-#179 appeared (from #165 dependabot.yml) — not in train yet.
01:2xZ train watcher running (scratchpad/train.sh): #168 -> #169 -> #161 -> #162 -> #163; merge only when Analyze+validate green, 0 threads, new commits ⊆ main ∪ {4815f5b (L3 test-only gitleaks fix in test_l3_adp_16.py, accepted)}.
Dependabot #175-#179: all MAJOR bumps (upload-artifact 4->7, codeql 3->4 init+analyze split across #176/#177, setup-uv 9->10, setup-node 4->7) touching publish/release/nightly paths not exercised by PR CI -> HELD, not auto-merged; codeql #176/#177 must land together (#177 Analyze red).
01:20Z watcher merged #168 39b0959, #169 9bdc3be; waiting #161. SVC-2 #172 was blocked since 19:32Z on 3 unanswered Qs -> answered: keep AuthorizationError on wrong-tenant get/delete (existing contract), allow hook move in test_l1_pg_write_proofs.py, F04 fixed by #174 -> merge main.
01:25Z INCIDENT: watcher squash-merged #161 (036db26) because CTO retarget of #162 to main hid the stack child -> #162/#163 dirty (6 files). Watcher killed. Plan: ADP merges main into adp-3 (resolve to adp-3 side); SES merges; CTO retargets #163 base->l3/adp-3 so stack_safe_merge uses --merge for #162; then #163 -> main. .gitleaksignore cleared for L3 (2 exact fingerprints of 4153e73 dummy fixtures, in #162). LESSON: never retarget a stacked child to main before its parent merges; let GitHub retarget.
02:37Z L3 chose option (b): republish #162/#163 trees as single commits on l3/adp-3b and l3/ses-b (stacked), no 4153e73, no .gitleaksignore; #162/#163 to be closed superseded. CTO will verify identical trees (45739ec, c545f5e) + gitleaks/Analyze/validate green, merge adp-3b (merge commit) then ses-b. Do NOT retarget ses-b.
02:58Z CTO allowed PR_OVERLAP=ignore for l3/adp-3b + l3/ses-b ONLY for #166 (frozen pending operator), after #162/#163 closed and gate re-run names only #166. #166 will go conflicting after adp-3b merges.
03:22Z verified #180 tree fe634bb == 45739ec, ses-b tree 3952ef4 == c545f5e, both clean of 4153e73; #180 gitleaks/Analyze/validate green. HOLD #180 until ses-b PR (base l3/adp-3b) exists.
03:39Z #180 merged with merge commit 3ddb951 (REST merge_method=merge, sha 891bc49 pinned; enforcement disabled). ses-b to publish vs main; then merge.
03:57Z #181 merged squash e66e301. L3 train COMPLETE. Open: #172 SVC-2, #164, #166 (operator), Dependabot #175-#179 (held). Final full test pass on main e66e301 running.
04:01Z FINAL main e66e301: 3062 passed, 0 failed, 155 skipped (0 PG), 1 deselected (phase6 env-only). Matches pre-merge combined run exactly.

## 2026-11-24 ~15:5xZ OPERATOR: campaign not closeable while any PR red/open
#172 SVC-2 MERGED e84e825 (main+#172 PG: 3110 passed, 0 failed).
ASSIGNED: P-164 (fix #164 manifest digest mismatch tools/phase6, on its branch); ADM-DEP (#175/#178/#179 changelog review; one combined codeql init+analyze v4 PR + dependabot groups; close #176/#177); STO-F05 step2 (l1-repair/sto-f05); SVC-3 F13 graph/evidence.py (l1-repair/svc-3); L3 CTO: decide #166 on evidence (adopt as new PR from main or close) + delete old l3 branches; L2 CTO: lane P unblocks after STO-F05; confirm no other L2 work.
Paths disjoint: P-164 tools/phase6/**; ADM .github/**; STO ports/adapters/outbox_worker/scanner/ADR-036; SVC graph/evidence.py; L3 active/** (if adopted).
20:38Z L2: no open PRs; branches gone. R-04 (retrieval/planner.py only) CLEARED -> L2 lane R PR incoming. L2 lane P waits on STO-F05.
20:39Z L3 #166 verdict: defect real (presence outlives lease when presence_ttl > lease ttl), #166 remedy rejected (reopens A-10). Fix: cap presence TTL at lease expiry in register/renew, both adapters. Cleared files: active/redis_adapters.py, active/inmemory.py, ADR-067 amendment, tests/conformance/active/test_l3_adp_27.py. Close #166 first, then publish; delete old l3 branches.
21:02Z CTO closed #166 (operator directive; superseded by L3 ADP-27 l3/adp-27 3874efa) with evidence comment. ADP-27 to publish without overlap override.
21:10Z ready: #164 (phase6 digest fixed), #175/#178/#179 (ADM compat reviews posted: compatible), #182 (combined codeql v4), #183 (L2 R-04 planner.py). Combined tree 5ef02d2 merges clean; full PG test (phase6 NOT deselected) running. Pending: #184 ADP-27 checks; SVC-3, STO-F05 unpublished; L2 lane P after F05. #176/#177 to close as superseded by #182.
21:25Z MERGED #164 43bd4f9, #175 516e4c3, #178 d308211, #179 8c929cb, #182 2af335f, #183 40e0c60 (combined tree 3117 passed; sole failure phase6 test = /tmp-checkout env artifact, passes from /root checkout). Closed #176/#177 superseded by #182. Only open PR: #184 ADP-27 (testing). Pending unpublished: SVC-3, STO-F05, then L2 lane P. Temp clone /root/cto-integ-phase6 left (guardrail blocks rm of git repo).
21:3xZ #184 ADP-27 MERGED 8687248 (Redis: 6 red on main -> 8 green). L3 work fully merged.
21:40Z STO-F05 blocker answered: approve memory_service.py:1691 capability pass in complete_verified_deletion + route tests/integration/test_projection_targets.py:545 via service. SVC-3 answered: keep exclusion in graph/evidence.py (existing contract, 2 tests pin it); approve BrokenStore stub fix. New Dependabot #185 (sonarqube-scan 8.5.0), #186 (checkout 7.0.1) -> ADM DEP-2.
21:55Z open: #187 STO-F05 green, #185/#186 green w/ ADM compat reviews, #188 SVC-3 red (test_slow_canonical_evidence_rehydration_is_bounded; stub fixture, REMEDIATE sent). Combined main+#187+#185+#186 testing vs PG+Redis.
21:57Z L2 lane P hunks CLEARED (outbox_worker run_once branches+settlement; claim_outbox in 3 stores; graphiti_projection remove path; test_l2_p_*; ADR-074/084 amendments). Told: no stacking, branch from main after #187 merges.
22:05Z combined main+#187+#185+#186: 3202 passed, 0 failed, 0 PG skips (Redis legs run). MERGED #187 21c8ce1, #185 03f0a8c, #186 12effc6. L2 lane P unblocked (branch from main). Remaining: #188 SVC-3 (remediating), L2 lane P.

- 2026-11-30: #188 SVC-3 merged (squash 67a2ca6) after main+#188 integ 3208 passed, 0 PG skips. Archived L1 children SEC/SVC/ADM/CON/STO/P and L3 children XL/MCP/GATE/SES/ADP. L2: Lane P unpublished (L2-x resuming 5ecc897); L2-r/L2-m awaiting operator confirm via L2 CTO.
- 2026-11-30 20:1xZ: #193 L2 lane P merged (squash 1c18d4f) after main+#193@3170b1e integ 3246 passed, 0 PG skips. All three campaigns' briefs + receipts on Cursor-Governance#1191 (green). L2-m drop pending operator.
- 2026-11-30 23:14Z: Cursor-Governance#1191 MERGED (all three memory campaigns' briefs + receipts). Open: L2-m b885546 drop, phase-6 test, l3 branch deletion (operator).
