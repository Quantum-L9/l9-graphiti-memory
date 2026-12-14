<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.9.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.9
updated: 2026-12-14
/L9_META -->

# l9-graphite-memory 3.4.9 release admission

Admits package `3.4.9` for publication. The release coordinator prepared this record. It is not a decision until the decision owner merges it on the default branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.9` |
| Admitted source | `2e8f38ed69cd33b81cdf9aad7c323653b743fe12` |
| Admitted source tree | `67021f1f70d9aeaf26f23475f6f6380c2c702624` |
| Merged pull requests | #325, #326, #328, #329, #330, #331, #332, #334, #335, #336, #337, #338, #339, #340, #341, #342, #344, #346, #348, #349, #351, #357, #347 (merged into #352's branch), #352 (3.4.9 cut: version carriers, `CHANGELOG.md` `## 3.4.9 - 2026-12-12`, release notes, deploy runbook, and the operator-approved protected carriers P1–P4; the admitted source) and the pull request carrying this receipt |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.9-py3-none-any.whl` |
| Wheel sha256 | `1c11236ee152a002461094c0231eac05da974273b2e169c1738fc567438cfb0a` |
| Sdist | `l9_graphite_memory-3.4.9.tar.gz` |
| Sdist sha256 | `c0e1db9d47a49b5617c28cb70027999a78e19e6b03609c23f4197597da14acc5` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.9`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.9

`v3.4.8` (on `493cd290`) stays as admitted, and the hosted service runs 3.4.8. Every pull request in `v3.4.8..2e8f38ed` is classified in [`docs/campaigns/mem-conv-12-10/release-3.4.9/RELEASE_NOTES.md`](../campaigns/mem-conv-12-10/release-3.4.9/RELEASE_NOTES.md) and in `CHANGELOG.md` `## 3.4.9`.

- #331 (MEM-HANG) is the operational reason for this release. On 2026-12-14 at 03:20Z hosted 3.4.8 issued a valid hook-principal token in 1.8 s and answered unauthenticated `/healthz` and `POST /mcp` (401) in under 1 s, but an authenticated MCP `initialize` did not answer within 90 s, for both `memory.hydrate` and `memory.search`. That is the failure #331 bounds: `initialize`, `tools/list` and `ping` answer on the event loop, and every tool call, store wait and projection search has a deadline.
- #330, #335, #339, #344: PostgreSQL connect, lock, search and startup-lock bounds, as settings.
- #325, #337: the lexical pre-filter in the store search window, served by a trigram index where `pg_trgm` exists.
- #332, #341 (ADR-111): one organization namespace `quantum-l9`, with `repository` required on writes and multi-namespace reads that filter and report refused namespaces instead of failing whole.
- #357: `memory.record_reuse` advertises the `MemoryReuseEvent` schema for its `event` argument.
- #329, #335, #344: release automation and publish idempotency.

The admitted source is the squash merge of #352. Its tree equals the tree of #352's last head `23d66cf7`, whose pull-request CI passed (`validate (3.12)`, `Analyze (central Core)`, CodeQL, Semgrep, pip-audit, gitleaks and the rest; the coverage-full, nightly, graph-live and full-capability-live jobs are skipped on pull requests). At the time of writing, `origin/main` is the admitted source.

## How the digests were obtained

The repository's single build recipe (`scripts/build_release_artifacts.sh`) was run twice with `SOURCE_DATE_EPOCH=1784592000`, Python 3.13.18 and zlib 1.3, each in its own clean `git clone --no-local` checked out at `2e8f38ed69cd33b81cdf9aad7c323653b743fe12` (tree `67021f1f70d9aeaf26f23475f6f6380c2c702624`), each with its own locked environment kept outside the tree (`uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep`). `git status --porcelain --untracked-files=all` was empty before and after each build. Both runs reported `reproducible-artifacts: PASS: artifact set is canonical` and produced the two digests above; `cmp` reported the two wheels identical and the two sdists identical. Neither run is a CI run; `publish.yml` rebuilds with the same recipe and refuses any other digest.

The receipt checks below were run against this receipt and both builds' artifacts; each exited 0 with `PASS`:

- `python scripts/release_receipt_check.py receipt --receipt-root . --version 3.4.9 --admitted-commit 2e8f38ed69cd33b81cdf9aad7c323653b743fe12`
- `python scripts/release_receipt_check.py assets --receipt-root . --version 3.4.9 --dir <build output>`, once for each build
- `python tools/assurance/verify_release_admission.py --admission-root . --artifact-dir <build output> --version 3.4.9 --source-revision 2e8f38ed69cd33b81cdf9aad7c323653b743fe12 --tag v3.4.9`, once for each build

## Integration evidence

At #352's head (same tree as the admitted source), the release and carrier tests were run locally: `tests/unit/test_record_reuse_schema.py`, `tests/regression/test_release_version_consistency.py`, `tests/deployment/carrier/test_deployment_profile.py`, `tests/regression/test_remaining_proof_classification.py`, `tests/unit/test_release_receipt_check.py`, `tests/regression/test_release_admission.py` and `tests/unit/test_mem_hang_bounds.py`: 217 passed. The full suite ran in CI on #352 (`validate (3.12)` success). The container carrier tests need a built image, so they run in the release-container carrier smoke.

## Compatibility

`MEMORY_SCHEMA_VERSION` stays 2.2.0, the control plane stays `memory-control-plane/v1`, and `ADMISSION_POLICY_VERSION` stays `memory-admission/v4`. Behaviour change (ADR-111): `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close` refuse a request without `repository`. Cursor-Governance sends `repository` on every hook and agent write since CG#2059. The `quantum-l9` grant values in ADR-111 § Grants are operator data applied in the runtime secret store; until they are applied, `quantum-l9` grants nothing and callers keep their per-repository grants.

## What this record does not claim

- No `v3.4.9` tag exists at the time of writing. The tag names the admitted source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on the default branch, the tag names the admitted source, and the protected `release` environment admits the run.
- The hosted service runs 3.4.8. The deploy is a separate run through `release-dispatch.yml` and l9-deploy's `production` approval.
- It does not claim that the ADR-111 grant values are applied, the production-composition proof, or GRAPH-ON qualification.
