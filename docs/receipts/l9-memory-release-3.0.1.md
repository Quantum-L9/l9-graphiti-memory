<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.0.1.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.0.1
updated: 2026-11-18
/L9_META -->

# l9-graphite-memory 3.0.1 release admission

Admits package `3.0.1` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate `v3.0.0`.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.0.1` |
| Admitted source | `96ed99eb172bb3b7433600db8581991c4c890737` |
| Merged pull request | https://github.com/Quantum-L9/l9-graphiti-memory/pull/137 |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` |
| Wheel | `l9_graphite_memory-3.0.1-py3-none-any.whl` |
| Wheel sha256 | `4822b889dc8d590cedc0194d1d802e20b173d385ad377f80f4a0852502b1c957` |
| Sdist | `l9_graphite_memory-3.0.1.tar.gz` |
| Sdist sha256 | `5df8e58c567f98ecc90bfe70fba34a39a2c67ba34fd7fcfd676db4d1ecff6bed` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.0.1`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/44384755697 |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run at the admitted source, and each run produced the two digests above:

- CI `validate (3.13)` on that run: Python 3.13.18, zlib 1.4.
- CI `validate (3.10)` on that run: Python 3.10.22, zlib 1.3.2.
- A build of the same commit on a separate machine: Python 3.13.14, zlib 1.2.12.

`v3.0.0` stays where it is. This receipt does not retag it, and it does not admit `3.0.0` to PyPI.

## What this record does not claim

- No `v3.0.1` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet: no PyPI release and no consumer rebind. `publish.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still reports package `3.0.0`. This index release does not redeploy it.
- Governance stays pinned to `l9-graphite-memory==2.6.0` until `https://pypi.org/pypi/l9-graphite-memory/3.0.1/json` returns the wheel digest above.
- The residual items in `release-work/remaining-proof-classification.json` on the admitted source stay as classified there. RP-009 is the release decision this receipt exists to discharge.
