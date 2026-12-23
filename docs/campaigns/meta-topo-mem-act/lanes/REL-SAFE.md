# Lane REL-SAFE: release autonomy prerequisites (B3/H04)

Campaign meta-topo-mem-act, plan MC-A227. CTO session_013kCcgNL9XYYGMqHLiZe3DR.
Repository `Quantum-L9/l9-graphiti-memory`, base `main` e1cfb838.

## Brief (as relayed)

> release.yml tag job moves to a main-only `release-tag` environment; tags
> minted by a single-repo GitHub App token (App install is Founder-reserved:
> prepare the PR, report what the Founder must install). Tests in
> tests/deployment/release_automation. Bring publish.yml and
> release-container.yml to SAFE (tag ref must be bound to main). Cancel stale run
> 47211002354 only if your permissions allow it as a routine step; otherwise
> report.
>
> Acceptance: tests prove a tag from a non-main ref cannot be minted; publish.yml
> and release-container.yml cannot publish from a tag not on main. All checks
> green at the live head.

## Change

| Path | What |
|---|---|
| `.github/workflows/release.yml` | `tag` job: `environment: release-tag`; job token becomes `contents: read` plus `actions: write`; the tag is written only with an `actions/create-github-app-token@f418cff3` (v3.4.0) token scoped to this repository and `contents: write` |
| `scripts/require_release_tag_on_main.sh` | one REST-only check: an annotated `v<MAJOR.MINOR.PATCH>` tag of a commit that `compare` reports `ahead` or `identical` against the default branch; optionally the run's own commit |
| `.github/workflows/publish.yml` | runs the check directly after the tag checkout, before any build, and requires `HEAD` to be the tag's commit |
| `.github/workflows/release-container.yml` | `admission` runs the check with `EXPECTED_COMMIT=github.sha`, after the annotated-tag check and before the build; `release` already `needs: admission` |
| `tests/deployment/release_automation/test_release_tag_main_binding.py` | executes the real script and workflow steps against a stubbed `gh` |
| `docs/adr/ADR-022-release-publishing-and-rollback.md` | 2026-12-15 amendment: decision, consequences, rollback, validation |

Contract impact: none on the package or its APIs. Migration impact: none. The
exact wiring path is `release.yml` `tag` → `publish.yml` (dispatch, and now also
its `push: tags` trigger) → the binding step. `release-dispatch.yml` →
`release-container.yml` `admission` → the binding step → `release`.

Decisions (lane-local):

- **REST, not the clone.** A tag run's checkout holds a lightweight ref and is
  often shallow, so `git cat-file` and `git merge-base` cannot observe the
  remote. The script reads `git/ref/tags`, `git/tags` and `compare`, as
  `release.yml` already does for the admitted commit.
- **Strict `vX.Y.Z`.** `publish.yml` triggers on `v*`, but only `vX.Y.Z` is
  ever admitted, so anything else is refused before an API call.
- **Fail closed without the App.** No fallback to the job token: until the
  Founder's setup below exists, the `tag` job cannot mint.
- **Double trigger is accepted.** An App-minted tag starts `publish.yml` on push
  as well as the dispatch. Per-tag concurrency and `skip-existing` behind the
  admitted-bytes check make the second run publish nothing (ADR-022 amendment).

## Founder-reserved setup (not done here)

1. Create a GitHub App with repository permission **Contents: read and write**
   only, and install it on `Quantum-L9/l9-graphiti-memory` alone.
2. Create the environment **`release-tag`** with deployment branches limited to
   **`main`** (selected branches; no tags).
3. In `release-tag`, set the variable `RELEASE_TAG_APP_CLIENT_ID` (the App's
   client id) and the secret `RELEASE_TAG_APP_PRIVATE_KEY` (its private key).
4. Recommended: a tag ruleset on `v*` that restricts creation to that App, so a
   person with push rights cannot mint a release tag by hand either.

## Stale run 47211002354

`Publish` (workflow_dispatch on `v3.4.3`, created 2026-12-03) is still
`waiting` on the `release` environment. Cancelling it was refused by this
session's permission layer, so it is left as it is and reported.

## Verification

- `tests/deployment/release_automation`, `tests/deployment/carrier/test_release_workflow.py`
  and `tests/deployment/release_dispatch`: 87 passed locally.
- `actionlint` on the three workflows and `shellcheck` on the script: clean.
- Full suite and `validate_release.sh`: NOT RUN locally; CI runs them.
