<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.2.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.2
updated: 2026-12-03
/L9_META -->

# l9-graphite-memory 3.4.2 release admission

Admits package `3.4.2` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.2` |
| Admitted source | `5261444cba0ece290af3c4fcec2c2988cb782694` |
| Admitted source tree | `ba36aaf85c65953ba7923ffbc53376f5a020ccf5` |
| Merged pull requests | #260 (3.4.1: CI repairs, C1 Graphiti MCP server and operations lanes), #261 (SonarQube Cloud dropped, C1 image build on the host network, Basic-credential tag fetch, C1 egress and G34-D fixes, 3.4.2 version carriers) and the re-admission pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.2-py3-none-any.whl` |
| Wheel sha256 | `17b65829e88a746bdb1a6feb23d23bb1b88724a62c384a09ee4891130c11b8c4` |
| Sdist | `l9_graphite_memory-3.4.2.tar.gz` |
| Sdist sha256 | `ffb2874260f18d450178436821ad649ba5fc943c431f1309ce6c79cae67c22ef` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.2`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/pull/261 |

## Why 3.4.2

`v3.4.0` (on `22935d0`) and `v3.4.1` (on `87480b1`), and their PyPI and GitHub Release artifacts, stay as published and are not moved. Neither can pass container admission, because `release-container.yml` runs as it exists at the tag:

- At `v3.4.0` the private tag-object fetch was unauthenticated (run 46983022442), and the 3.4.0 receipt names `d1893f8`, which is not the tag's revision.
- At `v3.4.1` the fetch sent the job token as `AUTHORIZATION: bearer`. GitHub's git HTTP endpoint refuses that and git falls back to a prompt (run 47156041979: `could not read Username for 'https://github.com'`).

3.4.2 sends the token as Basic `x-access-token` credentials, as `actions/checkout` does, masked in the log, and `tests/deployment/carrier/test_release_workflow.py::test_the_private_tag_fetch_authenticates_as_github_git_requires` fails on the old step. The package code and the GRAPH-ON deployment profile are 3.4.0's.

## Re-admission

3.4.2 was first admitted at `f3d342b`. `release.yml` could not create the tag there: GitHub refuses the workflow token (HTTP 403, run 47183384853, both attempts) a new ref whose commit carries different `.github/workflows` files than the default branch, which needs the `workflows` permission, and `f3d342b` predates later `c1-graph-ops.yml` changes on `main`. Nothing was published as 3.4.2. The admitted source is now a commit on top of `main` whose workflow files equal `main`'s; it only withdraws the earlier receipt. The wheel is byte-identical to the one first admitted (the package code is unchanged); the sdist differs because it also carries the later tests and documentation.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0, each in its own clean clone of `5261444cba0ece290af3c4fcec2c2988cb782694` (tree `ba36aaf85c65953ba7923ffbc53376f5a020ccf5`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. The sdist carries no receipt for its own release. Neither run is a CI run.

The same toolchain reproduced the published 3.4.0 digests exactly, and its 3.4.1 digests were reproduced by `publish.yml` before upload (run 47153214439). Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests.

## Integration evidence

On the pull requests' CI at the merged head: `validate (3.12)` and the required `Analyze (central Core)` passed, and the G34-D live suite passed 7 of 7 with no skip against the actual Graphiti MCP server and Neo4j/GDS substrate on C1 (`c1-graph-ops.yml` run 47174054413). The full suite runs in CI on the pull request; this receipt does not repeat it.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`. Consumers pinned to 3.4.0 or 3.4.1 talk to a 3.4.2 server unchanged.

## What this record does not claim

- No `v3.4.2` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still runs 3.0.0. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- The Graphiti MCP server `l9-graphiti-mcp` is provisioned on C1 separately (`c1-graph-ops.yml`). This receipt does not claim the production-composition proof, which needs the deployed carrier.
- M-H3 remains a pending disposition.
