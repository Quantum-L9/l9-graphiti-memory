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

This is the sub-CTO's log for campaign `memory-last-mile-v1` (CTO session `session_013kCcgPh7cvQUdENTkq6isd`, IDs D1–D52), verbatim from its `decisions.json`. Its IDs are **not** the master's: the master CTO's own ledger, with different D1–D6, is section 6.

Superseded entries are omitted: D23 and D24 are superseded by D25, and D47 by D49.

```text
D1 [2026-12-01T16:39:07Z] Release scope: does v3.1.0 wait for the other owner's #191 and #192? Answer: A — Release 3.1.0 without #191/#192; RELEASE-DOCS lists only what is on main; if #192 merges first, RELEASE-DOCS merges main into its branch. Note: master CTO answer, 2026-12-01
D2 [2026-12-01T16:55:33Z] IDENTITY-REV revision source. Answer: C — bump constant to d0d29272 for 3.1.0. Note: master CTO 2026-12-01; regression test pinned to canonical receipt projection.source_revision; A is a follow-on campaign
D3 [2026-12-01T16:55:41Z] HOOK-TOKEN fix. Answer: ii — no amendment; lazy token + per-session-close batching. Note: no disk cache; zero token requests on empty Stop; test counts token requests across multi-turn session; no read:logs/read:stats grant
D4C [2026-12-01T16:55:50Z] codex/gemini agent_registry assigned_groups. Answer: A — codex -> cursor-governance,l9-graphiti-memory,l9-node-template; gemini unchanged. Note: local signed-agent door only; codex scope for DONE 4 = codex-cli only; codex-cloud recorded limitation
D5 [2026-12-01T16:55:58Z] claude.ai connector naming. Answer: A — operator names connector exactly L9-Memory; CLI+web tool forms derived from docs; live names confirmed at proof
D7 [2026-12-01T17:20:18Z] HOOK-TOKEN batching vs ADR-0055. Answer: 1 — bounded flush (close / 15 min / 20 records) + dated ADR-0055 amendment
D8 [2026-12-01T17:20:29Z] GitGuardian 42520881 on #201 (public cursor-native id). Answer: A — operator dismisses false positive in dashboard; no repo change
D6 [2026-12-01T17:35:19Z] Merge authority for campaign PRs. Answer: A — granted for PRs green on required checks and proven, bottom-up via stack_safe_merge --head-sha, never --admin/force. Note: later PRs need CTO-STATUS ready-to-merge then a named DIRECTIVE
D4 [2026-12-01T17:35:28Z] Delete remote branches l3/adp-3, l3/ses, fix/lapsed-lease-clears-presence, docs/memory-layers-1-3-handoff; drop L2-m b885546. Answer: B — no deletions
D9 [2026-12-01T17:35:36Z] Production identity bundle. Answer: A — apply exact reported dry-run diff after #1281 merges (+G9 if missing, +G10 after 3.1.0 with --keep-extra); re-run dry-run before each apply; stop on diff change
D10 [2026-12-01T17:35:45Z] Release hold and critical path. Answer: A — no tag/publish/release/deploy until RELEASE GO naming tag+commit; v3.1.0 set = mem-c2 batch + #201 + RELEASE-DOCS; G3/G4 move to 3.1.1; identity bundle applied before the production deploy
D11 [2026-12-01T17:46:26Z] RELEASE-DOCS overlap vs #192 on CHANGE_SUMMARY.md. Answer: A — waive overlap for RELEASE-DOCS against #192 only
D12 [2026-12-01T17:48:18Z] Memory pin bump vs identity regeneration ordering. Answer: A — CG-PIN is one atomic PR after the 3.1.0 release: pin bump + #1270's two generated identity files; #1270 closed as superseded; CG-CURSOR stacks on CG-PIN
D13 [2026-12-01T18:09:12Z] Where M-0 ships. Answer: A — fold M-0 into 3.1.0 before the tag. Note: operator "Yes to Q1-Q3 as recommended, GO"
D14 [2026-12-01T18:09:21Z] Trust semantics (M-A). Answer: A — per-door cap, caller may lower never raise: operator CLI and maintenance 1.0, signed agent 0.8, OAuth agent 0.8, hook 0.6 (ADR-044 amendment)
D15 [2026-12-01T18:09:30Z] D-MAINT owner and form. Answer: A — a maintenance job on C1 inside l9-runtime, owned by the l9-deploy owner; protected deploy files (rule 93) diff to master before any merge; never ssh to C1, never run 10X_Deploy_Script.sh
D16 [2026-12-01T18:09:40Z] MEM-STATE-01 build GO. Answer: A — GO per l9-graphiti-memory#206 EXECUTABLE_SPEC.md (head d1ab7a1); 9 coding agents + 1 read-only auditor; spec §3 store rules binding (index-only DDL, no _SCHEMA_VERSION/MEMORY_SCHEMA_VERSION bump, never bump CONTROL_PLANE_CONTRACT_VERSION)
D17 [2026-12-01T18:27:31Z] #208 unknown-argument guard vs memory.get {namespace} in test_write_agent_mcp.py:131. Answer: A — delete the stray undeclared argument; assertions unchanged
D18 [2026-12-01T18:38:23Z] #208 V-001 undeclared removal of an M-0-inverted test. Answer: A — one declared-removal entry
D19 [2026-12-01T18:38:33Z] L6 stdio agent door tests need the pinned identity receipt env. Answer: A — one autouse fixture in tests/conftest.py; refusal tests still delete the env
D20 [2026-12-01T18:39:32Z] MH1-1 session_continuation vs cross-repo producer check. Answer: A — manifest declares other_producer_classes {session_continuation: cursor-governance/ops/memory/session_contracts.py}; verifier fails closed otherwise
D21 [2026-12-01T18:48:17Z] MH1 hook envelope vs mapped class. Answer: A — hook_principal resolves the mapped class, checks the envelope against it, refuses unknown types
D22 [2026-12-01T19:17:26Z] #208 capability field breaks pre-M-0 clients at connect(). Answer: a — hold the capability field until 3.2.0 (no response-model field before M-0 is released)
D25 [2026-12-01T19:37:57Z] Final 3.2.0 reserved-tag shape (#210). Answer: A — surface:/hook-surface: equal to server stamp deduplicated; mismatch or no server value rewritten to claimed-<prefix><s> with warning; caller claimed-* refused; actor: refused; agent: accepted. Supersedes D24 (and D23)
D26 [2026-12-01T20:25:35Z] D-MAINT gate. Answer: A — release-sealed waiver bound to the running release plan digest, no-input workflow, first release dry-run, backup before first apply, 90-day artifacts; lm-2 opens l9-deploy PR + memory PR; master merges
D27 [2026-12-01T20:40:47Z] #215-F1 v2 canonicalization vs 3.1.0 clients. Answer: C — server reports the canonicalization the request used (v1-only selectors -> v1 receipt/digest; author/recorded_after/idempotency_key -> v2); tests incl pinned e9ce2ef client; no 3.1.1
D28 [2026-12-01T20:40:58Z] Operator approval scope (OPAPPROVE1). Answer: A — the only operator ask is a GitHub environment approval (release, production); every other question to the master CTO; Sonar diagnosis via Actions job logs; graph backends via deployment profile, no Dockerfile change. Operator verbatim: "this is the ONLY approval i should ever be asked to make and you must run those release commands not me!"
D29 [2026-12-01T20:42:15Z] C1 deploy cadence (C1BATCH1). Answer: A — releases ship to GitHub+PyPI only; one C1 deploy of the final release after the last publish; C1 proof + /healthz after it; no lane dispatches release-dispatch.yml. Operator verbatim: "we push to C1 once all releases are finished in github to reduce work"
D30 [2026-12-01T20:58:26Z] Merge-cycle process. Answer: A — required CI green on live head is the proof; auditor in parallel from PR open; pure merge-of-main heads need no re-audit; ready-to-merge sent immediately; MQ-READY adds merge_group triggers, queue not enabled
D31 [2026-12-01T21:01:46Z] F2-PREM0. Answer: A — ship the capability field in 3.2.0; precondition of the single C1 deploy = every Python consumer pins >=3.1.0 (CG-PIN at minimum), recorded in the 3.2.0 receipt and RUNBOOK; pre-M-0 guard becomes "unsupported against >=3.2.0" with declared removal
D32 [2026-12-01T21:34:42Z] 3.2.0 membership. Answer: A — merged set + #215 + D25-HOOK + #220 + #192 + D-MAINT #218 (dry-run); GRAPH-ON (c) to 3.3.0; SONAR-CI/DOC-2B non-gating
D33 [2026-12-01T22:01:09Z] l9-deploy#95 gitleaks on f9e0927 history. Answer: A — replacement PR (#96), clean history, no allowlist
D34 [2026-12-01T22:31:40Z] #215 overlap with stacked child #219. Answer: A — waiver extended to #219
D35 [2026-12-01T22:31:50Z] #219 V-011 pin. Answer: A — widen L7 to generate_validation_evidence.py and re-pin; compatibility floor 3.1.0
D36 [2026-12-01T22:32:42Z] l9-deploy #96 overlap with dependabot #42. Answer: A — scoped waiver; do not close #42
D37 [2026-12-01T22:32:52Z] L9 list stacking. Answer: A — stack on #215
D38 [2026-12-01T22:33:02Z] L8 routing. Answer: A — stack on #219 (linear chain #215 -> #219 -> L8)
D39 [2026-12-01T22:43:34Z] #215 overlap with #227. Answer: A — waiver scoped to suite_declared_removals.json
D40 [2026-12-01T22:54:05Z] #215 overlap with its stacked children. Answer: A — standing waiver covering descendants of #215
D41 [2026-12-01T22:54:15Z] #231 F1 as-of selector missing. Answer: A — implement as_of, request-driven canonicalization v3, no response field
D42 [2026-12-01T22:54:26Z] l9-deploy #97 AGENTS.md rewritten in place. Answer: A — restore lines, append dated supersession
D43 [2026-12-01T22:54:38Z] l9-deploy #96 enrolment fails open. Answer: A — page all runs; fail or report a dropped pair
D44 [2026-12-01T22:54:49Z] New credential types into review blocker_pii_types. Answer: A — 3.3.0 lane SECRET-PII (#232)
D45 [2026-12-01T23:04:12Z] L8 extends L2's selector guard test for as_of. Answer: A — on the L8 branch; extend only, keep v1/v2 assertions
D46 [2026-12-01T23:13:19Z] Recurring overlap gate between campaign lanes. Answer: A — campaign-wide waiver among open memory-last-mile-v1 PRs; later merger merges main and resolves; supersedes per-pair D34/D37/D39/D40 scope
D48 [2026-12-01T23:22:04Z] 3.2.0 version bump + change summary. Answer: A — REL-320-PREP (#233) merges last; its merge is the admitted source
D49 [2026-12-01T23:30:46Z] #232 CodeQL weak-sensitive-data-hashing on original_digest. Answer: A — real: digest over redacted content; stop if a contract needs pre-redaction bytes. Supersedes D47 (rename/dismiss)
D50 [2026-12-01T23:56:13Z] SONAR-CI. Answer: A — add sonar.qualitygate.wait in a small PR (now deferred by DEFER33)
D51 [2026-12-01T23:57:46Z] D-MAINT namespace list secret. Answer: A — designed out: all-granted default, list as narrowing override, zero grants fails named (master CTO-ANSWER; OPAPPROVE1)
D52 [2026-12-01T23:59:13Z] DEFER33 handoff doc lane. Answer: A — lm-14 writes HANDOFF_3.3.0_DEFERRED.md; merges before #233
MAINT-SCHED1 [2026-12-02] Maintenance schedule. Answer: the only schedule is `.github/workflows/nightly-maintenance.yml`; grants are `L9_MEMORY_MAINTENANCE_GRANTS`; `L9_MEMORY_MAINTENANCE_NAMESPACES` is a narrowing override; an unattended run is a dry run and apply names a verified backup id; this repository does not SSH to C1. Supersedes the sealed l9-deploy maintenance profile as a 3.2.0 prerequisite. D15 and D26 above stay as history.
Master decisions also in force: VEL1 (operator: "seems like there's still wasted duplication and inefficient linear workflows when concurrency can be implemented"), SCOPE2 (ask the master for its text if you need it verbatim; do not invent it), DEFER33 (2026-12-02, verbatim: "Halt work on 3.3. Defer. Add to handoff in GitHub with campaign records").
```

## 6. Master CTO decision ledger (memory-last-mile-v1, session_013kCcgPfPw3xp9K6NJXpS62)

These IDs (D1–D6, Q1–Q3, GO1 and the rest) belong to the master CTO and differ from the campaign log in section 5. The master rulings already in the campaign log are cited there rather than repeated here: D27 (#215-F1 (c)), D31 (F2-PREM0 A), #220 ((b) GH_TOKEN), D32 (3.2.0 membership), and D51 (the all-granted maintenance default).

- D1 [2026-12-01T16:13:02Z] Model for the l9-graphiti-memory sub-CTO and its coding-agent pool -> (not operator-answered; CTO choice, recommended option: claude-opus-5-5)
- D2 [2026-12-01T16:13:03Z] Release identity: 3.1.0 was bumped in #145 but never tagged; every L1-3 fix (#148-#193) landed after it -> (not operator-answered; CTO choice: tag v3.1.0 at the final campaign head on main)
- D3 [2026-12-01T16:13:04Z] redis-py 5.x reconnect under the Lua CAS lease path is untested -> (not operator-answered; CTO choice: raise the floor to redis>=6,<7 and record it in CHANGE_SUMMARY)
- D4 [2026-12-01T17:32:35Z] Housekeeping in this campaign -> Same, but keep all remote branches
- D5 [2026-12-01T16:13:05Z] Scope of the deferred follow-ons -> (not operator-answered; CTO choice: XL-06 per-group Redis ACLs and the Layer 2 follow-up audit stay out; each becomes its own later campaign)
- D6 [2026-12-01T17:32:34Z] Merge authority -> Master CTO may direct merges of campaign PRs that are green and proven, bottom-up via stack_safe_merge
- Q1 [2026-12-01T18:08:28Z] Where M-0 ships -> Fold M-0 into 3.1.0 before the tag
- Q2 [2026-12-01T18:08:30Z] Trust semantics (M-A) -> Per-door cap; caller may lower, never raise: operator CLI and maintenance 1.0, signed agent 0.8, OAuth agent 0.8, hook 0.6 (ADR-044 amendment)
- Q3 [2026-12-01T18:08:31Z] D-MAINT: nightly maintenance reaching the hosted store -> Maintenance job on C1 inside l9-runtime via l9-deploy, operator-approved
- GO1 [2026-12-01T18:08:32Z] GO for the MEM-STATE-01 memory build (9 coding agents + 1 auditor) -> GO
- POOL1 [2026-12-01T18:15:37Z] Pool and CTO structure -> Two CTOs under the master, each with 10 concurrent agents (9 coding + 1 auditor); idle agents reassigned or archived and replaced
- MQ1 [2026-12-01T18:31:58Z] Cursor-Governance merge queue merge method -> MERGE (merge commits)
- MQ2 [2026-12-01T18:32:00Z] Delete the orphan queue ref gh-readonly-queue/main/pr-1140-6106fece… -> Delete
- MQ3 [2026-12-01T18:32:02Z] Law carve-out: stack_safe_merge --queue/--run is the sole sanctioned enqueue -> Approve
- LAW1 [2026-12-01T19:42:35Z] Approve CANONICAL_LAW §8.15 Bounded hook-token issuance (#1287), with item 5's conditional loss bound -> Approve
- REL1 [2026-12-01T20:14:02Z] RELEASE GO for 3.1.0 at e9ce2ef4d278d90f2693b43e02a0cc929d24c510; master merges the admission receipt -> Yes
- G191 [2026-12-01T20:14:04Z] Adopt #191/#192 into the campaign -> Yes
- PROJ1 [2026-12-01T20:14:06Z] Fix graph projection and enable it by default on the hosted service -> Yes (deferred to 3.3.0, then halted by DEFER33)
- QUALM [2026-12-01T20:14:09Z] Graph qualification uses DeepSeek via the org Actions secret -> Yes
- DMAINT1 [2026-12-01T20:24:30Z] D-MAINT approvals and review path -> No per-run approval (release-sealed waiver, first release dry); no two-review process; master merges; 90-day artifact retention
- OPAPPROVE1 [2026-12-01 ~20:38Z] Which release steps may the master CTO run without the operator? -> "this is the ONLY approval i should ever be asked to make and you must run those release commands not me!"
- C1BATCH1 [2026-12-01T20:41:49Z] When is C1 upgraded? -> "release approved — we push to C1 once all releases are finished in github to reduce work"
- LOCKFILE1 [2026-12-01T20:44:58Z] GitHub Actions workflow lockfiles -> "queue it as a lane in l9-ci-core / i won't turn on "Require lockfile" was just curious - it stays off"
- LOCKFILE2 [2026-12-01T20:54:09Z] Is CI-LOCKFILE active campaign work? -> "i said LOCKFILE stays out of scope"
- VEL1 [2026-12-01T21:05:28Z] Velocity changes -> "let your cto do the fixes for 1-2 / send 3 to the other master cto ..." (1–2 landed as Cursor-Governance #1315; 3 = the other master's S12-LAW lane)
- SCOPE2 [2026-12-01T23:29:31Z] Master CTO scope -> "Archive all idle https://github.com/Quantum-L9/Cursor-Governance agents and wind down the active ones. Let other master cto pick up where the work leaves the campaign off I want you only on the memory lane" (handed to session_013kCcgMLqRNCpcxNhu45DGi)
- DEFER33 [2026-12-01T23:57:48Z] 3.3.0 work? -> "Halt work on 3.3. Defer. Add to handoff in GitHub with campaign records"

Note on C1BATCH1 + DEFER33: with 3.3.0 deferred, 3.2.0 is the final release of this campaign. The single C1 deploy is 3.2.0, after CG-PIN #1331 merges.

## 7. D-MAINT execution status (2026-12-02, after 3.3.0)

Operator direction on 2026-12-02 superseded the earlier cross-repository dispatch design: the nightly job runs directly on a runner on C1 (`use a runner on C1 instead of github runner`). The operator also directed: do not run the nightly workflow manually, and leave Quantum-L9/Cursor-Governance alone (`l9-graphiti-memory only`).

Delivered:
- l9-deploy #98 (merged 2026-12-02T17:47:50Z): generic `.github/workflows/secondary-runner.yml` that installs and registers a C1 self-hosted runner for a named repository, at `/opt/actions-runner-<name>`, runner 2.338.2, with caller-supplied labels.
- memory #244 (merged 2026-12-02T17:51:00Z): `nightly-maintenance.yml` v2.4.0 runs on `[self-hosted, l9-memory]` and executes `l9-memory maintain --all-granted` inside `l9-graphiti-memory-app-1` (no host DSN; the container carries it).
- Runner `c1` is online on this repository with label `l9-memory` (`/opt/actions-runner-l9-memory`); it is repository-scoped, so it serves no other repository.
- memory #245 (merged 2026-12-02T18:03:09Z): the gate step calls `python3`; C1 has no `python` on PATH.
- l9-deploy #99 (merged 2026-12-02T18:03:04Z): `secondary-runner.yml` accepts uppercase repository names.
- memory #236 (merged 2026-12-02T18:06:10Z): the 3.2.0 live proof kit, now on main ahead of the C1 deploy.

Dry-run evidence:
- Run 46934832395 (17:51Z): failed at the gate, exit 127, `python: command not found`.
- Run 46935490418 (18:03Z): the gate passed and the job reached the release container, then failed with `l9-memory: error: unrecognized arguments: --all-granted`. `--all-granted` exists in v3.2.0 and v3.3.0; the container on C1 still runs an image older than v3.2.0. Full D-MAINT verification therefore requires the C1 deploy of 3.3.0, which the campaign gates on CG-PIN #1331 — outside this repository and left untouched per operator instruction.

Both admin merges (#245, #99) were made during the GitHub Actions major outage of 2026-12-02T~17:52Z, after local verification: 20 gate tests passed; l9-deploy workflow tests 44 passed, actionlint clean, workflow policy validation passed.

Next after the C1 deploy: run the nightly dry run once against the 3.3.0 container (operator instruction permitting), confirm the `maintenance-receipt` artifact and 90-day retention, then run the proof kit and close the campaign.

## 8. v3.4.0 scope amendment (2026-12-02)

The operator supplied `Memory_v3.4.0_Release_Spec_Manus_Rev2` and directed that it be read and incorporated. It amends MEM-STATE-01: the next release, v3.4.0, enables Graphiti projection and Neo4j graph intelligence in the production configuration by default — a release obligation, not optional support, a documentation-only change or future work.

Membership: GRAPH-ON (carrier, single production projection, Neo4j reader, continuously supervised worker) and native graph capability utilization are mandatory gates; M-F governed export is retained in parallel; D-MAINT is retained as the operational dependency for deterministic retirement and M-H3; M-H3 is revised to a native-first residual (implement only demonstrable missing governed functionality, or close with evidence); the legacy graph data project is excluded (fresh database, no migration/restore/import/re-embedding); SonarCloud and other deferred items are unchanged.

Ownership: Manus owns the full Memory release, Graphiti installation/configuration, provider bindings, projection worker, integration, production deployment and hosted acceptance. Cursor owns only the fresh Neo4j/GDS substrate and its handoff; Manus must not provision a competing Neo4j instance or edit Cursor-owned database configuration, and Cursor does not configure Graphiti, Memory, its worker, ingress or deployment. All handoffs pass through the CTO; no agent-to-agent channel. Repository access for this lane: writable `l9-graphiti-memory` only; `Cursor-Governance`, `.github`, `l9-deploy` and `getzep/graphiti` are read-only; unlisted repositories have no access. The operator also directed this session to leave Cursor-Governance alone.

Substrate contract: existing Memory host C1, fresh self-hosted Neo4j Community + GDS, no paid Aura or Zep by default; qualified baseline Neo4j 5.26.31 + GDS 2.13.13 + Graphiti core 0.30.2, immutable image/plugin identities, compatible successors only by CTO decision; new empty database/volume; private writer and bounded reader on the same database, no public port; DeepSeek deep/small roles (defaults `deepseek-v4-pro`/`deepseek-flash`), OpenAI `text-embedding-3-large` at 3072 dimensions/cosine, qualified OpenAI reranker; existing GraphScopeKey v1 tenant+namespace isolation; Infisical references only; exactly one active Graphiti projection and a continuously supervised outbox worker; Zep disabled.

The amendment is incorporated in `EXECUTABLE_SPEC.md`: the v3.4.0 row in section 3, the GRAPH-ON slice in section 4, lanes L10–L15 in section 5, the reconciled D-MAINT section 6, exit criteria G34-01..G34-10 in section 8, and the superseded deferred-work wording in section 10. No 3.1–3.3 history is rewritten.

## 9. v3.4.0 build progress (2026-12-02, evening)

Merged on `main`: #247 (spec amendment), #248 (GRAPH-ON carrier: graph-intelligence extra, facts-v9 baked at `/etc/l9-memory/projections/`, guard admitting exactly legacy-graph-off or manifest+Neo4j+`GRAPHITI_MCP_URL`, `.dockerignore` allow-list), 5d3208e (G34-B worker supervision in the carrier; `/readyz` publishes `projection_runtime`), #249 (carrier guard requires the MCP URL in manifest mode), #250 (G34-E M-F governed export and G34-C native census and M-H3 assessment). Main is 4337ae8.

M-F export (lane L14) is implemented and tested: `ExportBundle` selection over all states with as-of semantics, deletion winning over as-of, consent-bound and quarantined records excluded with counts, a ceiling that refuses rather than truncates, and `CheckpointIntegrity` sealing; optional HMAC with `L9_MEMORY_EXPORT_SIGNING_KEY`. Doors are `l9-memory export` and the `memory.export` MCP tool (25 canonical tools), both on `MemoryService.export_bundle`; the remote client method refuses servers older than the release. Tests: 12 unit, 3 parity, 12 security isolation across the store matrix, 2 Postgres integration (DSN-gated); full unit+security suite 2134 passed, 67 skipped.

G34-C census (`docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md`) pins graphiti-core 0.30.2 and MCP server v0.30.2, classifies all 13 MCP tools across the six axes, and disposes of unsafe (`clear_graph`, `delete_entity_edge`, `add_triplet`), redundant and expensive (`summarize_saga`, `build_communities`) features. Core capabilities are proven in-process; live HTTP proof is G34-D.

G34-E M-H3 (`M_H3_NATIVE_FIRST_ASSESSMENT.md`) concludes that no native Graphiti feature meets the governed proposal requirement — resolution/dedup and temporal invalidation are derived-graph behaviour and never retire or contradict canonical records. The residual is the canonical proposal path (worker + ADR-075 amendment); its disposition is pending a CTO decision (no decision ID exists yet), and it is not a release gate; X16 keeps it unhosted.

Audit correction pass (2026-12-02): the carrier guard now requires the established `GRAPHITI_MCP_URL` name the settings loader reads, with a test that runs one graph-on environment through both the guard and `load_settings`; the G34-D fact-search assertions now require empty foreign-tenant results and owning-group group identity, bounded counts and episode support; the handshake identity is documented as the MCP SDK version (1.27.2) with graphiti-core 0.30.2 proven from the image instead; the readiness acceptance no longer relies on `full_capability`; and the M-H3 residual disposition is explicitly pending a CTO decision, not claimed.

Remaining v3.4.0 gates are all substrate-bound: the deployment profile flip (`PROFILE_DELTA_3.4.0_GRAPH_ON.md` records the exact delta), G34-02/G34-04/G34-D live qualification against the pinned HTTP server and fresh Neo4j/GDS, then release receipt, dispatch, the operator's `release` approval, and the single C1 deploy with the `production` approval. The blocking input is the CTO-forwarded Cursor substrate handoff.
