# Lane MEM-REL-RECEIPT-348 — Memory v3.4.8 admission receipt

Brief-SHA256: 18c35aaa1c806057c200c9a7546f601cc68d670faf1c7d719a9c7ed4c16f8f6c (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-REL-RECEIPT-348

Brief-Kind: builder

# Lane MEM-REL-RECEIPT-348 — Memory v3.4.8 admission receipt (TIME-CRITICAL: merge-ready well before 03:00Z 2026-12-12)

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY).
Repository: Quantum-L9/l9-graphiti-memory (attach with push).
Operator authorization (2026-12-11, in the CTO session): qualified merges, releases and governed deployments within scope;
operator APPROVED the protected carriers P1–P4 (#324).

## Facts (verified by the CTO)

- Admitted source S = `493cd2903fc1567eb93fe136523cde82ffd19245` (squash of #322; tree `94e254f2d49155fc002de86ba85d015c3d85e3d8`).
  #322 carried #323 (CHANGELOG `## 3.4.8 - 2026-12-11`) and #324 (P1–P4 Dockerfile/.l9/deployment.yaml).
- `git log --first-parent v3.4.7..S`: #322, #321, #319, #320, #315, #317, #316, #314.
- Why it is time-critical: Core's nightly release runner (l9-repo-template release-schedule.yml, 05:23 UTC) tags and
  publishes this repo itself when main's version has no exact tag (l9-ci-core@56e9c493 tools/l9_release/plan.py:119).
  The CTO dispatches release.yml (which creates v3.4.8 at S) right after this receipt merges.

## SPEC

Mirror the 3.4.7 receipt exactly: `docs/receipts/l9-memory-release-3.4.7.md` and its lane
`docs/campaigns/memory-12-07-26/lanes/MEM-REL-RECEIPT-347.md`. Produce `docs/receipts/l9-memory-release-3.4.8.md` plus this
lane spec at `docs/campaigns/mem-conv-12-10/lanes/MEM-REL-RECEIPT-348.md` (brief verbatim + Brief-SHA256).
1. Two clean clones of S; locked env outside the tree
   (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`);
   `scripts/build_release_artifacts.sh` with `SOURCE_DATE_EPOCH=1784592000` in each; `cmp` both wheels and both sdists
   (must be identical); record wheel/sdist names + sha256, Python/zlib/build versions.
2. Run and record (all must PASS): `scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.8
   --admitted-commit <S>`; `... assets --dir <build>` for each build; `tools/assurance/verify_release_admission.py
   --admission-root . --artifact-dir <build> --version 3.4.8 --source-revision <S> --tag v3.4.8`.
3. Targeted tests at S as the 3.4.7 receipt lists (version/carrier/deployment-profile, release admission, receipt check,
   evidence/reproducibility, schema version) plus #319's tests (topology publication 1.1.0). With the receipt in tree:
   test_release_admission, test_release_receipt_check, test_release_version_consistency,
   test_remaining_proof_classification, test_product_release_governance. `scripts/preflight.sh` offline. Full suite: CI.
4. Receipt sections as 3.4.7: coordinates table, Why 3.4.8 (#319 topology plan 1.1.0 + typed fail-closed
   scope_observations; #321/#317 corpus refresh @ .github 8dfbd788; #315 release-runner onboarding; #320/#314/#316 records),
   How the digests were obtained, Integration evidence, Compatibility (schema/control-plane/admission policy versions as
   observed at S), What this record does not claim (no tag yet, nothing published, hosted runs 3.4.7, no production-composition
   or GRAPH-ON claim; note Core's runner and that release.yml must tag S before 05:23Z).
5. If any check fails or the convention needs a file outside WRITE PATHS, write CTO-BLOCKER with the exact output.

## WRITE PATHS

- `docs/receipts/l9-memory-release-3.4.8.md`
- `docs/campaigns/mem-conv-12-10/lanes/MEM-REL-RECEIPT-348.md`
- only if the 3.4.7 receipt PR (#316) also touched it: the same index/file it touched, nothing else.

## PUBLISH

Fresh worktree off origin/main. Scoped commits, `l4_local.py begin --contract-id MEM-REL-RECEIPT-348`, `authorize-release`,
then as a separate call `PR_REMEDIATE=0 make pr`. Drive green. Report `CTO-STATUS: ready-to-merge
Quantum-L9/l9-graphiti-memory#<n> <head>` with the wheel/sdist sha256, then `CTO-STATUS: idle`. Never merge, tag or dispatch.
<!-- brief:end -->
