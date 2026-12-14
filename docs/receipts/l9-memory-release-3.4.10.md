<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.10.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.10
updated: 2026-12-14
/L9_META -->

# l9-graphite-memory 3.4.10 release admission

Admits package `3.4.10` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.10` |
| Admitted source | `e290e8c1e60cdd543b25392b1bc78af541858c65` |
| Admitted source tree | `d8e0120cd7b2efe076b1be6d483091c20298c217` |
| Merged pull requests | #360 (3.4.9 admission receipt), #361 (trigram index statements composed before execution; the corrective change), #362 (3.4.10 cut: version carriers, `CHANGELOG.md` `## 3.4.10`, and the operator-approved protected carriers P1–P4; the admitted source) and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.10-py3-none-any.whl` |
| Wheel sha256 | `158135f5688f0b3a7eea16c2973c39bc75f99931b586f3d8034c1f4290638fcb` |
| Sdist | `l9_graphite_memory-3.4.10.tar.gz` |
| Sdist sha256 | `dad98f730d6aef518ed1451b589d7404cd32b2f47b2969b3ee283b0d05a37d2a` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.10`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.10

3.4.10 is the corrective release of 3.4.9. `v3.4.9` (on `2e8f38ed`) stays as admitted and is published on PyPI and as a GitHub Release, but it has no image: its container release (run 49333759324) passed the exact-release admission and the carrier smoke test, then failed the release-class analysis on two `L9-PYTHON-SQL-STRING-FORMAT` findings at `src/l9_graphite_memory/adapters/postgres_store.py:889` and `:894` (#337). The image publish and the deploy request were skipped. A tag and its PyPI files are immutable, so the fix ships as 3.4.10.

`git log --first-parent v3.4.9..e290e8c1` is three commits:

- #360: the 3.4.9 admission receipt (record).
- #361: the two trigram `CREATE INDEX` statements are composed with `psycopg2.sql` before `tx.execute`, the store's compose-then-execute form. The statements sent to PostgreSQL are unchanged (`tests/unit/test_trigram_index_statements.py`; `tests/regression/test_mem_pretrigram.py` passed 12/12 against PostgreSQL 16).
- #362: the 3.4.10 cut, the admitted source. The protected carriers P1–P4 (`Dockerfile:9`, `Dockerfile:62`, `.l9/deployment.yaml:8`, `.l9/deployment.yaml:258`) were changed on the operator's APPROVED line, exactly those four lines.

Everything 3.4.9 carries (hang bounds #331, PostgreSQL bounds, the lexical pre-filter, ADR-111, release automation, the `record_reuse` schema) is unchanged in 3.4.10; see `CHANGELOG.md` `## 3.4.9`.

At the time of writing, `origin/main` is the admitted source. #362's head `fc1ff522` passed pull-request CI (`validate (3.12)`, `Analyze (central Core)`, CodeQL, Semgrep, pip-audit, gitleaks and the rest; the coverage-full, nightly, graph-live and full-capability-live jobs are skipped on pull requests).

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3, each in its own clean `git clone --no-local` checked out at `e290e8c1e60cdd543b25392b1bc78af541858c65` (tree `d8e0120cd7b2efe076b1be6d483091c20298c217`), each with its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). `git status --porcelain --untracked-files=all` was empty before and after each build. Both runs reported `reproducible-artifacts: PASS: artifact set is canonical` and produced the two digests above; `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run; `publish.yml` rebuilds with the same recipe and refuses any other digest.

The receipt checks below were run against this receipt and both builds' artifacts; each exited 0 with `PASS`:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.10 --admitted-commit e290e8c1e60cdd543b25392b1bc78af541858c65`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.10 --dir <build output>`, once for each build
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.10 --source-revision e290e8c1e60cdd543b25392b1bc78af541858c65 --tag v3.4.10`, once for each build

## Integration evidence

At the admitted source's tree, the version, carrier, release-admission and release-automation tests passed locally (232 passed). With the l9-ci-sdk Semgrep rulesets (`l9_ci/rulesets/semgrep/python` and `typescript`) over the whole tree, the only findings are 61 informational ones: no `L9-PYTHON-SQL-STRING-FORMAT` finding and nothing at warning or above. The full suite ran in CI on #362. The container carrier tests run in the release-container carrier smoke.

## Compatibility

`MEMORY_SCHEMA_VERSION` stays 2.2.0, the control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`. 3.4.10 behaves as 3.4.9, including the ADR-111 behaviour change: `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close` refuse a request without `repository`. The `quantum-l9` grant values in ADR-111 § Grants are operator data applied in the runtime secret store.

## What this record does not claim

- No `v3.4.10` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment admits the run.
- The hosted service runs 3.4.8. The deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- It does not claim that the release-class analysis of the container release passes (it runs on the tag), that the ADR-111 grant values are applied, the production-composition proof, or GRAPH-ON qualification.
