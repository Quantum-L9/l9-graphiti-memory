Brief-Kind: builder

# CTO ASSIGN MEM-REL-RECEIPT-347 — l9-graphite-memory 3.4.7 admission receipt

Campaign MEMORY-OPERATIONAL-ACTIVATION. Memory CTO session_0144YsS1PeqpLHhHQpgMJLRH.
Repository: Quantum-L9/l9-graphiti-memory.

## Authority
- The operator decided "A for 3.4.7" (typed in the master session at about 22:45Z): 3.4.7 ships through the
  existing receipt-gated `release.yml` chain.
- #306 (MEM-REL-347) merged to main as f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347 (master's MERGED
  notice, 2026-12-10T00:00Z). It is the admitted commit.

Pattern: `docs/receipts/l9-memory-release-3.4.6.md` on main, and its lane
`docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT.md`. Mirror the 3.4.6 receipt field for field.

## WORK
1. Fetch main fresh and confirm it contains f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347. If main has moved past it, the receipt still names
   f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347, not main's head.
2. Check out f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347 and run `scripts/build_release_artifacts.sh` twice there.
   - Record every digest the 3.4.6 receipt records, and whether the two runs are byte-identical.
   - If they are not identical, stop. Report CTO-BLOCKER with the differing artifact. Write no receipt.
3. Write `docs/receipts/l9-memory-release-3.4.7.md`, mirroring 3.4.6:
   - version 3.4.7;
   - admitted commit f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347;
   - tag `v3.4.7` (not yet created);
   - the measured digests;
   - the verification commands and their results;
   - a link to `docs/campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md`.

   Every value is measured. Nothing is copied or invented.
4. Run every validator, test and preflight that checks receipts. That includes
   `python3 scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.7 --admitted-commit f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347`,
   plus whatever greps for `l9-memory-release-3.4.6` find in tests/, tools/ and scripts/. Quote the results in
   REPORT.md and in the PR body.
5. First commit: this brief, verbatim, as the lane spec at
   `docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT-347.md`.
6. In your ready line, give the exact operator action, using the real input names from
   `.github/workflows/release.yml` and `release-dispatch.yml`.

## WRITE PATHS
- `docs/receipts/l9-memory-release-3.4.7.md`
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT-347.md`
- A receipt index or list file, only if the 3.4.6 receipt PR also touched one. Name it in the PR.

## NON-GOALS
- No tag, no Release or Release-dispatch run, no deploy, no C1.
- No change to Dockerfile or .l9/deployment.yaml.
- Never a secret value. Never an invented digest.

## SPEC
Spec file: docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT-347.md
- The receipt names f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347 and version 3.4.7, and mirrors the 3.4.6 receipt's fields.
- Every digest equals `scripts/build_release_artifacts.sh` output at f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347, with two runs recorded as
  byte-identical.
- `release_receipt_check.py receipt` passes for 3.4.7 at f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347, as do any other receipt
  tests. The output is shown in the PR body.
- The PR diff touches only the WRITE PATHS.

## PUBLISH
- Branch from freshly fetched origin/main with `ops/scripts/agent_worktree_start.sh`. Never rebase.
- Make scoped commits.
- Run `l4_local.py begin --contract-id MEM-REL-RECEIPT-347`, then `authorize-release`. Then, as a separate call,
  `PR_REMEDIATE=0 make pr`.
- Report `CTO-STATUS: published <pr> <head>`.
- Drive CI green (fix-first).
- Report `CTO-STATUS: ready-to-merge <pr> <head>`.
