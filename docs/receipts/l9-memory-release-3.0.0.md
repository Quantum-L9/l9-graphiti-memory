<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.0.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.0.0
updated: 2026-11-15
/L9_META -->

# l9-graphite-memory 3.0.0 release admission

Admits package `3.0.0` for publication. This record is prepared by the release coordinator and is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any existing tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.0.0` |
| Admitted source | `d8b33870c33dc4625f177282c5e99c888356efd8` |
| Merged pull request | https://github.com/Quantum-L9/l9-graphiti-memory/pull/130 |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` |
| Authority | `Quantum-L9/.github@d4397e53f8f4c23458a80f87db9552463ad9e26f` |
| Topology | `sha256:db3f58851bd27d7932dfa22b0e25361cb5d50d68f9807e5f5a5627c62e29699f` |
| Product manifest | `sha256:0cb5638ef34bfab1d14ce93161ded9844ea0070fdcfccdbeb1fe036980bda8ba` |
| Wheel | `l9_graphite_memory-3.0.0-py3-none-any.whl` |
| Wheel sha256 | `c8967cd376414231d898bfc351ea0a5e682ed549cf8471bf828c832899af7bc6` |
| Sdist | `l9_graphite_memory-3.0.0.tar.gz` |
| Sdist sha256 | `6b0c50b6d62ef1e20a794ac21d1b58a6d545c2cd6a583909dbceb175ba38fbd3` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.0.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/43724669924 |
| Release position | `ADMISSIBLE_WITH_ACCEPTED_RESIDUAL_RISK` (`docs/REMAINING_PRODUCTION_PROOF.md`, `release-work/remaining-proof-classification.json`, ADR-105) |

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`, ADR-022 as amended by #125) was run at the admitted source in independent environments, and each produced the two digests above:

- CI `validate (3.13)` and `validate (3.10)` on the admitted source itself (the run named under Source CI).
- A build from a `git archive` export of the admitted source on a separate machine: Python 3.13.18 with zlib 1.3.

Before pull request #125 the sdist digest differed on every build of the same commit, which is why no digest from an earlier commit is recorded here.

## What was exercised at the admitted source

On a separate machine from CI, against an image built from a `git archive` export of the admitted source:

- `make setup && make validate` (release validation, local profile).
- The carrier proof `tests/deployment/carrier`: 115 passed, none skipped.
- The hosted profile rendered by `Quantum-L9/l9-deploy@6a49bbb` and started with Compose against PostgreSQL 16: `/readyz` 200 reporting 3.0.0; `/mcp` answers 401 with the protected-resource metadata for both a missing and a static bearer token; the container runs as uid 10001 with no capabilities and a read-only root; a `runtime.env` carrying `COMPOSE_PROJECT_NAME`, a SQLite store and bearer mode changed nothing; the profile's probe, backup, verify and restore-test commands each exited 0; with the database stopped, `/readyz` answered 503 with `store_unavailable` and neither the body nor the container log contained the DSN's password, host or user.

This is a rehearsal on a development machine. It is not a deployment.

## What this record does not claim

- No `v3.0.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published: no PyPI release, no container image, no deployment.
- The publication-mode validation that `publish.yml` runs against the pinned semantic authority has not been run for this source; that run is the release job's, and it fails closed.
- The residual items classified in `docs/REMAINING_PRODUCTION_PROOF.md` are open and are not closed by this record. For the hosted carrier those are RP-007 (repository controls), RP-008 (secret loading, rotation and revocation) and the audit items F-004, F-015, U-008 and U-013, accepted by the decision owner on 2026-11-14 with the merge of pull request #127.
- 34 open dependency alerts remain on a sample `package.json` under `docs/WIP/`, a proposal for another repository that ships in no wheel, sdist or image.
