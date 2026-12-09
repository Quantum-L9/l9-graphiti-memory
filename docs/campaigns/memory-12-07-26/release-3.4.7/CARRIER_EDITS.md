# 3.4.7 version-carrier edits

Campaign memory-12-07-26, lane MEM-REL-347 (cut stage). This mirrors
`release-3.4.6/CARRIER_EDITS.md` and the 3.4.6 cut `69862f2c` (#292), which
changed these same lines from 3.4.5 to 3.4.6.

**How the list was found.** It is the set of lines `69862f2c` changed
(`git show 69862f2c -U0`), checked against
`git grep -n -E '3\.4\.6|3\\\.4\\\.6' -- . ':!docs/receipts' ':!docs/campaigns' ':!docs/adr'`
at `origin/main` `b3d8e1cb` (2026-12-08). Line numbers are at `b3d8e1cb`, and
none moved: `git diff --stat 69862f2c b3d8e1cb -- <every carrier file>` is
empty.

## Protected (operator line required in-session, L-1) — NOT applied

**2026-12-09:** Applied by #313 (merged 22:51:04Z) under the operator line "APPROVED: P1-P4 version carriers 3.4.6->3.4.7 on memory#306" (event `114f9693`). The text below is the cut-time record and is not rewritten.

| # | File:line | Before | After |
|---|---|---|---|
| P1 | `Dockerfile:9` | `#   version: 3.4.6` | `#   version: 3.4.7` |
| P2 | `Dockerfile:62` | `      org.opencontainers.image.version="3.4.6" \` | `      org.opencontainers.image.version="3.4.7" \` |
| P3 | `.l9/deployment.yaml:8` | `# version: 3.4.6` | `# version: 3.4.7` |
| P4 | `.l9/deployment.yaml:258` | `      - refs/tags/v3.4.6` | `      - refs/tags/v3.4.7` |

**Correction (2026-12-09, MEM-REL-347 remediation).** The cut stated that no
local test binds these four lines. That is wrong for P4: once U2 moves
`PACKAGE_VERSION` to 3.4.7,
`tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint`
requires `allowed_source_refs == ["refs/tags/v3.4.7"]`
(`tests/deployment/carrier/profile_contract.py:354`), and it fails on #306 in CI
(Analyze, validate 3.12) until P4 is applied. P1–P3 are comment and label lines
bound at tag time by the release workflow, as for 3.4.6. The P4 failure is the
expected consequence of the HOLD, not a defect: it clears only when the operator
line arrives and P1–P4 are applied.

## Unprotected — applied in this cut

| # | File:line | Before | After |
|---|---|---|---|
| U1 | `pyproject.toml:17` | `version = "3.4.6"` | `version = "3.4.7"` |
| U2 | `src/l9_graphite_memory/version.py:13` | `PACKAGE_VERSION = "3.4.6"` | `PACKAGE_VERSION = "3.4.7"` |
| U3 | `uv.lock:1045` (the `l9-graphite-memory` package entry; no re-lock) | `version = "3.4.6"` | `version = "3.4.7"` |
| U4 | `scripts/preflight.sh:34` | `… __version__ == "3.4.6"'` | `… __version__ == "3.4.7"'` |
| U5 | `tools/assurance/generate_validation_evidence.py:37` | `RELEASE: Final = "3.4.6"` | `RELEASE: Final = "3.4.7"` |
| U6 | `tools/assurance/generate_validation_evidence.py:280` | `        "v3.4.6 wheel present in the validated artifact set",` | `        "v3.4.7 wheel present in the validated artifact set",` |
| U7 | `tools/assurance/generate_validation_evidence.py:281` | `        r"l9_graphite_memory-3\.4\.6-py3-none-any\.whl",` | `        r"l9_graphite_memory-3\.4\.7-py3-none-any\.whl",` |
| U8 | `tools/assurance/generate_validation_evidence.py:290` | `        r"l9-graphite-memory==3\.4\.6",` | `        r"l9-graphite-memory==3\.4\.7",` |
| U9 | `tools/assurance/memory_five_actor_proof.py:65` | `EXPECTED_PACKAGE_VERSION = "3.4.6"` | `EXPECTED_PACKAGE_VERSION = "3.4.7"` |
| U10 | `release-work/remaining-proof-classification.json:3` | `  "release": "3.4.6",` | `  "release": "3.4.7",` |
| U11 | `release-work/remaining-proof-classification.json:4` | `  "scope": "package l9-graphite-memory 3.4.6 and its hosted carrier as profiled in .l9/deployment.yaml",` | the same line with `3.4.7` |
| U12 | `docs/REMAINING_PRODUCTION_PROOF.md:26` | `## 3.4.6 classification (2026-12-08)` | `## 3.4.7 classification (2026-12-08)` |
| U13 | `docs/REMAINING_PRODUCTION_PROOF.md:28` | `… the package \`l9-graphite-memory\` 3.4.6 and its hosted carrier …` | `… 3.4.7 …` in that clause only (note A) |
| U14 | `docs/REMAINING_PRODUCTION_PROOF.md:36` | `\| Item \| Scope \| 3.4.6 classification \| …` | `\| Item \| Scope \| 3.4.7 classification \| …` |
| U15 | `docs/REMAINING_PRODUCTION_PROOF.md:52` | `… \`docs/receipts/l9-memory-release-3.4.6.md\` …` | `… \`docs/receipts/l9-memory-release-3.4.7.md\` …` |
| U16 | `docs/REMAINING_PRODUCTION_PROOF.md:56` | `… blocks admitting the 3.4.6 release. …` | `… blocks admitting the 3.4.7 release. …` |
| U17 | `tests/regression/test_remaining_proof_classification.py:67` | `"## 3.4.6 classification"` | `"## 3.4.7 classification"` (section key only) |
| U18 | `CHANGE_SUMMARY.md:16` | — | a new `3.4.7` paragraph inserted above the `3.4.6` one, which stays unchanged (note B) |

Notes:
- **A.** Line 28 also records the 3.4.5 production deployment (l9-deploy run
  47231333997). That is a historical fact, not a carrier; only the scope clause
  changes, as in #292.
- **B.** #292 inserted the 3.4.6 paragraph and kept the 3.4.5 one; this cut
  does the same.
- **Receipt.** `docs/receipts/l9-memory-release-3.4.7.md` is not written here.
  It follows as lane MEM-REL-347-RECEIPT, at this PR's merge commit.

## Matched by the grep but not carriers (leave unchanged)

| File:line | Why it stays |
|---|---|
| `tests/unit/test_row_read_isolation.py:8`, `tests/unit/test_v1_reader_shape.py:8`, `tools/assurance/reuse_value_report.py:9` | L9_META `version:` stamps of those files (added by #294, #296, #297), not the package version. |
| `CHANGE_SUMMARY.md:18` | The 3.4.6 paragraph, kept as history (note B). |
| `docs/receipts/l9-memory-release-3.4.6.md` (whole file) | The 3.4.6 admission record. It is never edited for a later release. |

## Tests that bind the carriers

`tests/regression/test_release_version_consistency.py`,
`tests/regression/test_remaining_proof_classification.py`,
`tests/regression/test_release_admission.py`,
`tests/regression/test_release_shell.py`,
`tests/regression/test_reproducible_release_artifacts.py`,
`tests/regression/test_product_release_governance.py`,
`tests/regression/test_l1_sto_f03_schema_version.py`,
`tests/unit/test_graph_on_carrier.py`,
and `tests/deployment/carrier/test_release_workflow.py`.
