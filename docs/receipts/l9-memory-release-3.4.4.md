<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.4.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.4
updated: 2026-12-03
/L9_META -->

# l9-graphite-memory 3.4.4 release admission

Admits package `3.4.4` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.4` |
| Admitted source | `a22418a38c956f6cbdf1cfe3f088b676d3a67a55` |
| Admitted source tree | `d70169ec5dbb0c7c5b954574aa2a23db63f0ed5c` |
| Merged pull requests | #260, #261, #263 and #264 (3.4.1 to 3.4.3), and the pull request carrying this receipt (worker store-outage resilience, 3.4.4 version carriers) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.4-py3-none-any.whl` |
| Wheel sha256 | `3f7cc7ee374fc164c6049ab817ec2ae3c6c9219c3a59a0dcbfd6bc72379d0ac7` |
| Sdist | `l9_graphite_memory-3.4.4.tar.gz` |
| Sdist sha256 | `3d47cb7365e9f0f560135abdb9d2368b1539e63d8a2bce2456b5b5338ea78405` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.4`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.4

`v3.4.3` (on `98536f3`) and its tag stay as they are; nothing was published from it. Its container release passed exact-release admission, the Core analysis and the projection-manifest fix, but 6 of 117 carrier smoke tests failed (release-container run 47211078778):

- In GRAPH-ON mode the carrier supervises the server and the continuous projection worker and stops the container when either exits. The worker let any canonical-store error escape, so stopping PostgreSQL ended the worker and the container never returned to ready (`test_readiness_follows_the_canonical_postgres_store`, `test_unauthenticated_probes_disclose_no_count_or_store_coordinate`), and a failed start printed a Python traceback (`test_a_failed_start_with_an_unusable_dsn_logs_no_part_of_it`, three cases).
- `test_the_container_refuses_to_serve_a_misconfigured_store_or_door[a stale graph backend in runtime.env]` encoded the graph-off profile; under GRAPH-ON `neo4j` is the pinned graph backend. Test defect.

3.4.4 retries a store error in the continuous worker with a capped, doubling backoff (any other error still ends it) and refuses a failed start with one redacted line and exit 70, as the server does (`tests/unit/test_outbox_worker_resilience.py`). Review of the first 3.4.4 candidate found that a connection PostgreSQL dropped under an open session surfaced as a raw driver error from `claim_outbox`, outside that handling; `PostgresRecordStore._transaction` now reports a lost connection as a redacted `StoreConnectionError` and re-raises every other driver error unchanged (`tests/unit/test_postgres_connection_loss.py`). The stale-graph case now uses the graph-off rollback shape, where the carrier guard still refuses it. The admitted source's `.github/workflows` files equal the default branch's.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0, each in its own clean clone of `a22418a38c956f6cbdf1cfe3f088b676d3a67a55` (tree `d70169ec5dbb0c7c5b954574aa2a23db63f0ed5c`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. The same toolchain's 3.4.1, 3.4.2 and 3.4.3 digests were reproduced by `publish.yml` before upload.

## Integration evidence

Targeted local runs at the admitted source: the version, carrier, release-workflow, graph-on carrier and release-evidence tests (214 passed, 26 environment-gated skips; the container carrier tests need a built image and run in the release-container carrier smoke). The G34-D live suite passed 7 of 7 on C1 against the actual Graphiti MCP server and Neo4j/GDS substrate (`c1-graph-ops.yml` run 47174054413); 3.4.4 changes only the worker's outage handling. The full suite runs in CI on the pull request.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.4` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still runs 3.0.0. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- M-H3 remains a pending disposition.
