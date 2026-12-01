# ADR-021: Testing and Adapter Conformance

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-021-testing-and-adapter-conformance.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-01
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Earlier packs had Python and shell tests that were not invoked by the same runner, stale paths, environment skips, and signature-only checks.

## Decision

Deterministic CI includes unit, integration, regression, and conformance suites. Every RecordStore and ProjectionAdapter implementation must pass shared behavioral tests. Live provider tests are separate and never count as deterministic proof.

## Alternatives Considered

- Rely on smoke tests only
- Skip security tests when environment flags are off
- Maintain backend-specific expectations

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- No release-blocking invariant is skipped
- In-memory and SQLite stores share conformance tests
- Regression tests cover retired paths and aliases

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- pytest strict run
- wheel-installed smoke run
- shell syntax and assurance scanners

## Rollback Conditions

Revert the failing adapter while retaining the shared contracts and tests; no weakening of the conformance suite is allowed.

## Supersedes / Superseded By

Replaces disconnected shell and pytest validation.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment — test fixtures carry no secret shapes (2026-12-01)

Campaign `memory-last-mile-v1`, lane DOC-2-GITLEAKS-FIXTURES (operator request).
The secret scanners on this repository (gitleaks, GitGuardian) stay quiet
because the test tree contains nothing that looks like a credential, **not**
because a finding is allowlisted. Scanner configuration and allowlists are out
of scope for test authors and are not changed to make a fixture pass.

**Convention.**

1. **Fixture URLs carry no credentials.** A URL in a fixture or test has no
   `user:password@` userinfo. A test that needs one (a DSN redaction test, a
   refusal of credentialed URLs) builds it at runtime from separate parts, so
   no credentialed URL appears literally in the source.
2. **One placeholder for a fake secret.** A fake secret value is
   `l9-test-placeholder-<purpose>`, where `<purpose>` is lower-case letters,
   digits and hyphens (`l9-test-placeholder-github-token`,
   `l9-test-placeholder-bearer`). It is obviously fake to a reader and matches
   no scanner rule.
3. **No literal token shapes.** No source file under `tests/` contains a
   literal GitHub token (`gh[pousr]_…`, `github_pat_…`), AWS access key id
   (`AKIA…`, `ASIA…`), Slack token (`xox[abprs]-…`) or JWT triple
   (`eyJ….eyJ….…`).
4. **Real shapes are built at runtime.** A redaction test that must prove a
   real shape is caught constructs it from fragments that are not themselves
   the shape, for example `"gh" + "p_" + "A" * 36` or
   `"AK" + "IA" + "Z" * 16`.

**Check (follow-on).** The mechanical check is a unit test,
`tests/unit/test_fixture_secret_shapes.py`, that scans every text file under
`tests/` for the forbidden literal shapes and credentialed URLs and fails with
`file:line`, with no allowlist. It follows in lane DOC-2B, which first migrates
the existing literals to runtime construction: on 2026-12-01 the test tree held
16 credentialed-URL literals in 10 files and no token-shape literals. Until
DOC-2B lands, this amendment is the convention and review enforces it.

**Rollback.** Revert the amendment; it changes no product code or scanner
configuration.
