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
5. Run `bash scripts/validate_release.sh`. The root `Makefile` is Core's generated
   `make-v2` facade (never edit it); `make setup`, `make check`, `make test` and
   `make validate` run the `Repo.mk` leaves that mirror CI's `validate` job, and
   `make validate` includes `scripts/validate_release.sh`. `make test-fast` runs
   the bounded selection Core's required check runs on pull requests
   (`tests/unit`, `tests/regression`, `tests/security`); `make test` stays the
   whole suite.
6. Include migration and rollback notes in the pull request.
7. Test fixtures carry no secret shapes: no `user:password@` URLs, fake secrets
   use `l9-test-placeholder-<purpose>`, and a redaction test builds any real
   token shape at runtime. See the ADR-021 amendment of 2026-12-01; the check is
   `tests/unit/test_fixture_secret_shapes.py`. Never allowlist a scanner finding
   to make a fixture pass.

Direct canonical-store writes outside approved storage internals are rejected by CI. New public modules must have a consumer, entrypoint, or explicit design status.
