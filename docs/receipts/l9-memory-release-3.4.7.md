<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.7.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.7
updated: 2026-12-10
/L9_META -->

# l9-graphite-memory 3.4.7 release admission

Admits package `3.4.7` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.7` |
| Admitted source | `f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347` |
| Admitted source tree | `fc3c8b3c5f68ee83548bcce11be4fba104f3830d` |
| Merged pull requests | #291, #294, #296, #298, #304 and #309 (corrections), #297 (tooling), #303 (tests), #293, #301 and #312 (release and campaign records, product declaration), #306 (3.4.7 cut: version carriers and release notes, with the protected carriers from #313; the admitted source) and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.7-py3-none-any.whl` |
| Wheel sha256 | `411a7769a22c269817d04cbe0c47e602f17d4a9019d7cb00b0029fa5bc22c5b1` |
| Sdist | `l9_graphite_memory-3.4.7.tar.gz` |
| Sdist sha256 | `823baae28f93d1787be58221e1a2dd285306e0a81e9b74ecb95ccf856161000b` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.7`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.7

`v3.4.6` (on `69862f2c`) stays as admitted; the hosted service runs 3.4.5. 3.4.7 carries six read-path corrections merged since 3.4.6. Every pull request in `69862f2c..f7e3df4f` (`git log --first-parent`, 12 commits) is classified in [`docs/campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md`](../campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md).

- #291: legacy upcasters are deterministic. No upcaster reads the clock or a random source; a legacy row with neither event nor persisted time is refused on read with `UnsupportedSchemaVersion`.
- #294: flat v1 rows read through `v1_to_v2`, with the mapped keys kept in `metadata.legacy_payload`.
- #296: a row the schema registry refuses no longer fails its namespace read. `memory.list` and search report `PARTIAL`, and hydrate adds a warning.
- #298, amended by #309: a truncated candidate window that found nothing is `PARTIAL`, not an empty `COMPLETE`. `SearchReceipt.candidate_window_truncated` widens from `bool` to `bool | None`, and is `None` only when the store read failed. This is an interface change for readers that expect `bool`.
- #304: `memory.list` cursors advance past refused rows.

The admitted source is the squash merge of #306, which changed version carriers, the 3.4.7 `CHANGE_SUMMARY.md` paragraph, the release notes and, through #313 under the operator's line (event `114f9693`), the protected carriers in `Dockerfile` and `.l9/deployment.yaml`. `main` moved past it only by #314 (two documentation files under `docs/campaigns/memory-fr01/`): `git diff --stat f7e3df4f origin/main -- .github/workflows scripts tools` is empty, so the admitted source's `.github/workflows` files equal the default branch's.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.5.0 (the version locked in `uv.lock` at the admitted source). Each run used its own clean clone of `f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347` (tree `fc3c8b3c5f68ee83548bcce11be4fba104f3830d`), with `git status --porcelain --untracked-files=all` empty, and its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. The epoch is the one every earlier 3.x receipt uses, and the default `scripts/release_receipt_check.py` falls back to.

Receipt checks were run locally against this receipt and both builds' artifacts. These are the checks `release.yml` and `publish.yml` run. All exited 0 with `PASS`:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.7 --admitted-commit f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.7 --dir <build output>`, once for each of the two builds
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.7 --source-revision f7e3df4fdf0b1b02b550d07cfec3fa0eac9b0347 --tag v3.4.7`

## Integration evidence

Targeted local runs at the admitted source, in the locked environment (`uv sync --frozen --extra dev --extra server --extra postgres --extra active --extra zep`, Python 3.13.18): 406 passed, 26 skipped (all PostgreSQL-gated: `L9_MEMORY_TEST_POSTGRES_DSN` unset). They covered:

- the version, carrier and deployment-profile tests (`tests/deployment/carrier/test_deployment_profile.py`, `test_release_workflow.py`, `tests/regression/test_release_version_consistency.py`, `tests/unit/test_graph_on_carrier.py`);
- release admission (`tests/regression/test_release_admission.py`, `tests/unit/test_release_receipt_check.py`, `tests/regression/test_product_release_governance.py`);
- release evidence and reproducibility (`test_validation_evidence_v001.py`, `test_reproducible_release_artifacts.py`, `test_release_shell.py`, `test_remaining_proof_classification.py`, `test_assurance_tools.py`);
- schema version (`test_l1_sto_f03_schema_version.py`);
- the 3.4.7 correction tests changed by #291, #294, #296, #298, #304 and #309 (`test_legacy_upcast_determinism.py`, `test_event_time_witnesses.py`, `test_v1_reader_shape.py`, `test_row_read_isolation.py`, `test_mem_i9_truncated_window.py`, `test_l1_sto_f01_search_window.py`, `test_list_cursor_refused_rows.py`).

With this receipt in the tree, `test_release_admission.py`, `test_release_receipt_check.py`, `test_release_version_consistency.py`, `test_remaining_proof_classification.py` and `test_product_release_governance.py` pass (117 passed). No file under `tests/`, `tools/` or `scripts/` names `l9-memory-release-3.4.6`.

`scripts/preflight.sh` passed 25 of 25 gates offline at the admitted source, and the tree stayed clean. The container carrier tests need a built image and run in the release-container carrier smoke. The full suite runs in CI on the pull request. GRAPH-ON live qualification for 3.4.7 is not claimed.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0. `SearchReceipt.candidate_window_truncated` widens from `bool` (default `False`) to `bool | None` (default `None`), and a search that found nothing in a truncated window changes from `COMPLETE` to `PARTIAL` (see *Why 3.4.7*); `tests/regression/test_l1_sto_f03_schema_version.py` passes at the admitted source. The control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.7` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service runs 3.4.5. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- It does not claim GRAPH-ON qualification (#303 is offline phase 1 only; P-1 and P-2 belong to lane MEM-GQ).
- The hosted grant derivation for #269 was written to the secret store on 2026-12-09 (#314); it takes effect only on a redeploy, which this record does not claim.
