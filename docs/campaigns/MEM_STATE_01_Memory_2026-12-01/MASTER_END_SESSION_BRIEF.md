# MEM-STATE-01 / memory-last-mile-v1: master CTO end-session brief

Written 2026-12-02 ~00:10Z by the master CTO (session `session_013kCcgPfPw3xp9K6NJXpS62`). Every agent was stopped on the operator's instruction, verbatim: "Halt all work out of tokens. Seriously." Then: "Upload end session briefs and update campaign plan PR's for full handoff".

PR state below was read through the GitHub REST API at about 00:05Z. Re-read it before you resume. The deferred 3.3.0 work and both decision logs (the sub-CTO's D1–D52 and the master's ledger) are in [HANDOFF_3.3.0_DEFERRED.md](HANDOFF_3.3.0_DEFERRED.md).

## 1. Where the campaign stands

| Goal (campaign DONE) | State at halt |
|---|---|
| v3.1.0 released | **Done.** Annotated tag `v3.1.0` is object `3a5f1f1df0dd447b43981ac48035419076bcdb11`, peeled to `e9ce2ef4d278d90f2693b43e02a0cc929d24c510`. PyPI digests equal the receipt (wheel `577d9acb…5850`, sdist `d0b109e6…bafa`). The GitHub Release was created by `release.yml` run 46749898097, and the master verified it independently. |
| v3.2.0 released | **Not cut.** Five items remain (section 2). |
| C1 upgraded | **Not done.** C1 serves 3.0.0. Decision C1BATCH1 is one deploy of the final release. DEFER33 makes 3.2.0 the final release. |
| Cross-agent proof on C1 (writer and reader, five actors) | **Not run.** The kit is #236. It runs once, on the deployed 3.2.0. |
| Five actors bound | **Done.** Dry run of `provision_memory_operator_grants.py --native-clients`: the operator subject is bound with manus-native → manus/manus-cloud, codex-native → codex/codex-cli and gemini-native → gemini/gemini-cli; "would change nothing". claude-code and cursor were bound earlier. |

The memory main head at halt was `df0b1bbbb3f9db9d1519d5d5a886af440ea9d482`, from #215.

## 2. Remaining path to 3.2.0, C1 and the proof (in order)

1. **#240** stacked on **#218** (`agent/lm-2/d-maint-memory--fix`, head `d838283303c02a2759e4a2742ae3d53ffffc8dc5`): the only maintenance schedule is `.github/workflows/nightly-maintenance.yml` (decision MAINT-SCHED1).
   - `maintain --all-granted` uses the maintenance principal's concrete grants (`L9_MEMORY_MAINTENANCE_GRANTS`). `L9_MEMORY_MAINTENANCE_NAMESPACES` is an optional narrowing override and cannot widen authorization. Zero concrete grants fails by name.
   - An unattended firing is a dry run. Apply is a manual dispatch that names a verified backup id.
   - The deployment profile does not declare a maintenance command. This repository does not SSH to C1. D15 and D26 stay in the campaign log as history.
2. **#239** stacked on **#235** (`lane/handoff-33--fix`): this handoff. It merges before the release-preparation pull request.
3. **#238** stacked on **#233** (`lm-12/rel-320-prep--fix`, head `9ebbb6b4d7e62bdcc635a069fc3f19488f3fd528`): version carriers 3.2.0, CHANGE_SUMMARY, and RUNBOOK status. This pull request is release preparation, not a release admission. It merges last, after #240 and this handoff. Admission is a separate receipt against that final tree.
4. **Receipt** `docs/receipts/l9-memory-release-3.2.0.md`, in the 3.1.0 format.
   - The sub-CTO drafted it against `62a01af`; it was never committed. Rebuild it at the final admitted tree with `SOURCE_DATE_EPOCH=1784592000 bash scripts/build_release_artifacts.sh <dir>`, done twice, byte-identical.
   - The master merges it.
5. **Release.** Dispatch `release.yml` with inputs `version=3.2.0` and `admitted_commit=<admitted sha>`. The operator approves the `release` environment once, on Publish. The workflow tags, publishes, creates the Release and verifies all three.
6. **Before deploy**, every Python consumer pins ≥3.1.0 (D31 / F2-PREM0). At minimum that is Cursor-Governance **CG-PIN #1331**, now owned by the other master's Cursor-Governance CTO `session_013kCcgMLqRNCpcxNhu45DGi`, which will report its merge sha.
7. **Deploy.** Dispatch `release-dispatch.yml` from main with tag `v3.2.0` and environment `production`. The operator approves `production` in l9-deploy. Confirm `https://memory.quantumaipartners.com/healthz` reports `package_version` 3.2.0. Do not add a second maintenance schedule.
8. **Proof.** Run kit #236 (`lane/lm-13/g11-320-proof`, head `85b4f0087542b52f08df15dc77d791a37e7972ad`) on the deployed release. One actor writes with `memory.write_agent`, another reads with `memory.get` and `memory.search`, and each receipt shows `source_agent_id`. The validator also requires the sent arguments and the persisted content and `provenance.source_agent_id` to equal the planned write. Logins are needed: the claude.ai connector named exactly "L9-Memory", Cursor, Manus, Codex and Gemini. Then append the close-out (decisions, PRs and merge SHAs, run URLs, proof evidence) to this folder.

## 3. Open PRs at halt

| PR | Head | State | Disposition |
|---|---|---|---|
| #218 | `5c53ecf8a58dd2c2b0223291c4d0d5c1f49389a3` | open | parent of #240 |
| #240 | `d838283303c02a2759e4a2742ae3d53ffffc8dc5` | open | 3.2.0 maintenance fix, stacks on #218 |
| #233 | `2ecfa8bb0137e5d2bcfc2bb33e945637aa8ad530` | open | parent of #238 |
| #238 | `9ebbb6b4d7e62bdcc635a069fc3f19488f3fd528` | open | 3.2.0 release preparation, stacks on #233, merges last |
| #235 | `d82513208b90fbeebe06b8ff956f7bed7ad8e5cc` | open | parent of #239 |
| #239 | (this correction) | open | 3.2.0 handoff, stacks on #235 |
| #236 | `85b4f0087542b52f08df15dc77d791a37e7972ad` | open | proof kit, step 8 |
| #219 | `bfccd46aa7f559d023bd821287e76d12ce0994ce` | draft | 3.3.0, deferred |
| #230 | `fa8a557e8b733dba48f91f87b4722bd730606850` | draft | 3.3.0, deferred |
| #231 | `9e869326d244e62948c20491635af8bbdcac4c21` | draft | 3.3.0, deferred |
| #232 | `f2871e02242f18c196f06161d838755845e0f242` | draft | 3.3.0, deferred |
| #234 | `cec133e6fe88a7ef949af485f9283aecec8007ba` | draft | SONAR-CI (D50), deferred |
| l9-deploy #96 | `5f7b1509d435360c35d35ce30fb119c43e2474e5` | open | not a 3.2.0 prerequisite (MAINT-SCHED1); left open |

## 4. Merged in this campaign (l9-graphiti-memory)

| PR | Merge | Merged (UTC) | Title |
|---|---|---|---|
| #189 | b281894 | 2026-12-01T17:47 | build(deps): codeql-action group |
| #190 | 40b3bc1 | 2026-12-01T17:48 | build(deps): sonarqube-scan-action 8.5.x |
| #196 | 6550f2d | 2026-12-01T17:48 | docs(campaigns): Layers 1-3 repair handoff |
| #194 | 468906b | 2026-12-01T17:48 | test(phase6): confinement test isolation |
| #199 | 9391106 | 2026-12-01T17:49 | fix(active): identifier fullmatch; redis floor |
| #202 | b233780 | 2026-12-01T17:49 | fix(identity): pin authority revision |
| #200 | 3c2080d | 2026-12-01T17:49 | test(oauth): Claude-written memory reads back in Cursor |
| #206 | 5dc583e | 2026-12-01T18:09 | docs(campaigns): MEM-STATE-01 executable spec |
| #201 | caffc26 | 2026-12-01T18:25 | feat(client-config): native Streamable HTTP Cursor entry |
| #208 | 96344e8 | 2026-12-01T19:41 | feat(m0): additive responses, strict selectors |
| #207 | e9ce2ef | 2026-12-01T19:42 | docs(release): 3.1.0 change summary (the 3.1.0 admitted source) |
| #209 | ab06ffc | 2026-12-01T19:55 | docs+tools: five-actor proof kit |
| #212 | 365fe06 | 2026-12-01T19:55 | feat(identity): operator-pinned authority coordinates |
| #204 | e3b4b25 | 2026-12-01T19:55 | feat(observability): reads name their reader |
| #211 | 197c7ae | 2026-12-01T19:55 | refactor(postgres): fixed-literal search predicate |
| #213 | 761d78e | 2026-12-01T20:05 | feat(generated-data): real MemoryClass |
| #205 | e7ce83a | 2026-12-01T20:06 | feat(remote_client): OAuth token providers |
| #216 | 329f7fb | 2026-12-01T20:28 | docs(release): 3.1.0 admission receipt |
| #214 | 553f87e | 2026-12-01T20:46 | feat: M-D redaction and class half-lives |
| #210 | 3ef44c2 | 2026-12-01T21:11 | feat(trust): per-door cap, server-stamped surface |
| #221 | f013382 | 2026-12-01T21:30 | ci(release): automated release from a merged receipt |
| #217 | 5bb87a3 | 2026-12-01T21:31 | docs(adr-021): fixtures carry no secret shapes |
| #191 | f51d6ef | 2026-12-01T21:31 | fix(qualification): reasoning effort; projection refresh |
| #222 | b9e48a5 | 2026-12-01T21:32 | feat(admission): same-digest hint |
| #225 | 76cdcf3 | 2026-12-01T21:52 | ci: merge_group readiness |
| #220 | 818cf49 | 2026-12-01T22:01 | fix(ci): corpus projection PR via GH_TOKEN |
| #228 | 583fec0 | 2026-12-01T22:22 | chore: corpus projection at .github 8b7b6bd |
| #226 | 9c86242 | 2026-12-01T22:22 | fix(authz): D25 judges hook-surface tags (fixes a 3.1.0 refusal of CG hook writes) |
| #229 | 329660e | 2026-12-01T22:44 | test(qualification): static secrets, host allow-list (into #192) |
| #227 | 7621e86 | 2026-12-01T22:44 | test: no literal credential shapes (DOC-2B) |
| #192 | 62a01af | 2026-12-01T23:21 | feat(qualification): configurable model port, DeepSeek default |
| #215 | df0b1bb | 2026-12-01T23:56 | feat(search): M-C1 read selectors |

l9-deploy #97 merged as `4319719`. It is the make-v2 facade that fixes `Analyze (central Core)` on every l9-deploy PR.

## 5. Plan to complete 3.3.0 and 3.4.0 (for the agent who picks this up)

Do this only after 3.2.0 has been released and deployed (section 2). DEFER33 halts 3.3.0 until the operator resumes it. The binding sources are, highest first:
1. [EXECUTABLE_SPEC.md](EXECUTABLE_SPEC.md): section 3 (releases and store rules), section 4 (slice contracts and tests), section 5 (lane paths).
2. [HANDOFF_3.3.0_DEFERRED.md](HANDOFF_3.3.0_DEFERRED.md): section 2 (lane state and open audit items), section 3 (fixed compatibility rules), section 4 (resume steps).
3. The decision logs.

**Already shipped from the original 3.3.0 list (not to be redone):** M-H1 typed payloads (#213) and M-H2 same-digest hint (#222).

**3.3.0 scope and order**

| # | Slice | PR (draft) | What is left before ready-to-merge |
|---|---|---|---|
| 1 | M-G hydrate extension (L7) | #219 | Merge main. Fix the red `validate (3.12)`. Close F2 (V-011 pin) and F1 (a real store failure after expiry must not be labelled DEFERRED). Re-audit. |
| 2 | M-E correction under R3 = AUTHORITY (L8) | #231, stacked on #219 | After #219 merges: retarget to main, merge main, re-pin V-011 (151→152), and advertise capability V3 (audit NIT). Re-audit. Per D41, `as_of` uses request-driven canonicalization v3 with no response field. |
| 3 | M-C2 `memory.list` (L9) | #230 | Its mergeable state is `dirty`, so merge main and resolve the conflicts. Close the F1/F2 pin findings and the conformance-skip NIT. Re-audit. |
| 4 | SECRET-PII (D44, D49) | #232 | Close the audit findings: the D49 digest is taken over the redacted content; F1 takes userinfo up to the last `@`; NIT 1 is the ADR-080 amendment; NIT 2. Re-audit. |
| 5 | SONAR-CI (D50) | #234 | Read the `validate` job log for the SonarCloud background-task result, then fix the root cause. It is CI only and does not gate the release. |
| 6 | GRAPH-ON (c): projection on by default | none | Not started. Set the backends in the deployment profile (`.l9/deployment.yaml` and its rendered runtime.env); never in the Dockerfile (rule 93; startup guard at `Dockerfile:100-107`). Read the C1 Neo4j facts from l9-deploy. Choosing the reranker and embedder (DeepSeek has no embedding API) is the CTO's decision, based on code and the secrets that exist. Add a test that the profile value wins over the image default. |

**Release 3.3.0:**
- A release-prep PR (version carriers, CHANGE_SUMMARY, RUNBOOK) merges last.
- Then the receipt at that merge commit, built twice and byte-identical, which the CTO merges.
- Then dispatch `release.yml` (`version=3.3.0`, `admitted_commit=<sha>`); the operator gives one `release` approval.
- The consumer-pin gate (EXECUTABLE_SPEC section 3) and D31 apply.
- C1 then gets one more deploy, with one `production` approval and a re-run of proof kit #236.

**3.4.0 (not started):**
- M-F export. It depends on M-C2 and M-E (`as_of`). Spec section 4 lists its tests.
- M-H3 proposals. It needs D-MAINT live on C1 and an ADR-075 amendment.

**Rules that bind all of it:**
- Index-only DDL. No `_SCHEMA_VERSION` or `MEMORY_SCHEMA_VERSION` bump in 3.2.0–3.3.0. Never bump `CONTROL_PLANE_CONTRACT_VERSION`.
- Response fields only under D22 and D31.
- One PR per lane: the auditor commits its failing tests to the lane's PR, under the operator's rule in Cursor-Governance #1334, once merged.
- The per-merge proof is green CI at the live head plus an audit PASS at that head (Cursor-Governance #1315).
- The operator approves only GitHub environments (OPAPPROVE1).

## 6. Decision ledgers

- The sub-CTO's log D1–D52 is verbatim in [HANDOFF_3.3.0_DEFERRED.md](HANDOFF_3.3.0_DEFERRED.md) section 5.
- The master CTO's ledger is readable in that file's section 6, and machine-readable in [master_decision_ledger.json](master_decision_ledger.json), exported from `ops/autonomy/cto_campaign.py decide show` at the halt.
  - Entries with `"answer": null` were never answered by the operator. They are master CTO choices, made on each entry's `recommended` option.
  - OPAPPROVE1 was recorded late: the first write failed on the registry mirror, and the answer was stored at 2026-12-01T23:58Z. Its timestamp is the time of recording, not of the operator's words (~20:38Z).

## 7. Known facts a resumer needs

- **3.1.0 defect:** 3.1.0 refuses Cursor-Governance hosted hook writes that carry `hook-surface:` tags. #226 fixes it in 3.2.0, so C1 must never run 3.1.0.
- **Release:** `release.yml` (#221) is proven. A 3.1.0-style backfill takes zero approvals; a new version takes one `release` approval. Release creation over REST is refused for these cloud sessions; `release.yml` is the route.
- **Memory main merge rule:** memory main is non-strict, so a PR whose required CI is green and whose `mergeable_state` is `clean` or `unstable` may merge while behind. Catch up only on a real conflict. SonarCloud is not required.
- **Operator approvals:** only GitHub environment approvals (`release`, `production`); see OPAPPROVE1. Every other question is resolved by the CTO from evidence.
- **Cursor-Governance:** handed to the other master CTO and its Cursor-Governance CTO under SCOPE2. That includes CG-PIN #1331, #1283, #1326, #1314, #1299, #1305, #1306, #1294 and the CTO-ONE-PR, LIFECYCLE-PROOF-BOT, MYPY-AUTH0 and PROVENANCE-TAGS-3.2.0 lanes. The CTO-mode velocity rules are law in Cursor-Governance #1315.
- **Sessions:** at 00:15Z the memory sub-CTO and every idle agent with nothing to push were archived (lm-1, lm-3, lm-8, lm-10, lm-12, lm-13, lm-14, lm-15). One session is kept: **lm-2** (`session_013kCcgKc9rkB8NJnNH8MTvf`). It holds **3 unpushed commits for l9-deploy #96** (the D43 fixes and the merge of l9-deploy main) and waits for a "continue" to publish them via `make pr`. Release those commits before the session is reclaimed, or redo D43 from this brief.
