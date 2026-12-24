<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.12.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.12
updated: 2026-12-24
/L9_META -->

# l9-graphite-memory 3.4.12 release admission

Admits package `3.4.12` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). The decision owner ordered this release in chat on 2026-12-24: "Yes, release Memory 3.4.12 and deploy it to C1" (recorded on #420). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.12` |
| Admitted source | `210179ffe4e98108770988809ff5479059bda44d` |
| Admitted source tree | `d5cb0a26b2d1a4621e95b1e2446daa59e0facea9` |
| Merged pull requests | everything on `main` after #416 (3.4.11 admission receipt) through #420 (3.4.12 cut; the admitted source), and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.12-py3-none-any.whl` |
| Wheel sha256 | `5237a5a6c8f5efd8f10c45167a3590c6f056545aa489b67162a1955b2fe6432d` |
| Sdist | `l9_graphite_memory-3.4.12.tar.gz` |
| Sdist sha256 | `3ab5eaf05acdf65e0e2d0587b0747cd6be7631692135504e03886c0e4007a83d` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.12`, annotated, not yet created; to be created on the admitted source |
| Source CI | #420, and the pull request carrying this receipt |

## Why 3.4.12

3.4.11 is published but has no image: its container release (run 51636709911) stopped on 18 findings of the release-class analysis, and its tag and PyPI files are immutable. All 18 were in test code; #419 cleared them. Under `src/` the only difference between 3.4.11 and 3.4.12 is the version in `version.py`. 3.4.12 is therefore the first release that can be deployed to the server rebuilt on 2026-12-23.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3, each in its own clean clone from GitHub checked out at `210179ffe4e98108770988809ff5479059bda44d` (tree `d5cb0a26b2d1a4621e95b1e2446daa59e0facea9`), each with its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). `git status --porcelain --untracked-files=all` was empty before and after each build. Both runs reported `reproducible-artifacts: PASS: artifact set is canonical` and produced the two digests above; `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run; `publish.yml` rebuilds with the same recipe and refuses any other digest.

The receipt checks below were run against this receipt and both builds' artifacts; each exited 0:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.12 --admitted-commit 210179ffe4e98108770988809ff5479059bda44d`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.12 --dir <build output>`, once for each build
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.12 --source-revision 210179ffe4e98108770988809ff5479059bda44d --tag v3.4.12`, once for each build

## Integration evidence

Core's release trial (`make release DRY_RUN=1`, engine `e065ed588d26`) passed at #420's head `b5953ca6`, whose tree is the admitted source's tree: `setup`, `validate`, `check` and `test` each ended without a failure. It published nothing.

Core's release-class scan was run offline over #419's tree and again over this version's branch before its Dockerfile label change: no blocking finding over 588 files. The same scan of the tree without #419 reported exactly the 18 findings that stopped 3.4.11.

## Compatibility

`MEMORY_SCHEMA_VERSION` stays 2.2.0, the store schema stays at version 9, the control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.12` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet, and the deploy is a separate run through `release-dispatch.yml` and l9-deploy.
- The release-class analysis that decides runs on the tag. The offline scan above is evidence, not that result.
- It does not claim that the hosted service works on the rebuilt server.
