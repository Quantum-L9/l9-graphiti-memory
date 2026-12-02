# MEM-STATE-01: 3.3.0 deferred (handoff)

Campaign `memory-last-mile-v1` / MEM-STATE-01, repository `Quantum-L9/l9-graphiti-memory`. Written 2026-12-02 by lane HANDOFF-33 (D52). The live PR state below was read through the GitHub REST API on 2026-12-02 (UTC); re-read it before resuming.

## 1. Decision

Operator decision **DEFER33**, 2026-12-02, verbatim:

> Halt work on 3.3. Defer. Add to handoff in GitHub with campaign records

Every lane planned for 3.3.0 or 3.4.0 in [EXECUTABLE_SPEC.md](EXECUTABLE_SPEC.md) (section 3, release table) is halted. 3.2.0 ships without them.

## 2. Deferred lanes

Head SHAs and CI were read live. "CI" lists only checks that were not success or skipped at the time of reading. A check still `in_progress` had not finished then.

| Lane | PR | Branch → base | Head (40) | State when read | CI when read | Audit / open items |
|---|---|---|---|---|---|---|
| L7 M-G (hydrate sections, deadline, per-record attribution) | #219 | `agent/lm-1/l7-mg` → `main` | 34c19bc1f46a1de67222271e25cb01f5c495489c | open, ready for review, mergeable_state `blocked` | validate (3.12) failure; semgrep in_progress | Pure merges audited. F2 open: V-011 pin. #231 stacks on it. |
| L9 M-C2 `memory.list` | #230 | `feat/mc2-list` → `main` | afb420483eaa56528d661e0679e36223604bb68c | open, ready for review, mergeable_state `dirty` (conflicts with main) | SonarCloud cancelled; semgrep in_progress | Audit F1/F2 pin findings at `2ebf3b0`, plus a conformance-skip NIT. |
| L8 M-E corrections | #231 | `lane/l8-me-correction` → `agent/lm-1/l7-mg` | 9e869326d244e62948c20491635af8bbdcac4c21 | open, draft, mergeable_state `unstable` | validate (3.12) in_progress | Audit PASS at `4db0e65`, with a NIT: the capability must advertise V3. |
| SECRET-PII (D44, D49) | #232 | `agent/lm-10/secret-pii` → `main` | f2871e02242f18c196f06161d838755845e0f242 | open, ready for review, mergeable_state `unstable` | SonarCloud cancelled | Audit FINDINGS at `552ccc7`: D49 digest over redacted content; F1 last-`@` userinfo; NIT 2; NIT 1 ADR-080. |
| SONAR-CI (D50, `sonar.qualitygate.wait=true`) | #234 | `lane/sonar-ci` → `main` | cec133e6fe88a7ef949af485f9283aecec8007ba | open, **draft** (parked under DEFER33, comment posted) | CodeQL, Analyze (central Core), validate (3.12) in_progress | Not started beyond the one workflow change: the diagnostic run has not been read. |
| GRAPH-ON (c) (projection on by default) | — | — (design only) | — | not started | — | `Dockerfile:100-107` startup guard is protected (rule 93). The (b) model-default options are undecided. |

V-011 suite-count pins stack: L7 moves 150→151 (with `deadline.py`), L9 list +1, and L8 moves 151→152 when the stacks meet. Whichever lands second re-pins.

## 3. Release plan and fixed compatibility rules

Per EXECUTABLE_SPEC section 3, these lanes were 3.3.0 (M-C2 `list`, M-G, M-E, M-H1, M-H2) and 3.4.0 (M-F export, M-H3). The following rules are already decided and bind the resumed work:

- **D27**: the canonicalization is set by the request. A request with only 3.1.0-shaped selectors is identified and answered under v1. A request using `author`, `recorded_after` or `idempotency_key` uses v2.
- **D41**: v3 is for `as_of`, with no response field.
- **D31**: every consumer pins `>=3.1.0` before the C1 deploy. Pre-M-0 (3.0.x) clients are unsupported against `>=3.2.0`.
- #219's response fields (`dropped_record_ids`, `attributions`, `deadline_ms`) are safe only under D31.
- **D22**: no response field may be added before M-0.
- **D46**: the overlap waiver applies among campaign PRs.

**3.2.0 contains:** #211, #212, #204, #209, #213, #205, #214, #210, #221, #217, #191, #222, #225, #220, #228, #226, #227, #192, #215. #218 and #233 (REL-320-PREP) are pending.

## 4. Resume steps

1. Un-draft each parked PR: `gh api -X POST repos/Quantum-L9/l9-graphiti-memory/pulls/<n>/ccr/ready_for_review`.
2. Merge current `main` into each branch (merge, never rebase), and re-pin V-011 on whichever branch lands second.
3. Re-audit each head against the audit items in section 2.
4. Merge order: #219 first; then #231, moved onto `main` after #219 lands; #230 and #232 are independent of that chain. #234 (SONAR-CI) is independent: read its `validate` job log for the SonarCloud task result (D50).
5. Open a 3.3.0 release-prep PR.
6. Write the 3.3.0 release receipt.

## 5. Campaign decision log

Master decisions (named by the operator): **OPAPPROVE1** ("this is the ONLY approval i should ever be asked to make and you must run those release commands not me!"), **C1BATCH1** ("we push to C1 once all releases are finished in github to reduce work"), **F2-PREM0** (= D31), **VEL1**, **SCOPE2**, **DEFER33** (section 1).

VEL1 and SCOPE2 are not in the campaign records, and their wording was not available to this lane. Their text is UNKNOWN here; read it from the master CTO record.

The entries below are copied verbatim from the campaign records (`cto_claims.py records --campaign memory-last-mile-v1`), in record order.

- **D1** [2026-12-01T16:39:07Z] Release scope: does v3.1.0 wait for the other owner's #191 (src resources group_registry/repository_corpus) and #192 (stacked on #191; edits CHANGE_SUMMARY.md, the RELEASE-DOCS lane file)?
  - Answer: A — Release 3.1.0 without #191/#192; RELEASE-DOCS lists only what is on main; if #192 merges first, RELEASE-DOCS merges main into its branch
  - Note: master CTO answer, 2026-12-01
- **D2** [2026-12-01T16:55:33Z] IDENTITY-REV revision source
  - Answer: C — bump constant to d0d29272 for 3.1.0
  - Note: master CTO 2026-12-01; regression test pinned to canonical receipt projection.source_revision; A is a follow-on campaign
- **D3** [2026-12-01T16:55:41Z] HOOK-TOKEN fix
  - Answer: ii — no amendment; lazy token + per-session-close batching
  - Note: master CTO 2026-12-01; no disk cache; zero token requests on empty Stop; test counts token requests across multi-turn session; no read:logs/read:stats grant
- **D4C** [2026-12-01T16:55:50Z] codex/gemini agent_registry assigned_groups
  - Answer: A — codex -> cursor-governance,l9-graphiti-memory,l9-node-template; gemini unchanged
  - Note: master CTO 2026-12-01; local signed-agent door only; codex scope for DONE 4 = codex-cli only; codex-cloud recorded limitation
- **D5** [2026-12-01T16:55:58Z] claude.ai connector naming
  - Answer: A — operator names connector exactly L9-Memory; lm-5 derives CLI+web tool forms from docs; live names confirmed at proof
  - Note: master CTO 2026-12-01
- **D7** [2026-12-01T17:20:18Z] HOOK-TOKEN batching vs ADR-0055
  - Answer: 1 — bounded flush (close / 15 min / 20 records) + dated ADR-0055 amendment
  - Note: master CTO 2026-12-01; test token counts under three triggers + reclaimed-container case
- **D8** [2026-12-01T17:20:29Z] GitGuardian 42520881 on #201 (public cursor-native id)
  - Answer: A — operator dismisses false positive in dashboard; no repo change
  - Note: master CTO 2026-12-01; does not block #201
- **D6** [2026-12-01T17:35:19Z] Merge authority for campaign PRs
  - Answer: A — granted for PRs green on required checks and proven in the integration receipt, bottom-up via cto_train/stack_safe_merge --head-sha, never --admin/force
  - Note: operator via master CTO 2026-12-01; mem-c2 heads named; condition: 0 PG skips + cto_integrate check passes for exact heads; later PRs need CTO-STATUS ready-to-merge then named DIRECTIVE; never merge #1270/#1271
- **D4** [2026-12-01T17:35:28Z] Delete remote branches l3/adp-3, l3/ses, fix/lapsed-lease-clears-presence, docs/memory-layers-1-3-handoff; drop L2-m b885546
  - Answer: B — no deletions
  - Note: operator via master CTO 2026-12-01
- **D9** [2026-12-01T17:35:36Z] Production identity bundle
  - Answer: A — apply exact reported dry-run diff after #1281 merges (+G9 if missing, +G10 after 3.1.0 with --keep-extra); re-run dry-run before each apply; stop on diff change
  - Note: operator via master CTO 2026-12-01; no separate redeploy; C1 loads ACTORS_JSON with the v3.1.0 deploy
- **D10** [2026-12-01T17:35:45Z] Release hold and critical path
  - Answer: A — no tag/publish/release/deploy until RELEASE GO naming tag+commit; v3.1.0 set = mem-c2 batch + #201 + RELEASE-DOCS; G3/G4 move to 3.1.1; identity bundle applied before the production deploy
  - Note: operator via master CTO 2026-12-01 (release hold is operator's; critical path is master decision)
- **D11** [2026-12-01T17:46:26Z] RELEASE-DOCS overlap gate vs other-owner #192 on CHANGE_SUMMARY.md
  - Answer: A — waive overlap for lane RELEASE-DOCS against #192 only (PR_OVERLAP=ignore), per D1-A: the PRs land independently; whichever lands second merges main and resolves
  - Note: CTO decision under D1-A (master answer 2026-12-01); scoped to PR #192 and CHANGE_SUMMARY.md only
- **D12** [2026-12-01T17:48:18Z] Memory pin bump vs identity regeneration ordering
  - Answer: A — CG-PIN is one atomic PR after the 3.1.0 release: pin bump + #1270's two generated identity files (unchanged from 35f4bc38 or byte-identical regeneration at .github d0d29272); #1270 closed as superseded; CG-CURSOR stacks on CG-PIN
  - Note: master CTO directive 2026-12-01, agreed with session_013kCcgLQDJ5e32dDYgTPMLB; acceptance: Exact-head memory lifecycle proof green on CG-PIN head with the 3.1.0 release wheel
- **D13** [2026-12-01T18:09:12Z] Q1 Where M-0 ships
  - Answer: A — fold M-0 into 3.1.0 before the tag: S-size, one file plus a guard, saves a whole release-and-pin cycle
  - Note: operator 2026-12-01 via master CTO ("Yes to Q1-Q3 as recommended, GO"); L1 on the 3.1.0 critical path; L1 does not wait for #205 (hunks disjoint; #205 merges main after); 3.1.0 = merged batch + #201 + M-0 + RELEASE-DOCS (RELEASE-DOCS lists M-0)
- **D14** [2026-12-01T18:09:21Z] Q2 Trust semantics (pack M-A)
  - Answer: A — per-door cap, caller may lower but never raise: operator CLI and maintenance 1.0, signed agent 0.8, OAuth agent 0.8, hook 0.6 (ADR-044 amendment)
  - Note: operator 2026-12-01 via master CTO ("Yes to Q1-Q3 as recommended, GO"); lane L4 starts now (spec §4 M-D)
- **D15** [2026-12-01T18:09:30Z] Q3 D-MAINT owner and form
  - Answer: A — a maintenance job on C1 inside l9-runtime, owned by the l9-deploy owner, operator-approved
  - Note: operator 2026-12-01 via master CTO ("Yes to Q1-Q3 as recommended, GO"); l9-deploy attached push for this lane only after ownership/claims check (different owner = CTO-QUESTION); design + exact diff against l9-deploy contracts first; protected deploy files (rule 93): diff to master before any merge; rollout via l9-deploy governed path with operator environment approval; never ssh to C1, never run 10X_Deploy_Script.sh
- **D16** [2026-12-01T18:09:40Z] MEM-STATE-01 build GO
  - Answer: A — GO for the build per l9-graphiti-memory#206 EXECUTABLE_SPEC.md (head d1ab7a1); pool cap 9 coding agents + 1 read-only auditor; start L1, L3, L4, L5, L6, D-MAINT design; L2 after L1; L7-L9 after L2; spec §3 store rules binding (index-only DDL, no _SCHEMA_VERSION/MEMORY_SCHEMA_VERSION bump, never bump CONTROL_PLANE_CONTRACT_VERSION)
  - Note: operator 2026-12-01 via master CTO ("Yes to Q1-Q3 as recommended, GO"); RELEASE HOLD unchanged; merges via ready-to-merge to master; last-mile lanes keep priority on the 3.1.0 path
- **D17** [2026-12-01T18:27:31Z] L1-M0 #208: the unknown-argument guard refuses memory.get {namespace} at tests/unit/test_write_agent_mcp.py:131 (file in L4 paths)
  - Answer: A — delete the stray undeclared argument in that one call; assertions unchanged
  - Note: CTO decision under the master rule 'M-0 first in every lane-conflict decision'; one hunk only; L4 merges main after #208
- **D18** [2026-12-01T18:38:23Z] L1-M0 #208: V-001 refuses the undeclared removal of test_remote_client::test_a_server_outside_the_contract_is_refused[overrides4], inverted by M-0
  - Answer: A — add one declared-removal entry in tools/assurance/suite_declared_removals.json
  - Note: CTO decision under X1/D13; one entry only
- **D19** [2026-12-01T18:38:33Z] L6: stdio agent door tests fail without the pinned identity receipt env (14 tests in 3 files outside the lane)
  - Answer: A — one autouse fixture in tests/conftest.py; refusal tests still delete the env
  - Note: CTO decision; avoids test_write_agent_mcp.py, owned by L1/L4
- **D20** [2026-12-01T18:39:32Z] MH1-1: session_continuation in the manifest vs the cross-repo producer check
  - Answer: A — manifest declares other_producer_classes {session_continuation: cursor-governance/ops/memory/session_contracts.py}; verifier exempts exactly that set, fails closed otherwise
  - Note: master CTO 2026-12-01; tests both directions; interface-change NOTICE sent to sibling CTO
- **D21** [2026-12-01T18:48:17Z] MH1: hook envelope checks ingest_governed_candidate as fixed semantic; MH1 stores the mapped class (authorization widening)
  - Answer: A — hook_principal resolves the mapped class, checks the envelope against it, refuses unknown types; lane gains hook_principal.py + new test cases
  - Note: CTO decision: fail-closed narrowing required by MH1; test_hook_principal.py shared with L4 #210, MH1 merges after
- **D22** [2026-12-01T19:17:26Z] #208 adds search_selector_canonicalization to ControlPlaneCapabilities; pre-M-0 clients (CG pinned 3.0.1) reject it at connect() once 3.1.0 deploys
  - Answer: a — hold the capability field until 3.2.0 (after M-0 released)
  - Note: CTO decision determined by spec X1/section 3 (no response-model field before M-0 released); auditor lm-15 reproduced the connect() failure
- **D23** [2026-12-01T19:36:14Z] #210-F1: #210 refuses caller hook-surface: tags; pinned CG stamps them on the hosted carrier (hook principal) and the relay (OAuth agent)
  - Answer: BA — hook principal accepts only equal-to-envelope stamp; non-hook doors neutralise to relayed-hook-surface:<s> with warning; surface:/actor: refused; CG drops client stamp before CG-PIN 3.2.0
  - Note: master CTO 2026-12-01; tests per case; ADR-044 amendment; relay write_agent added to 3.2.0 caller matrix
- **D24** [2026-12-01T19:37:22Z] D23 revised: CG agent_write also sends caller surface: on every model write
  - Answer: A — reserved prefixes surface:/hook-surface:/actor: on all doors: equal-to-server-stamp deduplicated; any other value rewritten to declared-<prefix><value> with warning, never refused; refusal deferred until CG pins a release without them
  - Note: master CTO directive 2026-12-01; tests prefix x door x equal/different; ADR-044 amendment; agent_write payload with surface: in 3.2.0 matrix
  - Supersedes: D23
- **D25** [2026-12-01T19:37:57Z] Final 3.2.0 reserved-tag shape (#210)
  - Answer: A — surface:/hook-surface: equal to server stamp deduplicated; mismatch or no server value rewritten to claimed-<prefix><s> with warning; caller claimed-* refused; actor: refused; agent: accepted; refusal of caller surface:/hook-surface: in a later release
  - Note: master CTO authoritative directive 19:38Z 2026-12-01 (D23-SURFACE answer); tag-shape decisions to the sibling come from the master only
  - Supersedes: D24
- **D26** [2026-12-01T20:25:35Z] D-MAINT gate: may scheduled maintenance run with no approval per run; who opens the l9-deploy PR
  - Answer: A — release-sealed waiver bound to the running release plan digest, no-input workflow, first release dry-run, backup before first apply, 90-day artifacts; lm-2 opens l9-deploy PR (push attach, lane only) + memory PR; master merges
  - Note: operator 2026-12-01 via master; one-operator org, no two-review process; GitHub rule blocks reported verbatim, not designed around; ADR-0008 amendment in the l9-deploy PR
- **D27** [2026-12-01T20:40:47Z] #215-F1: v2 canonicalization bump vs 3.1.0 clients' equality check
  - Answer: C — server reports the canonicalization the request used (v1-only selectors -> v1 receipt/digest; author/recorded_after/idempotency_key -> v2); tests incl pinned e9ce2ef client
  - Note: master CTO 2026-12-01; no 3.1.1, no consumer-pin prerequisite
- **D28** [2026-12-01T20:40:58Z] Operator approval scope (OPAPPROVE1)
  - Answer: A — the only operator ask is a GitHub environment approval (release, production); every other question to the master CTO; Sonar diagnosis via Actions job logs; graph backends via deployment profile, no Dockerfile change
  - Note: operator verbatim via master: 'this is the ONLY approval i should ever be asked to make and you must run those release commands not me!'
- **D29** [2026-12-01T20:42:15Z] C1 deploy cadence (C1BATCH1)
  - Answer: A — releases 3.1.0..3.4.0 ship to GitHub+PyPI only; one C1 deploy of the final release after the last publish; C1 proof + /healthz after it; C1-facing lanes validated in CI and ride that deploy; no lane dispatches release-dispatch.yml
  - Note: operator verbatim via master: 'we push to C1 once all releases are finished in github to reduce work'
- **D30** [2026-12-01T20:58:26Z] Merge-cycle process (cycle-time cut)
  - Answer: A — required CI green on live head and 0 behind main is the proof (local integration only to diagnose red CI or prove a stack combination); auditor runs in parallel from PR open; pure merge-of-main heads need no re-audit; ready-to-merge sent immediately; agents get the auditor checklist up front; lane MQ-READY adds merge_group triggers (MERGE method), queue not enabled
  - Note: master CTO directive 2026-12-01 (median 72 min open-to-merge vs 10-14 min CI)
- **D31** [2026-12-01T21:01:46Z] F2-PREM0: capability field breaks pre-M-0 (3.0.x) clients at connect
  - Answer: A — ship in 3.2.0; precondition of the single C1 deploy = every Python consumer pins >=3.1.0 (CG-PIN at minimum), recorded in the 3.2.0 receipt and RUNBOOK; pre-M-0 guard test becomes 'unsupported against >=3.2.0' with declared removal
  - Note: master CTO 2026-12-01; master enforces CG-PIN>=3.1.0 as a hard pre-deploy check
- **D32** [2026-12-01T21:34:42Z] 3.2.0 membership
  - Answer: A — merged set + L2 #215 + D25-HOOK + CORPUS #220 + #192 + D-MAINT #218 (dry-run); GRAPH-ON (c) to 3.3.0 if not merged by then; SONAR-CI/DOC-2B non-gating; l9-deploy #95 must merge before the final C1 deploy, not gating the package
  - Note: master CTO 2026-12-01; receipt prepared when #215, D25-HOOK, #220, #192, #218 are merged
- **D33** [2026-12-01T22:01:09Z] l9-deploy#95 F3: gitleaks red because the history holds f9e0927 (fake DSN fixture). Replacement PR with clean history, or a recorded gitleaks exception?
  - Answer: A — replacement PR, clean history, no allowlist
  - Note: Campaign constraint forbids gitleaks allowlist changes; no force-push. actionlint.yaml is kept (runner labels).
- **D34** [2026-12-01T22:31:40Z] #215 publish blocked by overlap with its stacked child #219: extend PR_OVERLAP waiver to #219?
  - Answer: A — extend the waiver to #219 (stacked child; conflict by construction)
  - Note: Merge main 9c86242 first; waiver scoped to #219 only; lm-1 merges the parent after
- **D35** [2026-12-01T22:31:50Z] #219 V-011 pin 149->150: widen L7 to generate_validation_evidence.py, or fold deadline.py into budget.py? Compatibility floor 3.1.0 or 3.0.1?
  - Answer: A — widen and re-pin; floor 3.1.0
  - Note: Consistent with D31; no design distortion to satisfy a pin
- **D36** [2026-12-01T22:32:42Z] l9-deploy #96 overlap with dependabot #42
  - Answer: A — scoped PR_OVERLAP waiver for #42
  - Note: independent version pin; do not close the owner's dependabot PR
- **D37** [2026-12-01T22:32:52Z] L9 list stacking authorization
  - Answer: A — stack on #215; sibling-overlap waiver scoped to #219
  - Note: no wait-for-merge
- **D38** [2026-12-01T22:33:02Z] L8 routing vs #219 overlap
  - Answer: A — stack on #219 (linear chain #215->#219->L8)
  - Note: same hydrate surfaces; resolve once by the author
- **D39** [2026-12-01T22:43:34Z] #215 overlap with #227 on suite_declared_removals.json
  - Answer: A — waiver scoped to that file vs #227
  - Note: independent appended entries; union resolution verified; no wait
- **D40** [2026-12-01T22:54:05Z] #215 overlap with its own stacked children (keeps recurring)
  - Answer: A — standing waiver covering all descendants of #215
  - Note: children merge the parent after push; non-descendants still stop
- **D41** [2026-12-01T22:54:15Z] #231 F1 as-of selector missing
  - Answer: A — implement as_of, request-driven canonicalization v3
  - Note: spec 4 M-E X13; D27 model; no response field
- **D42** [2026-12-01T22:54:26Z] l9-deploy #97 AGENTS.md rewritten in place
  - Answer: A — restore lines, append dated supersession
  - Note: rule 00-global append-only; no invented marker
- **D43** [2026-12-01T22:54:38Z] l9-deploy #96 F1 enrolment fails open
  - Answer: A — page all runs; fail or report a dropped pair
  - Note: ADR: nobody has to switch it on; failure must not pass unseen
- **D44** [2026-12-01T22:54:49Z] add new credential types to review blocker_pii_types
  - Answer: A — yes, 3.3.0 lane SECRET-PII on lm-10
  - Note: hardening consistent with DOC-2B guard
- **D45** [2026-12-01T23:04:12Z] L8 edits L2's tests/unit/test_search_request_identity.py to extend the selector guard for as_of
  - Answer: A — approve on the L8 branch; extend only, keep v1/v2 assertions
  - Note: downstream extension; no weakening
- **D46** [2026-12-01T23:13:19Z] Overlap gate repeatedly blocks campaign lanes against each other (#219/#230/#231/#218/#232/#215)
  - Answer: A — campaign-wide waiver among open memory-last-mile-v1 PRs; later merger merges main and resolves
  - Note: supersedes per-pair D34/D37/D39/D40 scope; any PR outside the campaign still stops
- **D47** [2026-12-01T23:21:14Z] #232 CodeQL flags a test helper (keyed digest)
  - Answer: A — rewrite the helper; no dismissal
  - Note: never dismiss a security finding to get green; product-code hits escalate
- **D48** [2026-12-01T23:22:04Z] 3.2.0 version bump + change summary: who and when
  - Answer: A — REL-320-PREP lane on lm-12, merges last; its merge is the admitted source
  - Note: mirrors #206/#207 for 3.1.0; receipt names the prep merge commit
- **D49** [2026-12-01T23:30:46Z] #232 CodeQL py/weak-sensitive-data-hashing on original_digest over content with credentials
  - Answer: A — real: digest over redacted content; stop if a contract needs pre-redaction bytes
  - Note: revises D47; unsalted sha256 of password-bearing content is guessable offline
  - Supersedes: D47
- **D50** [2026-12-01T23:56:13Z] SONAR-CI: surface the SonarCloud failure cause
  - Answer: A — add sonar.qualitygate.wait to the scan step in a new small PR
  - Note: cause readable in the Actions log over REST; Sonar is not required
- **D51** [2026-12-01T23:57:46Z] D-MAINT namespace list needs a prod Infisical secret
  - Answer: A — design out: all-granted default, list as narrowing override, zero grants fails named
  - Note: master CTO-ANSWER; OPAPPROVE1 forbids operator ask
- **D52** [2026-12-01T23:59:13Z] DEFER33 handoff doc lane
  - Answer: A — lm-14 writes HANDOFF_3.3.0_DEFERRED.md; merges before #233
  - Note: master directive DEFER33
