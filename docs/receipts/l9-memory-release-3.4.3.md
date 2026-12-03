<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.3.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.3
updated: 2026-12-03
/L9_META -->

# l9-graphite-memory 3.4.3 release admission

Admits package `3.4.3` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.3` |
| Admitted source | `98536f3055aa8801671b41d37ce990124517685d` |
| Admitted source tree | `7c7fdaa9c31f703eacb7066522433ff386d97527` |
| Merged pull requests | #260, #261 and #263 (3.4.1 and 3.4.2), and the pull request carrying this receipt (projection-manifest permissions in the carrier image, 3.4.3 version carriers) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.3-py3-none-any.whl` |
| Wheel sha256 | `468c78ecb93a892f447dd3d38e78c5d99d36f97266202e1bf114aa51f28ef057` |
| Sdist | `l9_graphite_memory-3.4.3.tar.gz` |
| Sdist sha256 | `775627e3953cdee47b4c18bfedf6ae1965cbbe6fe67b162b59803d2dc26f2b6d` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.3`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.3

`v3.4.2` (on `5261444`) and its PyPI and GitHub Release artifacts stay as published and are not moved. Its container release passed exact-release admission and the Core analysis, but the carrier smoke (release-container run 47191010233) refused to start the GRAPH-ON image: `L9_MEMORY_PROJECTION_MANIFEST must be a readable file`.

`Dockerfile` copied the manifest with `COPY --chmod=0444 ... /etc/l9-memory/projections/facts-v9.yaml`. BuildKit applies a `--chmod` mode to the parent directories that `COPY` creates as well, so `/etc/l9-memory` was `dr--r--r--` and the non-root runtime user (`10001`) could not traverse to the file. Reproduced on a clean base image: the old instruction leaves the file unreadable to a non-root user; a plain `COPY` followed by `RUN chmod 0444` on the file leaves the directories `0755` and the file readable and read-only.

3.4.3 makes that operator-approved change to the protected `Dockerfile`. `tests/unit/test_graph_on_carrier.py::test_the_baked_manifest_stays_reachable_by_the_runtime_user` fails on the old instruction. The package code and the GRAPH-ON deployment profile are otherwise 3.4.2's.

The admitted source's `.github/workflows` files equal the default branch's, so `release.yml` can create the tag with its workflow token.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0, each in its own clean clone of `98536f3055aa8801671b41d37ce990124517685d` (tree `7c7fdaa9c31f703eacb7066522433ff386d97527`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run. The same toolchain's 3.4.1 and 3.4.2 digests were reproduced by `publish.yml` before upload.

## Integration evidence

Targeted local runs at the admitted source: the version, carrier, release-workflow, graph-on carrier and release-evidence tests (217 passed, 26 environment-gated skips; the container carrier tests need a built image and run in the release-container carrier smoke). The G34-D live suite passed 7 of 7 on C1 against the actual Graphiti MCP server and Neo4j/GDS substrate (`c1-graph-ops.yml` run 47174054413); 3.4.3 changes no package code. The full suite runs in CI on the pull request.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.3` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still runs 3.0.0. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the deployed carrier.
- M-H3 remains a pending disposition.
