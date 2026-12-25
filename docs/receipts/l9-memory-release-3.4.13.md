<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.13.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.13
updated: 2026-12-24
/L9_META -->

# l9-graphite-memory 3.4.13 release admission

Admits package `3.4.13` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). The decision owner ordered this release in chat on 2026-12-24: "yes to all", in answer to a question whose first item was "Releasing Memory 3.4.13 to C1, including the Dockerfile version change" (recorded on #423), and "tell it", in answer to the item recommending Qwen in place of OpenAI once it was tested on real records (recorded on #424 and #425). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.13` |
| Admitted source | `c30b5c5c4fc57769f52a07cb37ba8cb3e5b334d9` |
| Admitted source tree | `f2fe3679b4bdedf1652b16961c3d41a2b5c39019` |
| Merged pull requests | everything on `main` after #421 (3.4.12 admission receipt) through #425 (the admitted source), and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.13-py3-none-any.whl` |
| Wheel sha256 | `8ee8259db034cb79c51de48027c490e7daaf85fe75c1e698790cfaf7d76c7593` |
| Sdist | `l9_graphite_memory-3.4.13.tar.gz` |
| Sdist sha256 | `a31aa82a6484efd389029c87417df0cccabbf86da5aa5912058e35e7ec046858` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.13`, annotated, not yet created; to be created on the admitted source |
| Source CI | #422, #423, #424, #425, and the pull request carrying this receipt |

## Why 3.4.13

3.4.12 runs on the rebuilt server with keyword search only. 3.4.13 brings search by meaning back: its deployment contract declares the Graphiti MCP server (image published by #422 and #424) and the embedding model it asks, Qwen3-Embedding-0.6B run on the same host (ADR-093, amendment 2026-12-24). No request goes to OpenAI. Under `src/` the only difference from 3.4.12 is the version in `version.py`; the image also carries the projection manifest that names the new embedding model.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3, each in its own clean clone from GitHub checked out at `c30b5c5c4fc57769f52a07cb37ba8cb3e5b334d9` (tree `f2fe3679b4bdedf1652b16961c3d41a2b5c39019`), each with its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). `git status --porcelain --untracked-files=all` was empty before and after each build. Both runs reported `reproducible-artifacts: PASS: artifact set is canonical` and produced the two digests above; `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run; `publish.yml` rebuilds with the same recipe and refuses any other digest.

The receipt checks below were run against this receipt and both builds' artifacts; each exited 0:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.13 --admitted-commit c30b5c5c4fc57769f52a07cb37ba8cb3e5b334d9`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.13 --dir <build output>`, once for each build
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.13 --source-revision c30b5c5c4fc57769f52a07cb37ba8cb3e5b334d9 --tag v3.4.13`, once for each build

## Integration evidence

Core's release trial (`make release DRY_RUN=1`, engine `e065ed588d26`) passed at #423's head `b24d1c5b`: `setup`, `validate`, `check` and `test` each ended without a failure. It published nothing. #424 and #425 came after it and change the deployment contract, the projection manifest, the Graphiti server's configuration, a workflow, tests and documents, and nothing under `src/`; their own CI passed. The trial was not repeated at the admitted source.

Core's release-class scan was run offline over the tree of #425's head `bf5d490b`, with the policy resolved earlier on 2026-12-24: no blocking finding over 588 files.

Neo4j, the embedding model and Graphiti were run together from the contract at #425, with l9-deploy's own bootstrap steps and made-up keys: Graphiti became healthy and answered under its container name, and the model returned 1024 dimensions. Before that, with the same configuration and the real DeepSeek service, two made-up facts were stored and found again by reworded questions.

The embedding model was tried on 184 distinct real facts with 24 reworded questions: the right fact came first for 15 and in the first ten for 18. Matching words alone gave 4 and 15.

## Compatibility

`MEMORY_SCHEMA_VERSION` stays 2.2.0, the store schema stays at version 9, the control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.13` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet, and the deploy is a separate run through `release-dispatch.yml` and l9-deploy.
- The release-class analysis that decides runs on the tag. The offline scan above is evidence, not that result.
- It does not claim that search by meaning finds the records already stored. They reach the graph only through `rebuild-projection`: one small namespace first, to measure the cost, and the rest on the founder's word.
- The model's download by its container on the server is not proven until the deployment. The same file was downloaded with the same server elsewhere, and its checksum matched the published one.
