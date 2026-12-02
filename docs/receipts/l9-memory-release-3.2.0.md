<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.2.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.2.0
updated: 2026-12-02
/L9_META -->

# l9-graphite-memory 3.2.0 release admission

Admits package `3.2.0` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.2.0` |
| Admitted source | `989fd693c290b197c1f6f69e89bd3720eb9dffa1` |
| Admitted source tree | `e58e69a5748bfac2fc5d4c8b90ef4bc73e8ee6a4` |
| Merged pull requests | #191, #192, #204 (reader attribution), #205, #209, #210, #211, #212, #213, #214, #215 (M-C1 read selectors), #216, #217, #218 (C1 maintenance contract), #220, #221, #222, #225, #226 (hook-surface tags), #227, #228, #233 (version carriers), #235, #239 (MEM-STATE-01 handoff), #238 (release preparation) and #240 (one nightly schedule) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Wheel | `l9_graphite_memory-3.2.0-py3-none-any.whl` |
| Wheel sha256 | `9084e4626b4d7a2a593926a50217d3f120c1941c9b3e026460677a73932ff65b` |
| Sdist | `l9_graphite_memory-3.2.0.tar.gz` |
| Sdist sha256 | `d195ee911e8d666451edf59fb692455e90d28dd11cc3eccf97de7219b8bf9e1b` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.2.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/46811088593 |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3.2. Both runs produced the two digests above, and the canonical-set check reported `PASS` each time:

- On a clean checkout of the admitted source `989fd693c290b197c1f6f69e89bd3720eb9dffa1` (tree `e58e69a5748bfac2fc5d4c8b90ef4bc73e8ee6a4`), the merge of the six release-path pull requests above in handoff order, on top of the 3.2.0 slices merged earlier.
- On a second clean checkout of the same commit; both files are byte-identical to the first run (`cmp`).

Neither run is a CI run. Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests.

## Integration evidence

The admitted source's CI run passed every job at the admitted commit, including the `validate` job on PostgreSQL 16 and the whole-tree pytest lane. Its URL is the Source CI link above; the validate job's suite summary at that commit: `3928 passed, 79 skipped, 11 subtests passed` in the whole-tree lane, `3698 passed, 78 skipped` in the release-validation suite, and `224 passed` in the active subset. The job runs against PostgreSQL 16 (service container)..

## Compatibility

3.2.0 adds `ControlPlaneCapabilities.search_selector_canonicalization` (decision D22) and changes hook-surface tag handling (decision D25, #226): a hook principal's `hook-surface:` tag is no longer refused by the envelope check, and a value other than the envelope stamp is stored as `claimed-hook-surface:<s>` with a warning, so it still cannot become hook provenance. A strict pre-M-0 (3.0.x) client refuses the added capability field, so pre-M-0 clients are unsupported against 3.2.0 (D31); a 3.1.0-shaped client binds it (test_a_3_1_0_shaped_client_connects_to_a_server_advertising_the_canonicalization). No response model gains a field: the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`, so 3.1.0 clients still validate every 3.2.0 response.

## What this record does not claim

- No `v3.2.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet: no PyPI release, no GitHub Release and no consumer rebind. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still reports an earlier package version. The C1 deploy is a separate, operator-approved run through `release-dispatch.yml`.
- Before deploy, every Python consumer must pin `l9-graphite-memory>=3.1.0` (D31 / F2-PREM0), at minimum Cursor-Governance CG-PIN #1331, owned by another CTO.
- The cross-agent proof on the hosted service (kit #236) has not been run against 3.2.0.
