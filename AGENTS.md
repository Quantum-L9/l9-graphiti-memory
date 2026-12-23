<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: AGENTS.md
layer: repository
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-07-27
/L9_META -->

# AGENTS.md

## Repository law

Read `docs/adr/README.md` before changing contracts, authorization, storage, MCP tools, temporal semantics, or release workflows.

## Sacred behavior, not sacred files

No file is immune from correction. These invariants are protected:

1. MemoryService is the canonical control plane.
2. Caller identity is server-derived.
3. Canonical persistence is atomic and evidence-bearing.
4. Valid time and transaction time remain distinct.
5. Graph and semantic systems are projections.
6. No direct store/provider write bypass. Canonical store mutations require the MemoryService-issued write capability at run time and are gated by the release-blocking bypass scanner; the capability is a process-local defense-in-depth control, not an OS privilege boundary (ADR-036).
7. No secret persistence in generated config.
8. No release claim without executable validation.
9. Client instantiation flows through `client_config`; no ad hoc MCP config edits.
10. No instantiation claim without a passing `client cursor verify` probe receipt.

## Change requirements

Every material change includes:

- contract impact
- migration impact
- exact wiring path
- tests or validation
- ADR update when a decision changes
- rollback condition

Run `bash scripts/validate_release.sh` before proposing a merge. `make validate` runs it after `make check` and the active-memory tests, as CI's `validate` job does; `make setup` syncs the locked environment first. The root `Makefile` is Core's generated `make-v1` facade (`Quantum-L9/l9-ci-core`), byte-for-byte; repository recipes belong in `Repo.mk`.

<!-- BEGIN L9 FORMATTER OWNERSHIP (generated — do not edit) -->

## Formatter ownership

Workspace class: `biome_default` — Default for every governed workspace: Biome owns JS/TS/JSON, VS Code JSON language features owns JSONC (the Biome extension cannot format jsonc), Ruff owns Python, Prettier owns Markdown (format-on-save off so governance docs do not churn).

Exactly one formatter owns each language. Do not reformat a file with a tool other than its owner, and do not add config for a competing formatter: the result is a diff that churns on every save.

| Languages | Owner | Note |
|---|---|---|
| `javascript`, `javascriptreact`, `typescript`, `typescriptreact`, `json` | **biome** | bound by the governed IDE profile |
| `jsonc` | **vscode-json** | bound by the governed IDE profile |
| `python` | **ruff** | bound by the governed IDE profile |
| `markdown` | **prettier** | bound by the governed IDE profile |

Generated from `environment/ide/policy.json` in the governance clone by `ops/scripts/adapters/agentdocs.sh`. Edit the policy, not this block.

<!-- END L9 FORMATTER OWNERSHIP -->

## Correction — repository execution facade is make-v2 (2026-11-22)

The "Change requirements" section above names the root `Makefile` as Core's
generated `make-v1` facade. Since ADR-104's 2026-11-22 amendment it is Core's
generated `make-v2` facade (`Quantum-L9/l9-ci-core`
`tools/l9_repo/facades/make-v2.mk`), still byte-for-byte, and repository
recipes still belong in `Repo.mk`. `make-v2` adds `make test-fast`, the bounded
pull-request selection Core's required check runs; `make test` remains the
whole suite.

## Correction — what to run before a merge (2026-12-22)

The "Change requirements" section above says to run
`bash scripts/validate_release.sh` before proposing a merge, and that
`make validate` runs it. Neither holds any more (issue #404, ADR-104 amendment
2026-12-22). Before proposing a merge, run `make validate`, `make check` and the
tests that own the change.

- `make validate` checks structure in seconds and runs no test.
- `make check` runs the linters, mypy and the code validators.
- `make test` is the whole suite, active-memory tests included. It is for CI.
- `scripts/validate_release.sh` is the release gate. `ci.yml` runs it nightly on
  main (`make repo-release-validation`) and `publish.yml` runs it for the exact
  released revision. Run it yourself when you change the release path.

`make test-fast` is a bounded selection for local use. No CI event runs it.
