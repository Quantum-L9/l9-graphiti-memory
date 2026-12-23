<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: CONTRIBUTING.md
layer: repository
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-01
/L9_META -->

# Contributing

1. Create a focused branch.
2. Read the ADRs touching your change.
3. Keep adapters thin and route behavior through MemoryService.
4. Add deterministic tests before live-provider tests.
5. Run `make setup`, then `make validate` (structure, no tests), `make check`
   (lint, types, code validators) and the tests that own your change. `make test`
   is the whole suite and `make test-fast` a bounded part of it
   (`tests/unit`, `tests/regression`, `tests/security`). The root `Makefile` is
   Core's generated `make-v2` facade (never edit it); recipes live in `Repo.mk`.
   `scripts/validate_release.sh` is the release gate: CI runs it nightly on main
   and for each release. Run it yourself when you change the release path.
   A pull request runs only the tests your change can affect (ADR-104). If you
   rename or delete a test, declare it in
   `tools/assurance/suite_declared_removals.json`, or the next nightly fails.
6. Include migration and rollback notes in the pull request.
7. Test fixtures carry no secret shapes: no `user:password@` URLs, fake secrets
   use `l9-test-placeholder-<purpose>`, and a redaction test builds any real
   token shape at runtime. See the ADR-021 amendment of 2026-12-01. Never
   allowlist a scanner finding to make a fixture pass.

Direct canonical-store writes outside approved storage internals are rejected by CI. New public modules must have a consumer, entrypoint, or explicit design status.
