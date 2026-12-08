# 3.4.6 version-carrier edits (for the release PR)

Campaign memory-12-07-26, lane MEM-REL-PREP. This file only lists the edits;
**none is applied here**. A partial bump fails the carrier tests, so every line
below changes in one commit, the way `e2784039` ("…; release 3.4.5") changed
3.4.4 to 3.4.5.

**How the list was found.** It is the set of lines `e2784039` changed
(`git show e2784039 -U0`), checked against
`git grep -n -E '3\.4\.5|3\\\.4\\\.5' origin/main` at `4013e932` (excluding
`docs/receipts/`, `docs/campaigns/` and `docs/adr/`). Line numbers are
`origin/main` `4013e932`. They are unchanged at `ce23acc6` (#288 touched no carrier
file: `git diff --quiet 4013e932 ce23acc6 -- <carrier paths>`).

## Protected (operator decision MEM18 — APPROVED pending)

| # | File:line | Before | After |
|---|---|---|---|
| P1 | `Dockerfile:9` | `#   version: 3.4.5` | `#   version: 3.4.6` |
| P2 | `Dockerfile:62` | `      org.opencontainers.image.version="3.4.5" \` | `      org.opencontainers.image.version="3.4.6" \` |
| P3 | `.l9/deployment.yaml:8` | `# version: 3.4.5` | `# version: 3.4.6` |
| P4 | `.l9/deployment.yaml:258` | `      - refs/tags/v3.4.5` | `      - refs/tags/v3.4.6` |

## Unprotected

| # | File:line | Before | After |
|---|---|---|---|
| U1 | `pyproject.toml:17` | `version = "3.4.5"` | `version = "3.4.6"` |
| U2 | `src/l9_graphite_memory/version.py:13` | `PACKAGE_VERSION = "3.4.5"` | `PACKAGE_VERSION = "3.4.6"` |
| U3 | `uv.lock:1045` (the `l9-graphite-memory` package entry) | `version = "3.4.5"` | `version = "3.4.6"` |
| U4 | `scripts/preflight.sh:34` | `… assert l9_graphite_memory.__version__ == "3.4.5"'` | `… assert l9_graphite_memory.__version__ == "3.4.6"'` |
| U5 | `tools/assurance/generate_validation_evidence.py:37` | `RELEASE: Final = "3.4.5"` | `RELEASE: Final = "3.4.6"` |
| U6 | `tools/assurance/generate_validation_evidence.py:279` | `        "v3.4.5 wheel present in the validated artifact set",` | `        "v3.4.6 wheel present in the validated artifact set",` |
| U7 | `tools/assurance/generate_validation_evidence.py:280` | `        r"l9_graphite_memory-3\.4\.5-py3-none-any\.whl",` | `        r"l9_graphite_memory-3\.4\.6-py3-none-any\.whl",` |
| U8 | `tools/assurance/generate_validation_evidence.py:289` | `        r"l9-graphite-memory==3\.4\.5",` | `        r"l9-graphite-memory==3\.4\.6",` |
| U9 | `tools/assurance/memory_five_actor_proof.py:65` | `EXPECTED_PACKAGE_VERSION = "3.4.5"` | `EXPECTED_PACKAGE_VERSION = "3.4.6"` |
| U10 | `release-work/remaining-proof-classification.json:3` | `  "release": "3.4.5",` | `  "release": "3.4.6",` |
| U11 | `release-work/remaining-proof-classification.json:4` | `  "scope": "package l9-graphite-memory 3.4.5 and its hosted carrier as profiled in .l9/deployment.yaml",` | the same line with `3.4.6` |
| U12 | `docs/REMAINING_PRODUCTION_PROOF.md:26` | `## 3.4.5 classification (2026-12-03)` | `## 3.4.6 classification (<cut date>)` |
| U13 | `docs/REMAINING_PRODUCTION_PROOF.md:28` | `… the package \`l9-graphite-memory\` 3.4.5 and its hosted carrier …` | `… 3.4.6 …` in that clause only (see note A) |
| U14 | `docs/REMAINING_PRODUCTION_PROOF.md:36` | `\| Item \| Scope \| 3.4.5 classification \| …` | `\| Item \| Scope \| 3.4.6 classification \| …` |
| U15 | `docs/REMAINING_PRODUCTION_PROOF.md:52` | `… admission receipt \`docs/receipts/l9-memory-release-3.4.5.md\` …` | `… \`docs/receipts/l9-memory-release-3.4.6.md\` …` |
| U16 | `docs/REMAINING_PRODUCTION_PROOF.md:56` | `… blocks admitting the 3.4.5 release. …` | `… blocks admitting the 3.4.6 release. …` |
| U17 | `tests/regression/test_remaining_proof_classification.py:67` | `    section = text.split("## 3.4.5 classification", 1)[1].split("\n## ", 1)[0]` | `    section = text.split("## 3.4.6 classification", 1)[1].split("\n## ", 1)[0]` |
| U18 | `CHANGE_SUMMARY.md:16` | the paragraph opening `` `3.4.5` is the corrective release of `3.4.4` and the first deployable 3.4.x. … `` | a new paragraph opening `` `3.4.6` … `` summarizing RELEASE_NOTES.md, inserted above it. The 3.4.5 paragraph stays, as `e2784039` kept the 3.4.4 one (see note B) |

Notes:
- **A.** Line 28 (from #276) also states "3.4.5 was deployed to production by
  l9-deploy run 47231333997 on 2026-12-04". That is a historical fact, not a
  carrier. Keep it, and change only the scope clause's version.
- **B.** `e2784039` replaced the opening paragraph and kept the previous one
  reworded ("`3.4.4` was intended as the corrective release …"). Do the same.
  3.4.6 is not a corrective release of a failed tag. It is the release that
  carries #274, #282 and #286 (RELEASE_NOTES.md).
- **New file, not a carrier edit.** `docs/receipts/l9-memory-release-3.4.6.md`,
  from `RECEIPT_DRAFT.md`, in the receipt commit that follows the carrier commit
  (the `12725fe5` pattern).

## Matched by the grep but not carriers (leave unchanged)

`e2784039` changed no line of these kind, and none feeds a carrier test:

| File:line | Why it stays |
|---|---|
| `docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md:8` | L9_META `version:` stamp of that document, not the package version. |
| `tests/unit/test_event_time_witnesses.py:8`, `tests/unit/test_projection_lifecycle_fidelity.py:8`, `tests/unit/test_readiness_offload.py:8`, `tests/unit/test_reuse_operation_result.py:8`, `tests/unit/test_transport_reference_time.py:8` | L9_META `version:` stamps of those test files. |
| `tests/unit/test_learning_loop_capture.py:87` | Prose citing the 3.4.5 receipt as historical evidence. |
| `tests/unit/test_authz_witnesses_269.py:8`, `:49` (from #288) | L9_META stamp, and a comment naming the grant the hosted subject held on 3.4.5. |
| `docs/receipts/l9-memory-release-3.4.5.md` (whole file) | The 3.4.5 admission record. It is never edited for a later release. |

## Tests that bind the carriers

Run after the edit (VERIFICATION_PLAN.md step 4):
`tests/regression/test_release_version_consistency.py`,
`tests/regression/test_remaining_proof_classification.py`,
`tests/regression/test_release_admission.py`,
`tests/regression/test_release_shell.py`,
`tests/regression/test_reproducible_release_artifacts.py`,
`tests/regression/test_product_release_governance.py`,
`tests/regression/test_l1_sto_f03_schema_version.py`,
`tests/unit/test_graph_on_carrier.py`.
