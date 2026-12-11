# 3.4.8 version-carrier edits

Campaign mem-conv-12-10, lane MEM-REL-348 (cut stage). This mirrors
`docs/campaigns/memory-12-07-26/release-3.4.7/CARRIER_EDITS.md` and the 3.4.7 cut (#306), which changed these same
lines from 3.4.6 to 3.4.7.

**How the list was found.** It is the 3.4.7 list, checked against
`git grep -n -E '3\.4\.7|3\\\.4\\\.7' -- . ':!docs/receipts' ':!docs/campaigns' ':!docs/adr'` at `origin/main`
`0eb303ff` (2026-12-11). The grep returns exactly the 3.4.7 list's lines plus `CHANGE_SUMMARY.md:16` (the 3.4.7
paragraph, kept as history). It returns no `L9_META` stamp lines this time, and `CHANGELOG.md`, which #315 added
after the 3.4.7 cut, is filtered out of the grep and handled in R1. Line numbers are at `0eb303ff`.

## Protected (operator line required, rule 93) — NOT applied

| # | File:line | Before | After |
|---|---|---|---|
| P1 | `Dockerfile:9` | `#   version: 3.4.7` | `#   version: 3.4.8` |
| P2 | `Dockerfile:62` | `      org.opencontainers.image.version="3.4.7" \` | `      org.opencontainers.image.version="3.4.8" \` |
| P3 | `.l9/deployment.yaml:8` | `# version: 3.4.7` | `# version: 3.4.8` |
| P4 | `.l9/deployment.yaml:258` | `      - refs/tags/v3.4.7` | `      - refs/tags/v3.4.8` |

P4 is test-bound. Once U2 moves `PACKAGE_VERSION` to 3.4.8,
`tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint`
requires `allowed_source_refs == ["refs/tags/v3.4.8"]` (`tests/deployment/carrier/profile_contract.py:354`). It fails
on this cut, locally: `only the release tag v3.4.8 may deploy`. That is the same expected consequence of the hold as on
#306. It clears when the operator's line arrives and P1–P4 are applied (as #313 did for 3.4.7). P1–P3 are comment and
label lines that the release workflow binds at tag time.

## Unprotected — applied in this cut

| # | File:line | Before | After |
|---|---|---|---|
| U1 | `pyproject.toml:17` | `version = "3.4.7"` | `version = "3.4.8"` |
| U2 | `src/l9_graphite_memory/version.py:13` | `PACKAGE_VERSION = "3.4.7"` | `PACKAGE_VERSION = "3.4.8"` |
| U3 | `uv.lock:1045` (the `l9-graphite-memory` package entry) | `version = "3.4.7"` | `version = "3.4.8"`, written by `uv lock` (uv 0.11.32: "Updated l9-graphite-memory v3.4.7 -> v3.4.8"; that is the only line it changed) |
| U4 | `scripts/preflight.sh:34` | `… __version__ == "3.4.7"'` | `… __version__ == "3.4.8"'` |
| U5 | `tools/assurance/generate_validation_evidence.py:37` | `RELEASE: Final = "3.4.7"` | `RELEASE: Final = "3.4.8"` |
| U6 | `tools/assurance/generate_validation_evidence.py:280` | `        "v3.4.7 wheel present in the validated artifact set",` | `        "v3.4.8 wheel present in the validated artifact set",` |
| U7 | `tools/assurance/generate_validation_evidence.py:281` | `        r"l9_graphite_memory-3\.4\.7-py3-none-any\.whl",` | `        r"l9_graphite_memory-3\.4\.8-py3-none-any\.whl",` |
| U8 | `tools/assurance/generate_validation_evidence.py:290` | `        r"l9-graphite-memory==3\.4\.7",` | `        r"l9-graphite-memory==3\.4\.8",` |
| U9 | `tools/assurance/memory_five_actor_proof.py:65` | `EXPECTED_PACKAGE_VERSION = "3.4.7"` | `EXPECTED_PACKAGE_VERSION = "3.4.8"` |
| U10 | `release-work/remaining-proof-classification.json:3` | `  "release": "3.4.7",` | `  "release": "3.4.8",` |
| U11 | `release-work/remaining-proof-classification.json:4` | `  "scope": "package l9-graphite-memory 3.4.7 and its hosted carrier as profiled in .l9/deployment.yaml",` | the same line with `3.4.8` |
| U12 | `docs/REMAINING_PRODUCTION_PROOF.md:26` | `## 3.4.7 classification (2026-12-08)` | `## 3.4.8 classification (2026-12-08)` (the date is kept, as in #306) |
| U13 | `docs/REMAINING_PRODUCTION_PROOF.md:28` | `… the package \`l9-graphite-memory\` 3.4.7 and its hosted carrier …` | `… 3.4.8 …` in that clause only (note A) |
| U14 | `docs/REMAINING_PRODUCTION_PROOF.md:36` | `\| Item \| Scope \| 3.4.7 classification \| …` | `\| Item \| Scope \| 3.4.8 classification \| …` |
| U15 | `docs/REMAINING_PRODUCTION_PROOF.md:52` | `… \`docs/receipts/l9-memory-release-3.4.7.md\` …` | `… \`docs/receipts/l9-memory-release-3.4.8.md\` …` |
| U16 | `docs/REMAINING_PRODUCTION_PROOF.md:56` | `… blocks admitting the 3.4.7 release. …` | `… blocks admitting the 3.4.8 release. …` |
| U17 | `tests/regression/test_remaining_proof_classification.py:67` | `"## 3.4.7 classification"` | `"## 3.4.8 classification"` (section key only) |
| U18 | `CHANGE_SUMMARY.md:16` | — | a new `3.4.8` paragraph inserted above the `3.4.7` one, which stays unchanged (note B) |

## Release-time (not applied in this cut)

| # | File | Edit | Why it waits |
|---|---|---|---|
| R1 | `CHANGELOG.md` (above `## 3.4.7 - 2026-12-10`) | insert `## 3.4.8 - YYYY-MM-DD` with bullets for #319, #317 and #321 | #315 made `CHANGELOG.md` the runner's changelog (`.l9/release.json`). Core's engine refuses a release without a dated section for the version (`tools/l9_release/identity.py:25-30,114-141` at the pinned Core `e878e94b`), and #315 dates each section by its annotated tag's `creatordate:short`. That date is not known at the cut. Writing a guess would make this merge release-ready by the runner's own test, which crosses the hold. It is added with the receipt, or at the operator's release step, once the date is decided. |

Notes:
- **A.** Line 28 also records the 3.4.5 production deployment and the 3.4.x history. That is historical fact, not a
  carrier, so only the scope clause changes (as in #292 and #306). Line 52's text "the 3.4.1 admission receipt" is an
  older wording slip, not a carrier. It is left as in #306; only the receipt path moves.
- **B.** #306 inserted the 3.4.7 paragraph and kept the 3.4.6 one. This cut does the same.
- **Receipt.** `docs/receipts/l9-memory-release-3.4.8.md` is not written here. It follows at this PR's merge commit.

## Tests that bind the carriers

The same set as 3.4.7: `tests/regression/test_release_version_consistency.py`,
`tests/regression/test_remaining_proof_classification.py`, `tests/regression/test_release_admission.py`,
`tests/regression/test_release_shell.py`, `tests/regression/test_reproducible_release_artifacts.py`,
`tests/regression/test_product_release_governance.py`, `tests/regression/test_l1_sto_f03_schema_version.py`,
`tests/unit/test_graph_on_carrier.py`, `tests/deployment/carrier/test_release_workflow.py`, plus
`tests/deployment/carrier/test_deployment_profile.py` (P4).

Local run at the cut (Python 3.12.13, `uv sync --frozen` with CI's extras): **205 passed, 2 skipped (no PostgreSQL DSN),
1 failed**. The one failure is P4 above. `scripts/preflight.sh`: **25 gates passed**.
