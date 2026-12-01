<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.1.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.1.0
updated: 2026-12-01
/L9_META -->

# l9-graphite-memory 3.1.0 release admission

Admits package `3.1.0` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate `v3.0.0` or `v3.0.1`.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.1.0` |
| Admitted source | `e9ce2ef4d278d90f2693b43e02a0cc929d24c510` |
| Admitted source tree | `1add433136d273e29a4655975517a998bd19959e` |
| Merged pull requests | #189, #190, #194, #196, #199, #200, #202, #201, #208 (M-0 compatibility), #207 (release documentation) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` (unchanged from 3.0.1) |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Wheel | `l9_graphite_memory-3.1.0-py3-none-any.whl` |
| Wheel sha256 | `577d9acb5ef66419933de4bb7655857c6be19fd45b5ea60e0b7a825da1ca5850` |
| Sdist | `l9_graphite_memory-3.1.0.tar.gz` |
| Sdist sha256 | `d0b109e6666f7ee69d8c4b7e8e066543455d884b73ca703138504c12ed62bafa` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.1.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/46729285719 |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.12.13 and zlib 1.3.2. Both runs produced the two digests above, and the canonical-set check reported `PASS` each time:

- On the integration candidate `69dbb499103e8bc101f21018db0613bad10bee16`: main `caffc26` with #208 at `8239962` and #207 at `68b9be0` merged in that order. Its tree is `1add433136d273e29a4655975517a998bd19959e`.
- On a clean checkout of the admitted source `e9ce2ef4d278d90f2693b43e02a0cc929d24c510`, after both pull requests merged. Its tree is identical to the candidate's, and both files are byte-identical to the first run (`cmp`).

Neither run is a CI run. Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests.

## Integration evidence

The full integration recipe ran against PostgreSQL 16 and Redis: `pytest tests/unit tests/regression tests/security tests/conformance tests/integration tests/external_runtime`, plus ruff and mypy. Both runs reported 0 PostgreSQL skips and nothing deselected.

- Candidate `69dbb49`: 3319 passed, 0 failed, 78 skipped.
- Admitted source `e9ce2ef`, after the merges: 3319 passed, 0 failed, 78 skipped.

The 78 skips are Neo4j, SDK and live-endpoint tests that need services the recipe does not start.

## Compatibility

M-0 (#208) makes the client tolerate response fields it does not know, and makes the server refuse tool arguments a tool does not declare. This release adds no field to any response model, so clients pinned to 3.0.x still validate every 3.1.0 response.

Before admission, the arguments of every current caller were checked against the advertised tool input schemas. No caller sends an undeclared argument. The callers checked:

- the Cursor-Governance hosted hook transport, its relay tools and its agent-write builder;
- this package's `RemoteMemoryClient` at `v3.0.1` and at 3.1.0;
- `clients/typescript`.

Hosts that build tool arguments from the advertised schema at runtime are verified at the live proof, not here.

## What this record does not claim

- No `v3.1.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet: no PyPI release, no GitHub Release and no consumer rebind. `publish.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still reports package `3.0.0`. The C1 deploy is a separate, operator-approved run through `release-dispatch.yml`.
- Governance stays pinned to `l9-graphite-memory==3.0.1` until `https://pypi.org/pypi/l9-graphite-memory/3.1.0/json` returns the wheel digest above.
- The cross-agent proof on the hosted service has not been run against 3.1.0.
