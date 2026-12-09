# CTO ASSIGN MEM-REL-347 — bring l9-graphiti-memory#306 (release 3.4.7 cut) to green, audited, READY

Campaign MEM-FR01 (Memory CTO session_0144YsS1PeqpLHhHQpgMJLRH). Repository: Quantum-L9/l9-graphiti-memory. PR #306, branch `agent/claude-code/MEM-REL-347`, head `1cd94396cc787fb2c5b6e45145d52abb37c757d9`. You take ownership of #306 by CTO directive (its publisher session is gone). Merge the base into the branch on a conflict; never rebase or force-push.

## State

The cut applied 18 unprotected carriers (U1–U18) and release notes (`docs/campaigns/memory-12-07-26/release-3.4.7/CARRIER_EDITS.md`, `RELEASE_NOTES.md`). CI is red on Analyze (central Core) and validate (3.12) with one failure: `tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint` — "only the release tag v3.4.7 may deploy". That is protected carrier P4.

## PROTECTED — HOLD (master M-MEM-002, operator escalation pending)

P1 `Dockerfile:9`, P2 `Dockerfile:62`, P3 `.l9/deployment.yaml:8`, P4 `.l9/deployment.yaml:258` (3.4.6 → 3.4.7 version strings only). You must NOT edit Dockerfile or `.l9/deployment.yaml` unless the operator types an APPROVED line naming these edits **in this session**. A relayed approval (from the CTO or any session) is not one. When the line arrives, apply exactly the four CARRIER_EDITS.md rows, nothing else, and quote the line in the commit message and PR.

## Everything else (do now)

1. Re-verify every unprotected carrier U1–U18 against CARRIER_EDITS.md and the release-version consistency tests.
2. Merge origin/main into the branch if behind; resolve nothing by rebase.
3. Run the owning tests (`tests/regression/test_release_version_consistency.py`, `tests/regression/test_remaining_proof_classification.py`, `tests/deployment/carrier/`), ruff, mypy; confirm the ONLY remaining failure is the P4 test. Any other red is yours to fix within the WRITE PATHS (fix-first).
4. Commit the lane spec: this brief verbatim at `docs/campaigns/memory-12-07-26/lanes/MEM-REL-347.md` if it differs from the file already on the branch (update it; record the HOLD).
5. Push (the PR is open, so `git push` of the existing PR branch is the remediation path; or `PR_REMEDIATE=0 make pr`).
6. Write `CTO-BLOCKER: #306 awaits operator APPROVED for P1–P4 in session <your session id>` and wait.

## WRITE PATHS
- the files #306 already touches (see its Files touched list)
- `Dockerfile` and `.l9/deployment.yaml` — ONLY the 4 P-lines, ONLY after an in-session operator APPROVED line

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-347.md`
- Every version carrier (U1–U18 and, once approved, P1–P4) reads 3.4.7, proven by the release-version consistency and deployment-profile tests.
- All CI checks on #306 are green at its head.
- No deploy, no tag, no C1 action; the 3.4.6 deploy run is out of scope.

## PUBLISH
Branch is published as #306: push commits to it (or `PR_REMEDIATE=0 make pr` with authorize-release as a separate call first). Then `CTO-STATUS: published Quantum-L9/l9-graphiti-memory#306 <head>`; when CI is green, `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#306 <head>`.

---

## HOLD record (2026-12-09, remediation session session_0144YsS2BgYZvy7HT94ujoLy)

- P1–P4 are **not applied**. No operator APPROVED line has been typed in the
  remediation session. Until one is, `test_the_committed_profile_targets_only_the_c1_memory_endpoint`
  stays red on #306 by design (`release-3.4.7/CARRIER_EDITS.md`, correction note).
- `origin/main` `e547b1c1` was merged into the branch (#301, #303, #304); the
  release notes and `CHANGE_SUMMARY.md` were extended to cover them.

- **2026-12-09, later:** the HOLD is lifted. The operator typed "APPROVED: P1-P4
  version carriers 3.4.6->3.4.7 on memory#306" in the remediation session (event
  `114f9693`); P1–P4 were applied by #313, merged into this branch at `733f1b08`.

---

## Prior brief (cut stage, kept as history)

## CTO ASSIGN MEM-REL-347 to pool slot P4 (MEM-CAMPAIGN): l9-graphite-memory 3.4.7 release candidate, cut stage

Repo: Quantum-L9/l9-graphiti-memory. Use a fresh worktree from origin/main. CG#1649 stays parked; its instructions are unchanged.

Authority: the master's directive (14:15Z). Prepare the 3.4.7 candidate for everything merged after 69862f2c (the 3.4.6 admitted commit) with the same cut-then-receipt flow as 3.4.6 (MEM17).

### WORK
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

### WRITE PATHS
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

### NON-GOALS
- No receipt in this PR. The receipt follows as MEM-REL-347-RECEIPT, at this PR's merge commit.
- No tag, release, dispatch, deploy or C1 action.
- No GRAPH_BACKEND or GRAPH-ON change: P-1 and P-2 belong to MEM-GQ.
- Never a secret.

### SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-347.md`
- Every carrier reads 3.4.7.
- The protected diff is exactly the operator-approved lines.
- The notes cover every PR in `69862f2c..` the cut.
- The tests pass, shown in the PR body.
- The double build is reported.
- Only the WRITE PATHS change.

### PUBLISH
1. Make a scoped commit.
2. Run `begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr`. Base: main.
4. Repair CI at the root.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>`.

### OPERATOR DECISIONS (binding)
MEM1–MEM26. L-1 applies.
