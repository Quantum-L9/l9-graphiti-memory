# Lane MEM-REL-PREP-349 — prepare the 3.4.9 release for approval

Brief-SHA256: 8ad26175dcac35029b1156ac4c4c5283f634de84a7d46499a948f421b340c542 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-REL-PREP-349 (master M-DIR-MEM-290 + M-ANS-MEM-292; operator: "If all memory fixes done prep the release for approval"). PREPARATION ONLY: no tag, no publish, no release.yml dispatch, no deploy, no migration, no receipt merge, no Dockerfile/.l9/deployment.yaml edit (protected; operator APPROVED needed), no ff.sh, no *_AUTHORIZED. Base: fresh worktree off origin/main b3212302ddddeed84d5931b4c08b21475f289bdb (FIXES-LANDED table complete).
1. Version bump to 3.4.9 following the #322 precedent exactly, for the NON-protected carriers only: src/l9_graphite_memory/version.py, pyproject.toml, uv.lock, release-work/remaining-proof-classification.json, docs/REMAINING_PRODUCTION_PROOF.md, CHANGE_SUMMARY.md, scripts/preflight.sh, tools/assurance/*, and the tests #322 touched (check each against `git show --stat 493cd290`). CHANGELOG: merge origin/agent/claude-code/MEM-ORG-NS-CHANGELOG (#347) into your branch (no rebase), then turn `## Unreleased` into `## 3.4.9 - <date>` listing #325, #328, #329, #330, #331, #332, #334, #335, #336, #337, #338, #339, #341, #344, #349.
2. Release notes: docs/campaigns/mem-conv-12-10/release-3.4.9/RELEASE_NOTES.md. What changes on deploy: hang bounds (fix the 3.4.8 MCP pool exhaustion, two incidents 2026-12-12), PG bounds and settings, trigram prefilter (inert until CREATE EXTENSION pg_trgm), release idempotency, startup lock bound. The ADR-111 BEHAVIOUR CHANGE: write_agent, write_governed, ingest and close require `repository`; reads filter-and-report refused namespaces; the `quantum-l9` org namespace is live once the grant values are applied. A compatibility and breaking-change section.
3. Protected carriers NOT edited: write docs/campaigns/mem-conv-12-10/release-3.4.9/CARRIER_EDITS.md listing the exact four line edits for operator APPROVED: Dockerfile:9 and :62 (3.4.8 → 3.4.9), .l9/deployment.yaml:8 (→ 3.4.9), .l9/deployment.yaml:258 (refs/tags/v3.4.8 → refs/tags/v3.4.9). The version-consistency test will fail ONLY on those four lines; state that in the PR; do not weaken the test.
4. Rehearsal at your PR head H, as the 3.4.8 receipt did: two clean clones of H, locked env outside the tree, scripts/build_release_artifacts.sh with SOURCE_DATE_EPOCH, cmp the wheels and sdists (must be identical), record names and sha256, run scripts/release_receipt_check.py assets --dir <build>, receipt --version 3.4.9 --admitted-commit H against a DRAFT receipt you write at docs/campaigns/mem-conv-12-10/release-3.4.9/DRAFT-RECEIPT.md (NOT under docs/receipts/; a receipt there would trigger release.yml on merge), and tools/assurance/verify_release_admission.py --version 3.4.9 --source-revision H --tag v3.4.9 where dry-run supported; record what refuses for lack of a tag as expected. All outputs in docs/campaigns/mem-conv-12-10/release-3.4.9/REHEARSAL.md.
5. Deploy, migration and rollback steps in docs/campaigns/mem-conv-12-10/release-3.4.9/DEPLOY.md, in this exact order: (1) operator restarts l9-graphiti-memory-app-1 (the MCP is currently hung); (2) drain the six B-332 pr-publish relay entries on 3.4.8; (3) CG#2059 CG-ORG-NS merged and activated in the governance SSOT; (4) APPROVED P1–P4 carriers PR; (5) merge the real receipt (triggers release.yml → publish → container); (6) l9-deploy deploy; (7) apply the ADR-111 grant values (ADR-111:140-182) in Infisical and redeploy; (8) verify: readyz version 3.4.9, connector memory.health < 5s, a write without repository refused, a write with repository admitted; (9) optional: migration dry run, then apply on operator instruction; (10) optional: pg_trgm. Rollback: redeploy the 3.4.8 image by digest through l9-deploy, revert the grants; legacy namespaces are untouched.
6. Publish with `PR_REMEDIATE=1 make pr`, drive CI green except the stated version-consistency lines, and report `ready-to-merge #<n> <head>` plus the wheel and sdist sha256s. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-REL-PREP-349.md.
<!-- brief:end -->

The brief above is the ASSIGN as relayed, with its line breaks normalized into
one numbered list; nothing is reworded.

## Decisions (builder)

- **Carriers.** Every unprotected file #322 (`493cd290`) touched is bumped the
  same way, line for line (`../release-3.4.9/CARRIER_EDITS.md`, U1–U18).
  `uv lock --check` passes after the `uv.lock` edit. No new carrier appeared
  since 3.4.8: `git grep` for `3.4.8` outside the receipts, campaigns, ADRs and
  CHANGELOG returns only P1–P4, the 3.4.8 `CHANGE_SUMMARY` paragraph (history)
  and test fixtures that pin the real 3.4.8 receipt.
- **CHANGELOG.** #347 (still open) is merged in, not rebased. Its `## Unreleased`
  becomes `## 3.4.9 - 2026-12-12`. The date is today's: unlike the 3.4.8 cut,
  the receipt follows this PR's merge the same day, and the runner dates a
  section by its tag. If the tag is cut on another day, the heading date moves
  with it. The section lists every PR in `v3.4.8..origin/main`, which adds #326
  and #340 (records) to the brief's list.
- **ADR-111 grant lines.** The brief cites `ADR-111:140-182`. At `b3212302` the
  `### Grants` section is lines 166–209, because #341 inserted the
  correction-record text above it. DEPLOY.md cites the section by name and the
  current lines.
- **Rehearsal head.** See REHEARSAL.md for which commit was built, and for the
  proof that the later docs-only commits do not change the artifacts.
