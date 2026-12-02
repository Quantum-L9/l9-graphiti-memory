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

1. **l9-deploy #96** (`agent/lm-2/d-maint-v2`, head `5f7b1509d435360c35d35ce30fb119c43e2474e5`): nightly release-sealed maintenance.
   - The master approved the content design. Enrolment comes from the sealed plans. Placeholder errors raise ExecutionError.
   - Still owed: auditor findings D43 (enrolment must fail closed: page through all runs, report a dropped pair or an expired artifact), and a merge of l9-deploy main `4319719`, which carries the #97 org-check fix. After that, Analyze should pass.
2. **#218** (`agent/lm-2/d-maint-memory`, head `5c53ecf8a58dd2c2b0223291c4d0d5c1f49389a3`): the memory side of D-MAINT.
   - Owed: D51. The nightly default is `maintain --all-granted` (exactly the maintenance principal's grants). `L9_MEMORY_MAINTENANCE_NAMESPACES` becomes an optional narrowing override. Zero grants fails by name. Tests, a RUNBOOK line, and a re-audit of the delta.
   - Re-pin it to #96's merge commit.
3. **#235** (this PR): the handoff. It merges before #233 so it lands in the admitted tree.
4. **#233** (`lm-12/rel-320-prep`, head `2ecfa8bb0137e5d2bcfc2bb33e945637aa8ad530`): version carriers 3.2.0, CHANGE_SUMMARY, RUNBOOK status, and a "Not in 3.2.0" list. It merges LAST. Its merge commit is the admitted source.
5. **Receipt** `docs/receipts/l9-memory-release-3.2.0.md`, in the 3.1.0 format.
   - The sub-CTO drafted it against `62a01af`; it was never committed. Rebuild it at #233's merge commit with `SOURCE_DATE_EPOCH=1784592000 bash scripts/build_release_artifacts.sh <dir>`, done twice, byte-identical.
   - The master merges it.
6. **Release.** Dispatch `release.yml` with inputs `version=3.2.0` and `admitted_commit=<#233 merge sha>`. The operator approves the `release` environment once, on Publish. The workflow tags, publishes, creates the Release and verifies all three.
7. **Before deploy**, every Python consumer pins ≥3.1.0 (D31 / F2-PREM0). At minimum that is Cursor-Governance **CG-PIN #1331**, now owned by the other master's Cursor-Governance CTO `session_013kCcgMLqRNCpcxNhu45DGi`, which will report its merge sha. l9-deploy #96 must also be merged.
8. **Deploy.** Dispatch `release-dispatch.yml` from main with tag `v3.2.0` and environment `production`. The operator approves `production` in l9-deploy. Confirm `https://memory.quantumaipartners.com/healthz` reports `package_version` 3.2.0.
9. **Proof.** Run kit #236 (`lane/lm-13/g11-320-proof`, head `483037316406637e76b726b6d9c49e86999fb192`) on the deployed release. One actor writes with `memory.write_agent`, another reads with `memory.get` and `memory.search`, and each receipt shows `source_agent_id`. Logins are needed: the claude.ai connector named exactly "L9-Memory", Cursor, Manus, Codex and Gemini. Then append the close-out (decisions, PRs and merge SHAs, run URLs, proof evidence) to this folder.

## 3. Open PRs at halt

| PR | Head | State | Disposition |
|---|---|---|---|
| #218 | `5c53ecf8a58dd2c2b0223291c4d0d5c1f49389a3` | open | 3.2.0, step 2 |
| #233 | `2ecfa8bb0137e5d2bcfc2bb33e945637aa8ad530` | open | 3.2.0, step 4 |
| #235 | (this PR) | open | 3.2.0, step 3 |
| #236 | `483037316406637e76b726b6d9c49e86999fb192` | open | proof kit, step 9 |
| #219 | `bfccd46aa7f559d023bd821287e76d12ce0994ce` | draft | 3.3.0, deferred |
| #230 | `fa8a557e8b733dba48f91f87b4722bd730606850` | draft | 3.3.0, deferred |
| #231 | `9e869326d244e62948c20491635af8bbdcac4c21` | draft | 3.3.0, deferred |
| #232 | `f2871e02242f18c196f06161d838755845e0f242` | draft | 3.3.0, deferred |
| #234 | `cec133e6fe88a7ef949af485f9283aecec8007ba` | draft | SONAR-CI (D50), deferred |
| l9-deploy #96 | `5f7b1509d435360c35d35ce30fb119c43e2474e5` | open | 3.2.0 deploy, step 1 |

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

## 5. Known facts a resumer needs

- **3.1.0 defect:** 3.1.0 refuses Cursor-Governance hosted hook writes that carry `hook-surface:` tags. #226 fixes it in 3.2.0, so C1 must never run 3.1.0.
- **Release:** `release.yml` (#221) is proven. A 3.1.0-style backfill takes zero approvals; a new version takes one `release` approval. Release creation over REST is refused for these cloud sessions; `release.yml` is the route.
- **Memory main merge rule:** memory main is non-strict, so a PR whose required CI is green and whose `mergeable_state` is `clean` or `unstable` may merge while behind. Catch up only on a real conflict. SonarCloud is not required.
- **Operator approvals:** only GitHub environment approvals (`release`, `production`); see OPAPPROVE1. Every other question is resolved by the CTO from evidence.
- **Cursor-Governance:** handed to the other master CTO and its Cursor-Governance CTO under SCOPE2. That includes CG-PIN #1331, #1283, #1326, #1314, #1299, #1305, #1306, #1294 and the CTO-ONE-PR, LIFECYCLE-PROOF-BOT, MYPY-AUTH0 and PROVENANCE-TAGS-3.2.0 lanes. The CTO-mode velocity rules are law in Cursor-Governance #1315.
- **Sessions:** the memory sub-CTO `session_013kCcgPh7cvQUdENTkq6isd` and its agents were interrupted at halt. They were not archived. A queued message may still start a turn in them.
