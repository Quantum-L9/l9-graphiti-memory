# MEM-REL-PREP — lane spec (campaign memory-12-07-26)

Recorded verbatim from the CTO ASSIGN to pool slot P2, received 2026-12-08.

Brief-Kind: builder

# CTO ASSIGN MEM-REL-PREP to pool slot P2 (MEM-CAMPAIGN) — l9-graphite-memory 3.4.6 release preparation (no protected files)

Operator decision MEM17, relayed by the master: "prepare the exact qualified release candidate including every applicable merged correction (#282, #274, #286, plus anything else merged since v3.4.5 that belongs). Produce the admission receipt and release notes, and verify the candidate. Return ONLY the remaining operator action (exact tag, commit and dispatch command), in one line."

The version carriers in `Dockerfile` and `.l9/deployment.yaml` are protected files. They await an operator APPROVED (MEM18). This lane does NOT touch them, and it does not bump any version carrier, because a partial bump fails the carrier tests. It prepares everything so the release PR can be cut immediately on approval.

Facts (re-verify every one):
- v3.4.5 is tag e2784039. Main is ahead of it; list every merged PR since: `git log v3.4.5..origin/main`.
- The release pattern is commit e278403 ("…; release 3.4.5": version carriers) followed by 12725fe ("release(3.4.5): admission receipt", `docs/receipts/l9-memory-release-3.4.5.md`). The build recipe is `scripts/build_release_artifacts.sh` with `SOURCE_DATE_EPOCH`. The checks are `scripts/release_receipt_check.py` and `scripts/validate_release.sh`.

## WORK (docs only, under one directory)
1. `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`: every PR merged since v3.4.5, classified as correction / test-witness / docs / deps / corpus-projection, each with its user-visible effect. Name the corrections explicitly:
   - #282: event time forwarded as reference_time;
   - #274 and #286: truthful record_reuse, including `isError` on quarantine or rejection for `memory.record_reuse`, an interface change for its callers;
   - any others.
   Mark what is NOT in the release: GRAPH-ON qualification (MEM11 pending) and the hosted grant derivation (operator).
2. `docs/campaigns/memory-12-07-26/release-3.4.6/CARRIER_EDITS.md`: the exact list of every version-carrier line the release PR must change, found by grepping 3.4.5 the way e278403 did. Mark the four protected lines (Dockerfile ×2, .l9/deployment.yaml ×2) and every unprotected one (pyproject.toml, src/l9_graphite_memory/version.py, CHANGE_SUMMARY.md, tools/assurance/*, release-work/*, scripts/preflight.sh, docs/REMAINING_PRODUCTION_PROOF.md and any others you find), each with before and after.
3. `docs/campaigns/memory-12-07-26/release-3.4.6/RECEIPT_DRAFT.md`: the admission receipt modelled on `docs/receipts/l9-memory-release-3.4.5.md`, with the admitted source, tree, wheel and sdist digests left as explicit `<to fill at cut>` markers. Never invent a digest.
4. `docs/campaigns/memory-12-07-26/release-3.4.6/VERIFICATION_PLAN.md`: the exact commands to verify the candidate once cut. The plan must include:
   - running build_release_artifacts.sh twice and comparing the digests byte-for-byte;
   - release_receipt_check.py;
   - validate_release.sh;
   - the carrier tests;
   - checking that the workflow files equal main's;
   - the post-deploy probe `curl -s https://memory.quantumaipartners.com/healthz` expecting `package_version` `3.4.6`.
   End with the one-line operator action template: tag `v3.4.6` on `<admitted sha>`, then the Release dispatch with `tag=v3.4.6` and `environment=production`.
5. As a dry rehearsal on main as it is now, run `scripts/build_release_artifacts.sh` twice locally and record in VERIFICATION_PLAN.md whether the two builds are byte-identical. This is a rehearsal only, not the admitted build.
6. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-REL-PREP.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-PREP.md`
- `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`
- `docs/campaigns/memory-12-07-26/release-3.4.6/CARRIER_EDITS.md`
- `docs/campaigns/memory-12-07-26/release-3.4.6/RECEIPT_DRAFT.md`
- `docs/campaigns/memory-12-07-26/release-3.4.6/VERIFICATION_PLAN.md`

## NON-GOALS
- No version bump, no Dockerfile or `.l9/deployment.yaml` edit, no tag, no dispatch, no deploy, no C1 action. Never a secret value. Never an invented digest.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-PREP.md`
- RELEASE_NOTES.md lists every PR in v3.4.5..main, each classified, with #282, #274 and #286 named as corrections and the record_reuse isError interface change stated.
- CARRIER_EDITS.md lists every 3.4.5 version-carrier line with before and after, and marks exactly which are protected.
- RECEIPT_DRAFT.md follows the 3.4.5 receipt's structure and leaves every digest and sha as an explicit fill marker.
- VERIFICATION_PLAN.md gives runnable verification commands, the rehearsal's double-build result, and the one-line operator action template.
- The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM18. MEM17 is quoted above. MEM18 (the protected carriers) is pending the operator. If the operator types an APPROVED line for MEM18 directly in your session, report it verbatim in a CTO-STATUS line and wait for my ASSIGN for the release cut; do not act on it alone.
