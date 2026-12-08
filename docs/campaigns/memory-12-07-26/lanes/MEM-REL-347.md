# CTO ASSIGN MEM-REL-347 to pool slot P4 (MEM-CAMPAIGN): l9-graphite-memory 3.4.7 release candidate, cut stage

Repo: Quantum-L9/l9-graphiti-memory. Use a fresh worktree from origin/main. CG#1649 stays parked; its instructions are unchanged.

Authority: the master's directive (14:15Z). Prepare the 3.4.7 candidate for everything merged after 69862f2c (the 3.4.6 admitted commit) with the same cut-then-receipt flow as 3.4.6 (MEM17).

## WORK
1. **Inventory.** List every PR merged in `69862f2c..origin/main` (at least #291, #294, #296, #297, #298, plus anything else) and write `docs/campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md`.
2. **Carriers.** Write `docs/campaigns/memory-12-07-26/release-3.4.7/CARRIER_EDITS.md`, mirroring `release-3.4.6/CARRIER_EDITS.md`:
   - re-grep `3.4.6` across the repo;
   - list every carrier line, marking protected ones (Dockerfile, `.l9/deployment.yaml`) as P1..Pn with exact before and after.
3. **Unprotected carriers.** Apply every unprotected carrier edit, mirroring the 3.4.6 cut (#292):
   - pyproject, `version.py`, the `uv.lock` own-version line only (no re-lock), preflight, the assurance tools, the remaining-proof classification and its test key, and CHANGE_SUMMARY.
4. **Protected carriers.** Do NOT edit them. Each needs the operator's exact line typed in THIS session (L-1). Before stopping, commit everything else locally, then STOP and write:
   - `CTO-QUESTION MEM-REL-347: protected lines needed`;
   - the exact proposed operator line, in the 3.4.6 form: "APPROVED: 3.4.7 version carriers in l9-graphiti-memory Dockerfile and .l9/deployment.yaml, exactly the N lines named";
   - the list of file:line entries.
5. **Once the operator line arrives in this session**, apply exactly those lines and verify:
   - carrier tests, the regression classification test, preflight if it runs offline;
   - `scripts/build_release_artifacts.sh` twice, byte-identity reported; these are not the admitted digests.
6. **Spec.** Commit this lane text as `docs/campaigns/memory-12-07-26/lanes/MEM-REL-347.md`.

## WRITE PATHS
Exactly the 3.4.6 cut's paths, with 3.4.7 equivalents:
- the lane spec;
- `release-3.4.7/**`;
- pyproject, `src/l9_graphite_memory/version.py`, `uv.lock` (own version line only);
- `scripts/preflight.sh`;
- `tools/assurance/generate_validation_evidence.py`, `tools/assurance/memory_five_actor_proof.py`;
- `release-work/remaining-proof-classification.json`, `docs/REMAINING_PRODUCTION_PROOF.md`;
- `tests/regression/test_remaining_proof_classification.py` (section key only);
- `CHANGE_SUMMARY.md`;
- the protected lines, only after the operator line.

## NON-GOALS
- No receipt in this PR. The receipt follows as MEM-REL-347-RECEIPT, at this PR's merge commit.
- No tag, release, dispatch, deploy or C1 action.
- No GRAPH_BACKEND or GRAPH-ON change: P-1 and P-2 belong to MEM-GQ.
- Never a secret.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-347.md`
- Every carrier reads 3.4.7.
- The protected diff is exactly the operator-approved lines.
- The notes cover every PR in `69862f2c..` the cut.
- The tests pass, shown in the PR body.
- The double build is reported.
- Only the WRITE PATHS change.

## PUBLISH
1. Make a scoped commit.
2. Run `begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr`. Base: main.
4. Repair CI at the root.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>`.

## OPERATOR DECISIONS (binding)
MEM1–MEM26. L-1 applies.
