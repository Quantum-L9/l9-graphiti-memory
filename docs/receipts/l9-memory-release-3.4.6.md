<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.6.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.6
updated: 2026-12-08
/L9_META -->

# l9-graphite-memory 3.4.6 release admission

Admits package `3.4.6` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.6` |
| Admitted source | `69862f2c40b4a29877d805a634173545bec38ea0` |
| Admitted source tree | `307c8e7992f1dcbb2926803b5e2d27f83e5c556a` |
| Merged pull requests | #274, #282 and #286 (corrections), #290 (additive feature), #276, #278–#281, #283–#285, #287 and #288 (docs, test witnesses, formatting), #270–#273 (CI dependency updates), #262, #268, #275 and #277 (corpus projection), #289 (release preparation), #292 (3.4.6 version carriers, the admitted source) and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.6-py3-none-any.whl` |
| Wheel sha256 | `61c8e8a49ef7c960510069dd921c9c97f560a5d25246e2b71e3209c0d7a38039` |
| Sdist | `l9_graphite_memory-3.4.6.tar.gz` |
| Sdist sha256 | `fc66132fe50d4025f11ee12e548dc44e90513589b5eaf9ca2e7d279ec1c007c9` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.6`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.6

`v3.4.5` (on `e2784039`) and its PyPI and GitHub Release artifacts stay as published, and 3.4.5 is the deployed release. 3.4.6 carries three corrections and one additive feature merged since then. Every pull request in `v3.4.5..69862f2c` is classified in `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`.

- #282: the Graphiti projection forwards a record's `temporal.valid_from` to `add_memory` as a timezone-aware `reference_time`, so graph episodes are dated by event time. A naive time is refused, and no default is synthesized.
- #274 and #286: `memory.record_reuse` reports a reuse that admission quarantined as `quarantined` (a new `MemoryReuseStatus` value), not `recorded`. It maps write statuses by allowlist, so an unknown status is `rejected`. Its `tools/call` result carries `isError: true` when the reuse is quarantined or rejected, an interface change for callers that read every non-error result as success.
- #290 (ADR-110, Proposed): `MemoryReuseEvent` gains five optional evidence-reference fields, stored verbatim under one `attribution` metadata key. A supplied benefit is stored as `benefit_ref_unverified`. Existing callers are unaffected.

The admitted source is the merge commit of #292, which changed only version carriers, the 3.4.6 `CHANGE_SUMMARY.md` paragraph and the release notes. It was `main`'s head when this receipt was written, so the admitted source's `.github/workflows` files equal the default branch's.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0. Each run used its own clean clone of `69862f2c40b4a29877d805a634173545bec38ea0` (tree `307c8e7992f1dcbb2926803b5e2d27f83e5c556a`), with `git status --porcelain --untracked-files=all` empty. Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. The epoch is the one every earlier 3.x receipt uses.

Receipt checks were run locally against this receipt and both builds' artifacts. These are the checks `release.yml` and `publish.yml` run. All exited 0 with `PASS`:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.6 --admitted-commit 69862f2c40b4a29877d805a634173545bec38ea0`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.6 --dir <build output>`, once for each of the two builds
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.6 --source-revision 69862f2c40b4a29877d805a634173545bec38ea0 --tag v3.4.6`

## Integration evidence

Targeted local runs at the admitted source, in the locked environment (`uv sync --frozen --extra dev --extra server --extra postgres --extra active --extra zep`, Python 3.13.18): 419 passed, 2 skipped (PostgreSQL-gated). They covered:

- the version, carrier and deployment-profile tests (`tests/deployment/carrier/test_deployment_profile.py`, `test_release_workflow.py`, `tests/regression/test_release_version_consistency.py`, `tests/unit/test_graph_on_carrier.py`);
- release admission (`tests/regression/test_release_admission.py`, `tests/unit/test_release_receipt_check.py`);
- release evidence and reproducibility (`test_validation_evidence_v001.py`, `test_reproducible_release_artifacts.py`, `test_release_shell.py`, `test_remaining_proof_classification.py`, `test_assurance_tools.py`);
- schema version (`test_l1_sto_f03_schema_version.py`);
- the 3.4.6 correction and feature tests (record_reuse, reference_time, reuse attribution, the event-time and #269 authorization witnesses).

`scripts/preflight.sh` passed 25 of 25 gates offline on the same tree, which is identical to #292's head `1639a193`. The container carrier tests need a built image and run in the release-container carrier smoke. The full suite runs in CI on the pull request. GRAPH-ON live qualification for 3.4.6 is not claimed (operator decision MEM11 pending).

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0. `MemoryReuseStatus` gains the value `quarantined` and `MemoryReuseEvent` gains optional input fields; `tests/regression/test_l1_sto_f03_schema_version.py` passes at the admitted source. The `memory.record_reuse` tool result now carries `isError: true` for a quarantined or rejected reuse (see *Why 3.4.6*). The control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.6` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service runs 3.4.5. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- It does not claim GRAPH-ON qualification (MEM11 pending), or the hosted grant derivation and redeploy that close #269 live (an operator action).
- M-H3 remains a pending disposition.
