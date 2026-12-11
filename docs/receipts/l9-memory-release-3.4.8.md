<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.8.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.8
updated: 2026-12-11
/L9_META -->

# l9-graphite-memory 3.4.8 release admission

Admits package `3.4.8` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.8` |
| Admitted source | `493cd2903fc1567eb93fe136523cde82ffd19245` |
| Admitted source tree | `94e254f2d49155fc002de86ba85d015c3d85e3d8` |
| Merged pull requests | #319 (correction), #317 and #321 (packaged repository corpus), #315 (release-runner onboarding), #314, #316 and #320 (campaign and release records), #322 (3.4.8 cut: version carriers, release notes and `CHANGELOG.md` `## 3.4.8 - 2026-12-11` from #323, plus the protected carriers from #324; the admitted source) and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.8-py3-none-any.whl` |
| Wheel sha256 | `139069165c0f0065f9e4a9dac74e78c1e111d576110865838ba03d6b209c5c1d` |
| Sdist | `l9_graphite_memory-3.4.8.tar.gz` |
| Sdist sha256 | `47fa81f9387d3ebe41f8ee55293fe91a20ebada4a7fbf7f5bd76be8259ff9c3d` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.8`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.8

`v3.4.7` (on `f7e3df4f`) stays as admitted, and the hosted service runs 3.4.7. 3.4.8 carries one ingestion correction and a refreshed packaged repository corpus. Every pull request in `v3.4.7..493cd290` (`git log --first-parent`, 8 commits) is classified in [`docs/campaigns/mem-conv-12-10/release-3.4.8/RELEASE_NOTES.md`](../campaigns/mem-conv-12-10/release-3.4.8/RELEASE_NOTES.md). The exception is #322, the cut itself.

- #319: topology publication plan `1.1.0` (Topology v4.1.0) is accepted. `SUPPORTED_PLAN_VERSIONS` becomes `("1.0.0", "1.1.0")`. `scope_observations` is modelled as typed data. Memory does not consume it, so it is refused fail-closed. A plan with a non-empty `scope_observations` is refused at parse, preflight and apply with `scope_observations_unconsumed`. A `1.0.0` plan that carries the field is also refused. Unknown versions are refused as before, and the integrity and identity v3 paths are unchanged.
- #317 and #321: the packaged repository corpus was re-projected from `Quantum-L9/.github`. 3.4.8 ships the projection at `8dfbd788`, the `.github` revision this campaign binds. This changes which repositories are addressable namespaces. A registration is an address and grants nothing (ADR-006, ADR-083).
- #315: onboarding to Core's release runner. This adds `.l9/release.json` and the backfilled `CHANGELOG.md`. Nothing in `src/` changes.
- #314, #316 and #320 are records: the MEM-269-APPLY report, the 3.4.7 admission receipt, and the mem-conv-12-10 CTO path grant. They are docs only.

The admitted source is the squash merge of #322. That merge changed the version carriers, the release notes and `CHANGELOG.md` (the `## 3.4.8 - 2026-12-11` section from #323). Through #324, approved by the operator, it also changed the protected carriers in `Dockerfile` and `.l9/deployment.yaml`. At the time of writing, `origin/main` is the admitted source, so the admitted source's `.github/workflows` files equal the default branch's.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.5.0 (the version locked in `uv.lock` at the admitted source). Each run used its own clean clone of `493cd2903fc1567eb93fe136523cde82ffd19245` (tree `94e254f2d49155fc002de86ba85d015c3d85e3d8`). `git status --porcelain --untracked-files=all` was empty before the environment sync, after it, and after the build. Each run also used its own locked environment, kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). Both runs produced the two digests above, and the canonical-set check reported `PASS: artifact set is canonical` both times. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. Every earlier 3.x receipt uses this epoch, and the default `scripts/release_receipt_check.py` falls back to it.

Receipt checks were run locally against this receipt and both builds' artifacts. `release.yml` and `publish.yml` run the same checks. All exited 0 with `PASS`:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.8 --admitted-commit 493cd2903fc1567eb93fe136523cde82ffd19245`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.8 --dir <build output>`, once for each of the two builds
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.8 --source-revision 493cd2903fc1567eb93fe136523cde82ffd19245 --tag v3.4.8`, once for each of the two builds

## Integration evidence

Targeted tests were run locally at the admitted source, in the locked environment (`uv sync --frozen --extra dev --extra server --extra postgres --extra active --extra zep`, Python 3.13.18). Result: 435 passed, 2 skipped. Both skips are PostgreSQL-gated (`L9_MEMORY_TEST_POSTGRES_DSN` unset). The runs covered:

- the version, carrier and deployment-profile tests (`tests/deployment/carrier/test_deployment_profile.py`, `test_release_workflow.py`, `tests/regression/test_release_version_consistency.py`, `tests/unit/test_graph_on_carrier.py`);
- release admission (`tests/regression/test_release_admission.py`, `tests/unit/test_release_receipt_check.py`, `tests/regression/test_product_release_governance.py`);
- release evidence and reproducibility (`test_validation_evidence_v001.py`, `test_reproducible_release_artifacts.py`, `test_release_shell.py`, `test_remaining_proof_classification.py`, `test_assurance_tools.py`);
- schema version (`test_l1_sto_f03_schema_version.py`);
- topology publication, including #319's tests (`tests/unit/topology_publication/`, among them `test_scope_observations.py`, plus `tests/integration/test_topology_publication_e2e.py`, `test_topology_publication_e2e_v2.py` and `test_topology_publication_e2e_v41.py`).

With this receipt in the tree, `test_release_admission.py`, `test_release_receipt_check.py`, `test_release_version_consistency.py`, `test_remaining_proof_classification.py` and `test_product_release_governance.py` pass (117 passed). No file under `tests/`, `tools/` or `scripts/` names `l9-memory-release-3.4.7`.

`scripts/preflight.sh` passed 25 of 25 gates offline at the admitted source, and the tree stayed clean. The container carrier tests need a built image, so they run in the release-container carrier smoke. The full suite runs in CI on the pull request. GRAPH-ON live qualification for 3.4.8 is not claimed.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 (`src/l9_graphite_memory/version.py` at the admitted source). `tests/regression/test_l1_sto_f03_schema_version.py` passes there. The control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`. Topology ingestion now accepts plan version `1.1.0` in addition to `1.0.0`. A plan that carries `scope_observations` Memory would have to consume is refused rather than partially applied (see *Why 3.4.8*).

## What this record does not claim

- No `v3.4.8` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after three conditions hold: this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- Since #315, Core's nightly release runner (l9-repo-template `release-schedule.yml`, 05:23 UTC) tags and publishes this repository itself when the version on `main` has no exact tag. `release.yml` must therefore create `v3.4.8` on the admitted source before 05:23Z. This record does not claim that it has.
- The hosted service runs 3.4.7. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- It does not claim GRAPH-ON qualification.
