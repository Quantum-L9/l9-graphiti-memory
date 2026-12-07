<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.5.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-03
/L9_META -->

# l9-graphite-memory 3.4.5 release admission

Admits package `3.4.5` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.5` |
| Admitted source | `e2784039bdd65c998af249dea46c3f91cd7ee08f` |
| Admitted source tree | `041bd6bc16ef1b071973aa501dfb471a5b994aaa` |
| Merged pull requests | #260, #261, #263, #264 and #265 (3.4.1 to 3.4.4), and the pull request carrying this receipt (readiness probes off the event loop, 3.4.5 version carriers) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.5-py3-none-any.whl` |
| Wheel sha256 | `7fe9b36f1c3d980ce065d63c2af817d0f7c5e4c853e8d6e69150f6e4d09ee5fc` |
| Sdist | `l9_graphite_memory-3.4.5.tar.gz` |
| Sdist sha256 | `7ecd82a67e7ea0b9be4fd0a9c55f914acdcdbe56a72cd8e0935050b19b5d260b` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.5`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.5

`v3.4.4` (on `a22418a`) and its PyPI and GitHub Release artifacts stay as published. Its container release passed exact-release admission and the Core analysis, and the carrier smoke passed 116 of 117 (release-container run 47222223778): the projection-manifest permissions (3.4.3) and the worker's store-outage handling (3.4.4) held. The one failure, `test_records_survive_the_container_being_replaced`, was a replaced container that never answered `/readyz`.

`MemoryRuntime.readiness` is asynchronous but called the blocking store health and the graph capability probe (`refresh=True`) directly on the event loop. With the optional Neo4j backend unreachable, the graph probe spends its bounded retry window there, so every request on the server, `/readyz` and MCP calls included, went unanswered. In production an unreachable graph would have failed l9-deploy's health probe. 3.4.5 runs both probes in worker threads with readiness semantics unchanged; this closes audit item F-004, previously an accepted residual. `tests/unit/test_readiness_offload.py` fails on the old code. The admitted source's `.github/workflows` files equal the default branch's.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0, each in its own clean clone of `e2784039bdd65c998af249dea46c3f91cd7ee08f` (tree `041bd6bc16ef1b071973aa501dfb471a5b994aaa`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. The same toolchain's 3.4.1 to 3.4.4 digests were reproduced by `publish.yml` before upload.

## Integration evidence

Targeted local runs at the admitted source: the version, carrier, release-workflow, graph-on carrier and release-evidence tests (192 passed, 26 environment-gated skips; the container carrier tests need a built image and run in the release-container carrier smoke). The G34-D live suite passed 7 of 7 on C1 against the actual Graphiti MCP server and Neo4j/GDS substrate (`c1-graph-ops.yml` run 47174054413); 3.4.5 changes only where the readiness probes run. The full suite runs in CI on the pull request.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.5` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still runs 3.0.0. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- Evidence correction (2026-12-06, CI evidence, not observed): l9-deploy Deploy Dispatch run 47231333997 deployed 3.4.5 (source e2784039bdd65c998af249dea46c3f91cd7ee08f, image ghcr.io/quantum-l9/l9-graphiti-memory@sha256:fa2124e4d63ad3ba14c50022269c536c2c259e2dd3d51b609392149ecd9e2daf, deployment request 84317e37-a3b3-43b4-89b7-ae1b8179a5ff) to production on 2026-12-04T00:09Z after a protected production approval. Deployment is not service admission: the running service is deployed but not service-admitted.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- M-H3 remains a pending disposition.
