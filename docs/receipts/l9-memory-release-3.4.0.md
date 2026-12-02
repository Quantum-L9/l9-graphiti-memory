<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.0
updated: 2026-12-02
/L9_META -->

# l9-graphite-memory 3.4.0 release admission

Admits package `3.4.0` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.0` |
| Admitted source | `d1893f834dde30eabcf51ceeae8b95c44f565754` |
| Admitted source tree | `a5cfe716685f6cb1e851ad3f7034413d6371c527` |
| Merged pull requests | #247 (GRAPH-ON spec amendment), #248 (GRAPH-ON carrier, facts-v9, worker supervision), #249 (MCP URL required), #250 (M-F export, census, M-H3 assessment), #251 (build-progress docs), #252 (G34-D live HTTP suite), #253 (audit corrections), #254 (Ruff restore and positive retrieval), #255 (release-evidence pins) and #257 (version carriers and profile flip) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.0-py3-none-any.whl` |
| Wheel sha256 | `bbe66a263c4d22f94322c10a8454c5873b497f72ac191b2a9c890079d02a5697` |
| Sdist | `l9_graphite_memory-3.4.0.tar.gz` |
| Sdist sha256 | `070cae0a40d93880f6468c55ebba23665f44fc16d309fa481ac7db407a61879e` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/46978989665 |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.4. Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical.

Both runs were clean checkouts of `22935d08cb1a242092d0a2d91abf766e9db786dd` (tree `0b08e5f04fafdf695eee373023da1b36a854916f`). Neither run is a CI run. Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests. The 3.3.0 publish run used this same Python and zlib.

A later rebuild of `d1893f834dde30eabcf51ceeae8b95c44f565754` (tree `a5cfe716685f6cb1e851ad3f7034413d6371c527`) with the same recipe, Python 3.13.18, and zlib 1.4 reproduced both digests. That commit differs only in `.github/workflows/release-container.yml`, which is not part of the wheel or sdist. It is the admitted source the tag names.

## Integration evidence

On the admitted source's CI run, `ruff check .`, `mypy src/l9_graphite_memory`, and `scripts/validate_release.sh` succeeded. Coverage collection was still running when this receipt was written. The pull request records a local unit/security/regression/carrier run of 3020 passed and 186 environment-gated skipped, plus a 25-gate preflight. This receipt does not repeat that suite.

## Compatibility

3.4.0 turns the hosted profile to manifest projection and the fresh Neo4j graph backend, and adds the governed export tool. No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet: no PyPI release, no GitHub Release and no consumer rebind. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still reports an earlier package version. The C1 deploy is a separate, operator-approved run through `release-dispatch.yml`.
- The Graphiti MCP server named by the profile (`http://l9-graphiti-mcp:8000`) is not running on `l9-runtime` yet. This receipt does not claim the G34-D live suite or the production-composition proof.
- M-H3 remains a pending disposition. This receipt does not record a decision ID for it.
