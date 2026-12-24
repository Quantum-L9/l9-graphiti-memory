<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.11.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.11
updated: 2026-12-24
/L9_META -->

# l9-graphite-memory 3.4.11 release admission

Admits package `3.4.11` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). The decision owner ordered this release in chat on 2026-12-24: "Release Memory 3.4.11 and deploy it to C1." (recorded on #415). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.11` |
| Admitted source | `0031182bae520d81f860f477d90ce9a0f4913c00` |
| Admitted source tree | `9389f6bdec8b48a9356d2849bee85ad9df406ee1` |
| Merged pull requests | everything on `main` after #363 (3.4.10 admission receipt) through #415 (3.4.11 cut; the admitted source), and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.11-py3-none-any.whl` |
| Wheel sha256 | `0355624a6ff1bf595c52faffe2101f2ad86b1955e977ecb73315f78a82f4bbc6` |
| Sdist | `l9_graphite_memory-3.4.11.tar.gz` |
| Sdist sha256 | `196a5d6fa8addb4ecfc478ed173f4b4e31bdb20d4fb8dbff44727c18c23edf51` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.11`, annotated, not yet created; to be created on the admitted source |
| Source CI | #415, and the pull request carrying this receipt |

## Why 3.4.11

3.4.10 cannot be deployed to the server as rebuilt: its contract names the old host. 3.4.11 is the first release whose contract brings up PostgreSQL and Neo4j on an empty disk (#413) and declares the four operations l9-deploy may run in the running release (#415). The package changes since 3.4.10 are in `CHANGELOG.md` `## 3.4.11`; the ones that change behaviour are #396 (maintenance stays within one repository, a promotion counts a supporter once), #397 (reuse events are never merged) and #399 (reads of a repository registered after its first records).

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3, each in its own clean clone from GitHub checked out at `0031182bae520d81f860f477d90ce9a0f4913c00` (tree `9389f6bdec8b48a9356d2849bee85ad9df406ee1`), each with its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). `git status --porcelain --untracked-files=all` was empty before and after each build. Both runs reported `reproducible-artifacts: PASS: artifact set is canonical` and produced the two digests above; `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run; `publish.yml` rebuilds with the same recipe and refuses any other digest.

The receipt checks below were run against this receipt and both builds' artifacts; each exited 0:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.11 --admitted-commit 0031182bae520d81f860f477d90ce9a0f4913c00`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.11 --dir <build output>`, once for each build
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.11 --source-revision 0031182bae520d81f860f477d90ce9a0f4913c00 --tag v3.4.11`, once for each build

## Integration evidence

Core's release trial (`make release DRY_RUN=1`, engine `e065ed588d26`) passed at #415's head `dbecd796`, whose tree is the admitted source's tree: `setup`, `validate`, `check` and `test` each ended without a failure. It published nothing. An earlier trial of the same head failed 15 tests because the trial image had no Python `venv` module (Quantum-L9/Cursor-Governance#2344 added it).

## Compatibility

`MEMORY_SCHEMA_VERSION` stays 2.2.0, the store schema stays at version 9, the control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.11` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- This is the first release since tags became the release-tag App's alone (ADR-022 amendment 2026-12-15). Nobody has shown yet that the App and its `release-tag` environment exist; without them `release.yml` stops before it writes anything.
- Nothing is published yet, and the deploy is a separate run through `release-dispatch.yml` and l9-deploy.
- It does not claim that the release-class analysis of the container release passes (it runs on the tag), or that the hosted service works on the rebuilt server.
