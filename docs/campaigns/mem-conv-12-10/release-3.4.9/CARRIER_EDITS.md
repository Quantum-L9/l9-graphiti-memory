# 3.4.9 version-carrier edits

Campaign mem-conv-12-10, lane MEM-REL-PREP-349 (`../lanes/MEM-REL-PREP-349.md`). This mirrors the 3.4.8 cut (#322,
`../release-3.4.8/CARRIER_EDITS.md`), which changed these same lines from 3.4.7 to 3.4.8.

**How the list was found.** It is the 3.4.8 list, checked against `git show --stat 493cd290` (#322) and against a
`git grep -n '3\.4\.8'` of every tracked file outside `docs/receipts`, `docs/campaigns`, `docs/adr`, `CHANGELOG.md` and
`uv.lock` at `origin/main` `b3212302` (2026-12-12). After U1–U18 below, that grep returns only P1–P4, plus two kinds of
line that are not carriers: the 3.4.8 paragraph of `CHANGE_SUMMARY.md` (history, kept), and test fixtures that pin
the real 3.4.8 receipt (`tests/deployment/release_automation/test_release_automation_workflow.py`; a comment in
`tests/unit/test_org_namespace.py`). Line numbers are at `b3212302`.

## Protected (operator APPROVED required, rule 93) — APPLIED on operator approval

**Approval.** The operator typed this in the builder session on 2026-12-12:

> Docker edits approved: Dockerfile:9,62 and .l9/deployment.yaml:8,258 to 3.4.9

- **Earlier approval (2026-12-12T11:22:30Z).** The operator approved the same four lines in the master session ("Docker
  edits approved", event `db3a54d0`), relayed by master M-ANS-MEM-294.
- **Why it was not used.** This session's permission layer refused the edit on a relayed approval. The master's own
  attempt to push a P1–P4 branch was also refused (M-ANS-MEM-300).
- **What was applied.** The four lines were applied as single-line edits (`sed` on the exact line numbers), and
  `git diff` shows only these four lines changed.

The table keeps its original wording, which records the lines as they were before approval.

| # | File:line | Before | After |
|---|---|---|---|
| P1 | `Dockerfile:9` | `#   version: 3.4.8` | `#   version: 3.4.9` |
| P2 | `Dockerfile:62` | `      org.opencontainers.image.version="3.4.8" \` | `      org.opencontainers.image.version="3.4.9" \` |
| P3 | `.l9/deployment.yaml:8` | `# version: 3.4.8` | `# version: 3.4.9` |
| P4 | `.l9/deployment.yaml:258` | `      - refs/tags/v3.4.8` | `      - refs/tags/v3.4.9` |

Operator line to approve, in the form #324 used:

```
APPROVED: P1-P4 version carriers 3.4.8->3.4.9 on memory#<this PR>
```

**The test that was red before the approval.** Once U2 moves `PACKAGE_VERSION` to 3.4.9,
`tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint`
requires `allowed_source_refs == ["refs/tags/v3.4.9"]` (`tests/deployment/carrier/profile_contract.py`). It fails on
this PR, locally and in CI: `only the release tag v3.4.9 may deploy`. That is P4, the same expected consequence of the
hold as on #322 and #306. No other test fails; the test is not weakened. It clears when P1–P4 are applied (as #324 did
for 3.4.8). P1–P3 are comment and label lines that the release workflow binds at tag time.

## Unprotected — applied in this PR

| # | File:line | Before | After |
|---|---|---|---|
| U1 | `pyproject.toml:17` | `version = "3.4.8"` | `version = "3.4.9"` |
| U2 | `src/l9_graphite_memory/version.py:13` | `PACKAGE_VERSION = "3.4.8"` | `PACKAGE_VERSION = "3.4.9"` |
| U3 | `uv.lock` (the `l9-graphite-memory` package entry) | `version = "3.4.8"` | `version = "3.4.9"`; `uv lock --check` passes (the only line that changes) |
| U4 | `scripts/preflight.sh:34` | `… __version__ == "3.4.8"'` | `… __version__ == "3.4.9"'` |
| U5 | `tools/assurance/generate_validation_evidence.py:37` | `RELEASE: Final = "3.4.8"` | `RELEASE: Final = "3.4.9"` |
| U6 | `tools/assurance/generate_validation_evidence.py:283` | `"v3.4.8 wheel present in the validated artifact set",` | `"v3.4.9 wheel present …",` |
| U7 | `tools/assurance/generate_validation_evidence.py:284` | `r"l9_graphite_memory-3\.4\.8-py3-none-any\.whl",` | `r"l9_graphite_memory-3\.4\.9-py3-none-any\.whl",` |
| U8 | `tools/assurance/generate_validation_evidence.py:293` | `r"l9-graphite-memory==3\.4\.8",` | `r"l9-graphite-memory==3\.4\.9",` |
| U9 | `tools/assurance/memory_five_actor_proof.py:65` | `EXPECTED_PACKAGE_VERSION = "3.4.8"` | `EXPECTED_PACKAGE_VERSION = "3.4.9"` |
| U10 | `release-work/remaining-proof-classification.json:3` | `"release": "3.4.8",` | `"release": "3.4.9",` |
| U11 | `release-work/remaining-proof-classification.json:4` | `"scope": "package l9-graphite-memory 3.4.8 and …"` | the same line with `3.4.9` |
| U12 | `docs/REMAINING_PRODUCTION_PROOF.md:26` | `## 3.4.8 classification (2026-12-08)` | `## 3.4.9 classification (2026-12-08)` (date kept, as in #322) |
| U13 | `docs/REMAINING_PRODUCTION_PROOF.md:28` | `… the package \`l9-graphite-memory\` 3.4.8 and its hosted carrier …` | `… 3.4.9 …` in that clause only |
| U14 | `docs/REMAINING_PRODUCTION_PROOF.md:36` | `\| Item \| Scope \| 3.4.8 classification \| …` | `… 3.4.9 classification …` |
| U15 | `docs/REMAINING_PRODUCTION_PROOF.md:52` | `… docs/receipts/l9-memory-release-3.4.8.md …` | `… docs/receipts/l9-memory-release-3.4.9.md …` |
| U16 | `docs/REMAINING_PRODUCTION_PROOF.md:56` | `… blocks admitting the 3.4.8 release. …` | `… blocks admitting the 3.4.9 release. …` |
| U17 | `tests/regression/test_remaining_proof_classification.py:67` | `"## 3.4.8 classification"` | `"## 3.4.9 classification"` (section key only) |
| U18 | `CHANGE_SUMMARY.md:16` | — | a new `3.4.9` paragraph above the `3.4.8` one, which stays unchanged |
| R1 | `CHANGELOG.md` | `## Unreleased` (with #347 merged in) | `## 3.4.9 - 2026-12-12`, listing every PR in `v3.4.8..origin/main` |

## Receipt

`docs/receipts/l9-memory-release-3.4.9.md` is not written here: a file there triggers `release.yml` when merged
(#329). The draft is `DRAFT-RECEIPT.md` in this directory; the real receipt names the merge commit that carries P1–P4.
