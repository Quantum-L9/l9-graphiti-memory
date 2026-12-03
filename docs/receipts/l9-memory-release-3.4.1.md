<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.1.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.1
updated: 2026-12-03
/L9_META -->

# l9-graphite-memory 3.4.1 release admission

Admits package `3.4.1` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.1` |
| Admitted source | `87480b103d0250eec583d3f4e258ea9027e4a4ca` |
| Admitted source tree | `3a05fc801c603a39fec7a2ff8ef5acc6ea55ccbf` |
| Merged pull requests | #258 (authenticated private tag fetch in release-container.yml) and #260 (CI repairs, C1 Graphiti MCP server and operations lanes, 3.4.1 version carriers) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.1-py3-none-any.whl` |
| Wheel sha256 | `2ba88d6bcab90af5d15bd900e655a7fbffb7b14c5b008c2eacf7147c40b01b1a` |
| Sdist | `l9_graphite_memory-3.4.1.tar.gz` |
| Sdist sha256 | `bd5425151f43e383abb3e840daa1b4aad4d295a692987c08509c05be046e3854` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.1`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/pull/260 |

## Why 3.4.1

`v3.4.0` (annotated, on `22935d08cb1a242092d0a2d91abf766e9db786dd`) and its PyPI and GitHub Release artifacts stay as published and are not moved. It can never pass container admission:

- `release-container.yml` runs as it exists at the tag, and at `22935d0` its private tag-object fetch was unauthenticated (run 46983022442: `could not read Username for 'https://github.com'`). #258 fixed it after the tag.
- The 3.4.0 receipt was afterwards rewritten to admit `d1893f834dde30eabcf51ceeae8b95c44f565754`, which is not the tag's revision and does not exist on GitHub (`GET /commits/d1893f8` answers 422), so exact-release admission refuses `v3.4.0` either way.

3.4.1 is the corrective release: the package code and the GRAPH-ON deployment profile are 3.4.0's, plus the fixed workflow, the CI repairs, the C1 Graphiti MCP server definition, and the version carriers.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18, zlib 1.3 and `build` 1.3.0, each in its own clean clone of `87480b103d0250eec583d3f4e258ea9027e4a4ca` (tree `3a05fc801c603a39fec7a2ff8ef5acc6ea55ccbf`). Both runs produced the two digests above, and the canonical-set check reported `PASS` each time. `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run.

The admitted source is the head of the release lane after the lockfile correction (`uv.lock` named the project 3.3.0), the C1 image build that publishes nothing to a registry, and the withdrawal of earlier drafts of this receipt, so the sdist, which ships `docs/receipts/`, carries no receipt for its own release. The admitted source is followed on the lane only by this receipt.

The same toolchain, run on `22935d0`, reproduced the published 3.4.0 digests exactly (wheel `bbe66a26…5a5697`, sdist `070cae0a…61879e`), which were obtained with zlib 1.4. Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests.

## Integration evidence

Targeted local runs at the admitted source: the version, carrier and release-evidence tests (199 passed) and the graph-qualification workflow contract (17 passed). The full suite runs in CI on the pull request; this receipt does not repeat it.

## Compatibility

No response model gains a field, so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`. Consumers pinned to 3.4.0 talk to a 3.4.1 server unchanged.

## What this record does not claim

- No `v3.4.1` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still runs 3.0.0. The C1 deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- The Graphiti MCP server `l9-graphiti-mcp` is defined in this release but is provisioned on C1 separately (`c1-graph-ops.yml`). This receipt does not claim the G34-D live suite or the production-composition proof.
- M-H3 remains a pending disposition.
