# Lane MEM-AUTO-RELEASE — l9-graphiti-memory releases with zero human environment approvals

Brief-SHA256: dd21cff94f3a064393c9638b650701ace2cf44ea5bdb34c99dffacbea6292c19 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-AUTO-RELEASE

Brief-Kind: builder

# Lane MEM-AUTO-RELEASE — l9-graphiti-memory releases with zero human environment approvals (Option L)

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY). Decision: master CTO answer M-ANS-MEM-43 (2026-12-11), Option L approved. Operator, verbatim (relayed): "How was CEG and EIE and GATE released and deployed without me approving a single thing? But for memory, I have to approve every single release. This is the opposite of seamless." Repository: Quantum-L9/l9-graphiti-memory (attach with push). Memory is ON (M-DIR-ALL-28): hydrate ["l9-graphiti-memory"] first, search before decisions (e.g. "release receipt admission", "Core release engine"), record reuse, write lessons, synthesize procedures at close.

## Facts (verified by CTO recon at main d20f8384)
- Human approvals come only from GitHub environment `release` required reviewers on: release.yml, publish.yml (PyPI trusted publishing; publisher bound to publish.yml + env `release`), release-container.yml job `release` (Core container-release action ff4d6c9; sends l9.release.requested.v2 to l9-deploy), typescript-client-publish.yml. The operator removes the reviewers but KEEPS the environment name `release` (so the PyPI publisher still matches). Do NOT remove `environment: release` from publish.yml.
- release-dispatch.yml exists so the requester is the bot, not the approving human.
- 3.4.8 path: receipt PR merged → human-dispatched release.yml (tag via REST, Release, dispatch publish.yml) → human-dispatched release-dispatch.yml → release-container.yml.

## SPEC
1. release.yml: add an automatic trigger: `push` to main whose diff ADDS docs/receipts/l9-memory-release-<version>.md (path filter + a job step that derives version and admitted_commit from the added receipt with the repo's own scripts/release_receipt_check.py; refuse if more than one receipt is added or none parses). Keep workflow_dispatch for manual recovery. All existing admission/tag/verify logic unchanged (ADR-094: the merged receipt is the admission).
2. After release.yml's verify job succeeds, dispatch release-container.yml for the tag with environment=production automatically (reuse release-dispatch.yml's dispatch logic or call it; keep the requester-is-bot property). release-dispatch.yml stays for manual recovery.
3. Upload `deployment-request.json` (the l9.deployment-request/v2 document the container-release action builds) as an asset on the GitHub Release for the tag, so Core's binding dispatcher (l9-ci-core tools/l9_bindings/dispatch.py) can re-emit it. If the composite action does not expose it, write it from the action's outputs in release-container.yml.
4. Byte identity unchanged: same scripts/build_release_artifacts.sh, SOURCE_DATE_EPOCH, verify job; receipt sha256 == PyPI == Release asset.
5. typescript-client-publish.yml: no logic change (ungated once reviewers are removed).
6. Tests: the repo's workflow tests (tests/deployment/carrier/test_release_workflow.py and similar: grep tests for release.yml) updated/extended to assert the new trigger, the receipt-derived inputs, the automatic container dispatch, and that publish.yml still names environment `release`. actionlint passes.
7. Docs: RUNBOOK/RELEASING section updated: "merge receipt → automatic release"; ADR-022/ADR-094 amendment only if the repo's ADR rules require one for a workflow-trigger change (then append-only amendment).
8. Lane spec file committed in the PR: docs/campaigns/mem-conv-12-10/lanes/MEM-AUTO-RELEASE.md (this brief verbatim + Brief-SHA256).

## WRITE PATHS
.github/workflows/release.yml, .github/workflows/release-container.yml, .github/workflows/release-dispatch.yml (only if reused), their tests, RUNBOOK/release docs, docs/adr (amendment only if required), the lane spec. Never Dockerfile or .l9/deployment.yaml (operator-protected).

## PUBLISH
Fresh worktree off origin/main. Scoped commits, l4_local.py begin --contract-id MEM-AUTO-RELEASE, authorize-release, then separately PR_REMEDIATE=0 make pr. Drive green. Report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head> lane-spec docs/campaigns/mem-conv-12-10/lanes/MEM-AUTO-RELEASE.md memory: hydrate <receipt>, reuse <n>, writes <n>`, then `CTO-STATUS: idle`. Never merge. Note: the CTO merges this only after the 3.4.8 C1 deploy completes.
<!-- brief:end -->

## Reinstatement (2026-12-11)

The CTO withdrew this lane at 21:15Z (relayed operator ruling M-ANS-MEM-45:
"Disable memories and use cores to release and deploy that's why it's there")
and reinstated it at 21:17Z, unchanged (relayed M-ANS-MEM-48, verbatim:
"You just said deploy can't deploye or release memory. Don't change it I'll
change the settings instead"). Both messages reached the builder after this
pull request was published, so the lane continued from its own commits. ADR-094
is unchanged; the brief above still governs.
