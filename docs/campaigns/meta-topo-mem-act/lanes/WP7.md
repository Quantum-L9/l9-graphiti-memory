# WP7: safe Memory release autonomy (extends REL-SAFE #366)

Campaign meta-topo-mem-act, CTO directive MC-A256 (Founder-approved scope
amendment). CTO session_013kCcgNL9XYYGMqHLiZe3DR. Repository
`Quantum-L9/l9-graphiti-memory`, stacked on REL-SAFE #366 (`f011f6d2`): the
ADR-0052 footprint check refuses new files on #366 itself.

## Brief (as relayed)

> Establish and prove with tests: trusted source identity; exact-subject release
> qualification; authorized tag creation and main-bound publication;
> least-privilege App permissions; environment and ruleset configuration,
> prepared as code or docs (applying it is the Founder's); replay and
> duplicate-publication safety. Remove the recurring manual approval only once
> those conditions hold, shown by tests in the PR. Acquire no credentials and
> change no production authorization.

## Observed before the change (read-only)

- The recurring approval is the `release` environment: stale run 47211002354
  (`publish.yml`, `workflow_dispatch` on `v3.4.3`, 2026-12-03) is `waiting` with
  one required reviewer (User) and `wait_timer` 0.
- No tag ruleset exists. The only ruleset, 21895545 "L9 canonical CI required",
  targets the default branch, so anyone with push rights can create `v*` tags.
- Environment settings are not readable through this session's proxy (HTTP
  403): `release-tag`'s existence and branch policies are UNKNOWN.

## Conditions and where each is proved

| Condition | Code | Test |
|---|---|---|
| Trusted source identity | tag ruleset in `.github/release-governance.json`; tag-author check in `scripts/require_release_tag_on_main.sh` (`RELEASE_TAG_APP_SLUG`) | `test_release_governance.py` (3 breaks), `test_release_tag_main_binding.py` (author admitted / refused / unverified) |
| Exact-subject qualification | `publish.yml` binding → build of the tag's own commit → admission of that commit → receipt digests → upload; container admission at `GITHUB_SHA` | `test_release_governance.py`, `test_release_environment_gates.py`, `test_release_idempotency.py` |
| Authorized tag creation, main-bound publication | REL-SAFE: `release-tag` environment, default-branch guard, App token only writer; tag-on-main binding in both publishers | `test_release_tag_main_binding.py`, `test_release_governance.py` (2 breaks) |
| Least-privilege App | token `permission-contents: write` only, this repository only; job token `contents: read` + `actions: write`; declared App `contents: write`, `metadata: read` | `test_release_governance.py` (2 breaks) |
| Environments and ruleset as code | `.github/release-governance.json`: `release-tag` main only; `release` tags `v*.*.*`/`client-v*` only, no reviewers; tag ruleset | `test_release_governance.py` (2 breaks) |
| Replay and duplicate-publication safety | per-tag publish group shared by tag push and dispatch, never cancelled; `skip-existing` behind the admitted-bytes check; tag creation never forced | `test_release_idempotency.py` (8 scenarios), `test_release_concurrency.py`, `test_release_governance.py` (2 breaks) |
| Approval removable only when all hold | `check_release_governance.py` refuses a reviewer-less `release` while any condition fails, and fails closed on an undeclared one; `--live` fails on MISSING/UNKNOWN | `test_release_governance.py` |

## Tracking

| Stage | State |
|---|---|
| implemented | yes, this PR |
| verified | locally: 110 release tests pass (17 new governance, 4 new author cases); `actionlint`, `shellcheck`, `validate_adrs.py` clean. CI: see the PR |
| merged | no (Founder) |
| released | no: no Memory release has run through the new path |
| deployed | no: the declaration is not applied (Founder) |
| qualified | no: `check_release_governance.py --live` fails today (tag ruleset MISSING, environments UNKNOWN) |
| consumed | no: the approval is still required on `release` |

- **Implementation reused:** REL-SAFE's tag binding script and tag job; the
  existing receipt admission (`verify_release_admission.py`,
  `release_receipt_check.py upload`) and idempotency suite; the
  `actions/create-github-app-token` pin Core already uses.
- **Missing seam:** GitHub's environment and ruleset settings are not code. The
  declaration plus `--live` read-back is the seam; applying it stays the owner's.
- **PRs and revisions:** REL-SAFE #366 `f011f6d2`; this PR stacked on it.
- **Dependencies:** #366 merged first (stack order); the owner's setup (packet).
- **Consumption witness:** the first release after the owner removes the
  reviewer: `publish.yml` runs without a waiting deployment, the tag's author is
  `<slug>[bot]`, and `check_release_governance.py --live` passes.
- **Recurring work eliminated:** the per-release human approval of the
  `release` environment (one waiting deployment per release, and every
  re-dispatch), plus the stale-run cleanup it causes.
