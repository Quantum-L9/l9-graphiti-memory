<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.1.0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.1.0
updated: 2026-11-21
/L9_META -->

# l9-graphite-memory 3.1.0 release admission

Admits package `3.1.0` for publication and for the hosted carrier deploy. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move `v3.0.0` or `v3.0.1`.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.1.0` |
| Admitted source | `16491abad7e52f7d84f5a97c56101c314750d7cc` |
| Merged pull request | https://github.com/Quantum-L9/l9-graphiti-memory/pull/145 |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` |
| Wheel | `l9_graphite_memory-3.1.0-py3-none-any.whl` |
| Wheel sha256 | `041fa1f1cb7497c6a48a1f6d02ab0240f6bebf2ea5a8e74be5637eaa6ed2b62a` |
| Sdist | `l9_graphite_memory-3.1.0.tar.gz` |
| Sdist sha256 | `93cf42dfa3000027c403262cb150ec3a67b3c9580ea419acb86996c90f1b6b3c` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.1.0`, annotated, not yet created; to be created on the admitted source |
| Source CI | https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/44945574171 |

## Why this release

`v3.0.1` (`96ed99e`) predates the authorization work merged to `main` on 2026-11-19 and 2026-11-20. The hosted service still runs 3.0.0 code, and on 2026-11-21 it:

- refused the provisioned `l9-memory-hooks` client-credentials token with `401 invalid_token`;
- denied the operator subject every repository outside a hand-typed nine-namespace list.

3.1.0 is the first tag that carries:

- ADR-107: the derived `@l9-repositories` grant token;
- ADR-108: the envelope-bound hook principal;
- `dot-github` as the canonical namespace for the `.github` repository;
- the known-failure fixes listed in `CHANGE_SUMMARY.md`.

Tracking issue: https://github.com/Quantum-L9/l9-graphiti-memory/issues/146.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run at the admitted source with a clean working tree. Each run below produced both digests above:

- Release coordinator, Python 3.13.18, zlib 1.3: `reproducible-artifacts: PASS: artifact set is canonical`.
- Release coordinator, a separate interpreter, Python 3.12.13, zlib 1.3.2: identical bytes, `PASS`.
- CI `validate (3.12)` on the source CI run above (job 136972023614), Python 3.12.16, zlib 1.4: identical bytes.

## What this record does not claim

- No `v3.1.0` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published or deployed yet. `publish.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment approves the run. The hosted carrier deploys only through `release-dispatch.yml`, whose profile admits only `refs/tags/v3.1.0`, after the protected `production` environment approves.
- The hosted service still reports package `3.0.0`.
- The operator grant is unchanged. It moves to `@l9-repositories` only after 3.1.0 is live (Cursor-Governance `ops/secrets/provision_memory_operator_grants.py`, which refuses earlier).
- The graph-qualification small model `gpt-5.6-luna` is not yet proven to return the log-probabilities the reranker uses (ADR-093 amendment 2026-11-21). The next live run proves or refutes it.
- SonarCloud Automatic Analysis failed on #145 as on every recent pull request. Its cause sits behind SonarCloud login and is UNKNOWN here (issue #146).
- The residual items in `release-work/remaining-proof-classification.json` on the admitted source stay as classified there.
