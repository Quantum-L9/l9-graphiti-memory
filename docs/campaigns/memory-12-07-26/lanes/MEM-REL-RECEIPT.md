# MEM-REL-RECEIPT — lane spec (campaign memory-12-07-26)

Recorded verbatim from the CTO ASSIGN to pool slot P2, received 2026-12-08.

CTO ASSIGN MEM-REL-RECEIPT

Brief-Kind: builder

# CTO ASSIGN MEM-REL-RECEIPT to pool slot P2 (MEM-CAMPAIGN) — l9-graphite-memory 3.4.6 admission receipt

Authority:
- MEM17 (release preparation).
- The master confirmed that #292 (MEM-REL-CUT) merged. Merge commit: 69862f2c40b4a29877d805a634173545bec38ea0 (2026-12-08T04:54:49Z). That commit is the admitted commit.

Pattern: `docs/receipts/l9-memory-release-3.4.5.md` on main, the e278403 → 12725fe pattern. Mirror its structure field for field.

## WORK
1. Fetch main fresh. Confirm that main contains 69862f2c40b4a29877d805a634173545bec38ea0. If main has moved past it, the receipt still names 69862f2c, not main's head.
2. Check out the admitted commit and run `scripts/build_release_artifacts.sh` twice there.
   - Record both runs' digests (wheel, sdist, and anything else the 3.4.5 receipt records), and whether the two runs are byte-identical.
   - If they are not identical, stop. Report CTO-BLOCKER with the differing artifact and do not write a receipt.
3. Write `docs/receipts/l9-memory-release-3.4.6.md`, mirroring the 3.4.5 receipt:
   - version 3.4.6;
   - admitted commit 69862f2c40b4a29877d805a634173545bec38ea0;
   - tag `v3.4.6` (not yet created);
   - the digests from step 2;
   - the verification commands and their results;
   - a link to `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`.
   Every value is measured, never copied or invented.
4. Run whatever validator, test or preflight checks receipts (grep for `l9-memory-release-3.4.5` in tests/tools/scripts) and report the results in the PR body.
5. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT.md`.
6. In your ready line, also give the one-line operator action, in this form: "Operator: run release.yml with tag v3.4.6 and admitted commit 69862f2c40b4a29877d805a634173545bec38ea0, then release-dispatch.yml with tag=v3.4.6 environment=production". Correct the workflow input names to the real ones from `.github/workflows/release.yml` and `release-dispatch.yml`.

## WRITE PATHS
- `docs/receipts/l9-memory-release-3.4.6.md`
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT.md`
- If a receipt index or list exists that the 3.4.5 receipt PR also touched: that file only, and name it in the PR.

## NON-GOALS
- No tag, no Release or Release-dispatch run, no deploy, no C1 action. No change to Dockerfile or .l9/deployment.yaml. No GRAPH_BACKEND change. Never a secret value. Never an invented digest.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT.md`
- The receipt names admitted commit 69862f2c40b4a29877d805a634173545bec38ea0 and version 3.4.6, and mirrors the 3.4.5 receipt's fields.
- Each digest in the receipt equals the output of `scripts/build_release_artifacts.sh` at the admitted commit. Two runs are recorded as byte-identical.
- Any receipt validator or test passes, shown in the PR body.
- The PR diff touches only the WRITE PATHS.
- The ready line carries the one-line operator action, with the real workflow input names.

## PUBLISH
When done, publish without asking anyone:
1. Make a scoped commit.
2. Run `l4_local.py begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main.
4. Subscribe to the PR, repair CI at the root, and resolve every thread.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM22.
