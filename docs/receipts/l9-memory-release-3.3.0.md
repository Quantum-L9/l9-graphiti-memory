<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.3.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.3.0
updated: 2026-12-02
/L9_META -->

# l9-graphite-memory 3.3.0 release admission

Admits package `3.3.0` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.3.0` |
| Admitted source | `b45385e8119715e7609a607da4cc321be8184635` |
| Admitted source tree | `425ea1bda3f2cc768e0968cf009f7bd6de05a327` |
| Merged pull requests | #219 (M-G hydrate sections, deadline and per-record attribution), #230 (M-C2 `memory.list` keyset enumeration), #231 (M-E correction records, reverse lookup, superseded-pending ranking and current view), #232 (SECRET-PII: credentials block at review, credentialed URLs redacted, `memory-admission/v4`) and #242 (version carriers and release status) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (#232) |
| Wheel | `l9_graphite_memory-3.3.0-py3-none-any.whl` |
| Wheel sha256 | `f87449218c6652bbfb4bd44a66eeed7f94614e610f1e5b619bcc1a4ad6860881` |
| Sdist | `l9_graphite_memory-3.3.0.tar.gz` |
| Sdist sha256 | `bb874bef2c816ba73a7461d681f4d809067a9176bbc97c83c44b459ac0c2a9c2` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.3.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/46905961377 |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice, with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3.2. Both runs produced the two digests above, and the canonical-set check reported `PASS` each time:

- On a clean checkout of the admitted source `b45385e8119715e7609a607da4cc321be8184635` (tree `425ea1bda3f2cc768e0968cf009f7bd6de05a327`), the merge of the release-path pull requests above in handoff order, on top of the 3.3.0 slices merged earlier.
- On a second clean checkout of the same commit; both files are byte-identical to the first run (`cmp`).

Neither run is a CI run. Before uploading, the publish workflow rebuilds with the same recipe and must reproduce these digests.

## Integration evidence

The admitted source's CI run passed every job at the admitted commit, including the `validate` job on PostgreSQL 16 and the whole-tree pytest lane. Its URL is the Source CI link above; the validate job's suite summary at that commit: `4297 passed, 79 skipped, 11 subtests passed` in the whole-tree lane, `4067 passed, 78 skipped` in the release-validation suite, and `224 passed` in the active subset. The job runs against PostgreSQL 16 (service container)..

## Compatibility

3.3.0 adds `memory.list` (a new MCP tool, additive), hydrate `sections`/`deadline_ms` arguments and the typed `OperationStatus.DEFERRED` status, and correction semantics that ride existing fields: a hit named by an active correction gains `matched_by` entries `superseded-pending:<correction id>`, and hydrate names served superseded-pending records in warnings. No response model gains a field (D22), so the schema stays `MEMORY_SCHEMA_VERSION` 2.2.0 and the control plane stays `memory-control-plane/v1`; a 3.1.0 client still validates every 3.3.0 response. `ADMISSION_POLICY_VERSION` moves to `memory-admission/v4` (#232, D44): every credential type admission redacts now blocks an automated release of a quarantined record. The only DDL is the `references` GIN index (#231), with no schema-version bump.

## What this record does not claim

- No `v3.3.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet: no PyPI release, no GitHub Release and no consumer rebind. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run.
- The hosted service still reports an earlier package version. The C1 deploy is a separate, operator-approved run through `release-dispatch.yml`.
- Before deploy, every Python consumer must pin `l9-graphite-memory>=3.1.0` (D31 / F2-PREM0), at minimum Cursor-Governance CG-PIN #1331, owned by another CTO.
- The cross-agent proof on the hosted service (kit #236) has not been run against 3.3.0.
- SONAR-CI #234 is not part of this release: its diagnostic shows the SonarCloud Compute Engine task failing server-side, and the quality-gate wait stays unmerged until SonarCloud processes the project again (D50).
