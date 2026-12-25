# ADR-022: Release, Publishing, and Rollback

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-022-release-publishing-and-rollback.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

The prior publish workflow could publish any buildable tag without requiring the full validation suite.

## Decision

Publishing is gated by tests, compile checks, assurance scanners, ADR validation, wheel build, and installed-wheel smoke tests. Tags use semantic versioning. Releases include source ZIP, wheel, sdist, manifest, change summary, and validation report.

## Alternatives Considered

- Publish from a developer laptop after manual checks
- Use mutable latest artifacts
- Treat wheel build success as release proof

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- No tag publish bypasses validation
- Artifacts have SHA-256 digests
- Rollback instructions and migration compatibility accompany every major release

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- CI workflow dependency graph
- Artifact digest verification
- Clean-environment install test

## Rollback Conditions

Reinstall the prior version and restore from the pre-migration database copy; v2 exports remain available for forward recovery.

## Supersedes / Superseded By

Supersedes build-only publishing.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment — exact-release admission gates publication (2026-10-15)

**Decision date:** 2026-10-15 (campaign L9-MEMORY-3.0-PREDEPLOY, finding F2).

### The gap

ADR-094 makes release admission an explicit authority decision bound to the
exact frozen candidate subject set (version, source revision, wheel sha256,
sdist sha256), and `release-work/product-release-binding.yaml` states that
publication requires it and that published digests equal admitted digests.
`publish.yml` enforced neither. Its only human gate is the `release`
environment approval, which names no version or digest and which repository
admins can bypass. It approves a run, not a release.

The gap is observable: PyPI's `l9-graphite-memory` 2.6.0 sdist has sha256
7507070e9eb974bc53df9e3ca90b27755284b99375d8a396b72bbb4cc4e893cc, while
`docs/receipts/l9-memory-release-2.6.0.md` admitted
537ff040a096a5adbc075fa3871cd1099d2bf93315e4ec3b5e5987acb638ff98. The wheel
matches; the published sdist was never admitted.

### Decision

1. Publication requires the admission receipt
   `docs/receipts/l9-memory-release-<version>.md`, the form the 2.6.0 receipt
   established. Its `Package`, `Admitted source`, `Wheel`, `Wheel sha256`,
   `Sdist` and `Sdist sha256` coordinates must equal the version, the published
   commit and the files actually in `dist/`, and the tag must be `v<version>`.
2. The receipt is read from the protected default branch, never from the
   candidate's own tree. The verifier locates it itself from a plain
   `MAJOR.MINOR.PATCH` version and refuses any path that resolves outside that
   checkout, so a candidate's version string cannot point it elsewhere. The admission decision is the merge of that receipt
   under the repository's merge authority; a receipt removed from the default
   branch admits nothing.
3. `tools/assurance/verify_release_admission.py` checks it in `publish.yml`
   after the validated-set proof and before the PyPI step, under the same
   condition as the PyPI step. Any missing, malformed, duplicated or different
   coordinate stops the job before PyPI and prints the observed tuple, which
   admits nothing.
4. The `release` environment approval, validation and reproducible builds stay
   as they are. None of them substitutes for the receipt.

### Consequences

The admitted digests must be the digests of the bytes publication builds. The
sdist is not byte-identical across build hosts (a local and a CI build of the
same commit differed), so the authority admits the tuple the publish job
reports: a first `v<version>` run stops at this gate and prints it; after the
receipt merges, the release is re-run through `workflow_dispatch` with the same
tag, and it publishes only if the rebuilt bytes still match. A runner change
that alters the bytes fails closed.

No new authority, schema or approval is introduced: the authority, the subject
set and the receipt form already exist (ADR-094, the release binding, the
2.6.0 receipt). This amendment adds enforcement only.

## Amendment — one reproducible build recipe for the admitted artifacts (2026-11-14)

**Decision date:** 2026-11-14 (#125).

### The gap

The admission gate of the 2026-10-15 amendment passes only when the receipt's
wheel and sdist sha256 equal the files a workflow builds from the tag. Two
workflows build them independently from a fresh checkout: `publish.yml` and the
`admission` job of `release-container.yml`. setuptools' sdist was not
reproducible: each member carried its checkout mtime and its umask-dependent
mode (0644 or 0664), the build-time members (PKG-INFO, SOURCES.txt, setup.cfg)
carried the build time, and pax records carried both as fractional seconds. The
wheel carried umask-dependent modes. For commit `78d2205` one wheel came with
four different sdist digests (two CI matrix legs, a worktree build, a
`git archive` export build) whose extracted contents were identical. The build
backend also floated: `setuptools>=68` resolved to whatever release was current
at build time. So no receipt written before a run could match the sdist that
run built, the two workflows could not match each other, and the
"admit the tuple the publish job reports, then re-run" consequence above could
not hold either: the re-run rebuilds and gets new bytes. This is also why the
2.6.0 sdist on PyPI differs from the admitted one.

### Decision

1. `scripts/build_release_artifacts.sh` is the single build recipe for the
   release artifact set. `publish.yml`, the `release-container.yml` admission
   job and `scripts/validate_release.sh` build only through it; none calls
   `python -m build` directly.
2. It requires an integer `SOURCE_DATE_EPOCH` (fail closed), builds with the
   exactly pinned backend (`[build-system] requires = ["setuptools==84.2.1"]`),
   then `tools/assurance/reproducible_artifacts.py` rewrites both archives into
   a canonical form: sdist members sorted, mtime = `SOURCE_DATE_EPOCH`,
   uid/gid 0 with empty names, modes 0644 / 0755 by executable bit, no pax time
   records, gzip header mtime 0 and no file name, deflate level 9; wheel entries
   in build order with `SOURCE_DATE_EPOCH` timestamps and 0100644 / 0100755
   attributes. The rewrite proves the member set, types, executable bits and
   bytes unchanged, and the result is checked to be a fixed point.
3. For one commit and one epoch the bytes are identical across checkout time,
   umask and Python 3.10 through 3.13 (proven in #125). Both release workflows
   still build with the same pinned Python, and a contract test keeps them
   equal.
4. setuptools packs the working tree, so the recipe prints the source commit
   and warns, naming the paths, when the tree differs from it; such digests are
   not admissible.
5. The authority obtains the digests to admit before the tag by running
   `SOURCE_DATE_EPOCH=1784592000 bash scripts/build_release_artifacts.sh <dir>`
   on a clean checkout of the release commit. The receipt can then merge before
   the tag is pushed, and the tag-push run publishes in one pass. The two-pass
   sequence of the 2026-10-15 amendment remains valid when the receipt is not
   yet merged at tag time.

### Consequences

Changing the build backend version, the canonical form or the compression
level changes the digests of every later build of a commit; a receipt binds the
recipe of the commit it admits. The admission verifier, its semantics and the
receipt form are unchanged.

### Rollback

Revert the recipe and route the three build sites back to `python -m build`.
The admission gate then returns to the pre-amendment state, in which the sdist
digest cannot be predicted.

### Validation

`tests/regression/test_reproducible_release_artifacts.py`: canonical form on
synthetic archives, an end-to-end build of two copies of the tracked tree
under different mtimes and umasks with identical digests, fail-closed epoch
handling, and workflow contract checks (single recipe, same Python and epoch,
exactly pinned backend).

## Amendment — the merged receipt starts the release (2026-12-11)

**Decision date:** 2026-12-11 (campaign mem-conv-12-10, lane MEM-AUTO-RELEASE;
master CTO answer M-ANS-MEM-43, Option L, relaying the operator).

### The gap

Every Memory release waited on hand dispatches and environment approvals after
the receipt was already merged: `release.yml` by hand, the `release`
environment on `publish.yml`, `release-dispatch.yml` by hand, then the `release`
environment on `release-container.yml`. The merge of the receipt is the
admission (ADR-094, this ADR's 2026-10-15 amendment); every later step only
re-checks it.

### Decision

1. A push to `main` that adds exactly one
   `docs/receipts/l9-memory-release-<version>.md` starts `release.yml`. Its
   `resolve` job takes the version from the file name and the admitted commit
   from the receipt's `Admitted source` row, and
   `scripts/release_receipt_check.py receipt` must accept them. A push adding no
   receipt does nothing; more than one, or a receipt that does not parse,
   refuses. `workflow_dispatch` with `version` and `admitted_commit` stays for
   recovery. The tag, PyPI, Release and verify logic is unchanged.
2. After `verify`, `release.yml` calls `release-dispatch.yml`, which dispatches
   `release-container.yml` on the tag with `environment=production` using the
   run's `GITHUB_TOKEN`, so the container run's actor stays the repository bot
   and never the deployment approver. `release-dispatch.yml` stays dispatchable
   by hand.
3. `release-container.yml` attaches the `l9.deployment-request/v2` document the
   Core container-release action dispatched to the GitHub Release as
   `deployment-request.json`, after checking that it names this repository and
   the tag's commit, so Core's binding dispatcher can re-emit it. `release.yml`
   sets that one file aside before its exact-asset check; any other unadmitted
   asset still refuses.
4. This supersedes the 2026-10-15 amendment's decision 4 only as to the
   approval: the `release` environment stays on `publish.yml` and on the
   `release-container.yml` `release` job by name (the PyPI trusted publisher is
   bound to it), and whether it has required reviewers is the repository
   owner's setting. Admission, validation and the reproducible build stay as
   they are, and none of them is replaced by the trigger.

### Consequences

With no required reviewers on `release`, merging a receipt publishes to PyPI,
creates the Release and requests the production deployment with no further
human action in this repository. l9-deploy's own `production` environment is
outside this repository. A receipt merged by mistake is no longer stopped by a
dispatch that nobody runs: it is stopped only by the checks in decision 1 and
the existing plan, which refuse any state the receipt does not admit.

### Rollback

Remove the `push` trigger from `release.yml` and the `container` job; the
workflow_dispatch path is unchanged. Restoring required reviewers on `release`
restores the approvals without a code change.

### Validation

`tests/deployment/release_automation/test_release_automation_workflow.py` runs
the `resolve` job's own shell against the 3.4.8 receipt with a stubbed `gh`
(one receipt, none, two, an unparseable or refused receipt, a push with no
previous commit, a possibly truncated listing, a manual dispatch) and pins the
wiring. `tests/deployment/release_dispatch/test_release_dispatch_workflow.py`
pins the call; `tests/deployment/carrier/test_release_workflow.py` pins the
deployment-request asset.

## Amendment — release tags are minted and published from main only (2026-12-15)

**Decision date:** 2026-12-15 (campaign meta-topo-mem-act, lane REL-SAFE;
release-autonomy prerequisites B3/H04; C6 audit).

### The gap

The C6 audit classified `publish.yml` and `release-container.yml` UNSAFE. Both
can be started on a tag ref, and a run on a tag runs the workflow file of that
tag. Neither bound the tag to the default branch, so a tag minted on a branch
that never reached `main` would build that branch's code. The receipt check
binds a version and its digests to the default branch's receipt, but it does
not bind where the tag points. `release.yml`'s `tag` job refused a non-default
ref in code, but it minted the tag with the job's own `GITHUB_TOKEN`, which
held `contents: write` and had no environment around it.

### Decision

1. The `tag` job is bound to a new environment, `release-tag`, whose
   deployment-branch policy admits `main` alone. That environment holds the
   tag App's credentials (`vars.RELEASE_TAG_APP_CLIENT_ID`,
   `secrets.RELEASE_TAG_APP_PRIVATE_KEY`). The job's first step still refuses
   any ref but the default branch, before any credential is minted.
2. The tag is written with a single-repository installation token from
   `actions/create-github-app-token` (pinned by commit), scoped to this
   repository and to `contents: write`. The job token drops to
   `contents: read` plus `actions: write`, which it needs to dispatch
   `publish.yml`.
3. `scripts/require_release_tag_on_main.sh` refuses unless the tag is an
   annotated `v<MAJOR.MINOR.PATCH>` tag whose commit `compare` reports
   `ahead` or `identical` against the default branch. It reads every fact
   from the REST API, never from the lightweight, often shallow tag
   checkout. `publish.yml` runs it directly after the checkout, and also
   requires the checked-out commit to be the tag's. `release-container.yml`'s
   `admission` job runs it with the run's commit, before anything is built.

### Consequences

- An App-minted tag fires `publish.yml`'s `push: tags` trigger, which a
  `GITHUB_TOKEN`-minted tag did not, so it starts alongside the explicit
  dispatch. The per-tag concurrency group serializes the two runs, and the
  upload step skips only files PyPI already holds as the admitted bytes, so
  the second run publishes nothing.
- Until the repository owner creates `release-tag` with the `main`-only
  branch policy, installs the App on this repository alone and stores its
  client id and key there, the `tag` job cannot mint a tag. This is a
  deliberate fail-closed state, not a fallback to the job token.

### Rollback

Remove `environment: release-tag` and the token step from the `tag` job, and
restore `contents: write` with `GH_TOKEN: github.token` on the tag step. The
binding script and its two call sites can stay, because they only refuse states
that were never admissible.

### Validation

`tests/deployment/release_automation/test_release_tag_main_binding.py` runs the
real script and the workflow steps that call it against a stubbed `gh`. It
covers an annotated tag on `main`, one `behind` or `diverged`, a lightweight
tag, a tag of a non-commit, a non-release tag name, and a tag on another commit
than the run. It also runs the `tag` job's guard on non-default refs, and pins
the environment, the step order and the token scope.

## Amendment — the release approval is removable once release autonomy is proven (2026-12-15)

**Decision date:** 2026-12-15 (campaign meta-topo-mem-act, WP7, CTO directive
MC-A256; Founder-approved scope amendment).

### The gap

Every Memory release still waits for a person to approve the `release`
environment (required reviewer on the `release` environment; the stale
`publish.yml` run 47211002354 has waited on it since 2026-12-03). That approval
names a run, not a release, so it adds nothing the release path does not already
decide, provided the path itself guarantees what the approval stood in for. It
did not yet: tags could be created by anyone with push rights (no tag ruleset),
and nothing checked who wrote a release tag.

### Decision

1. `.github/release-governance.json` declares the release governance as code:
   the release-tag App (single repository, `contents: write` and
   `metadata: read`), the `release-tag` environment (deployment branch `main`
   only), the `release` environment (deployment refs `v*.*.*` and `client-v*`
   tags only, no required reviewers), and a tag ruleset restricting creation,
   update and deletion of `refs/tags/v*` to that App. The repository owner
   applies it; nothing here grants anything.
2. Trusted source identity: with `vars.RELEASE_TAG_APP_SLUG` set,
   `scripts/require_release_tag_on_main.sh` refuses a release tag whose author is
   not `<slug>[bot]`; `publish.yml` and `release-container.yml` pass it.
3. `scripts/check_release_governance.py` proves six conditions against the
   workflows and the declaration: trusted source identity, exact-subject
   qualification, authorized tag creation and main-bound publication,
   least-privilege App permissions, environments and the ruleset declared as
   code, and replay and duplicate-publication safety. A declared `release`
   environment without reviewers is accepted only while all six hold.
   `--live` reads back, GET only, what GitHub holds, and fails on anything
   missing or unreadable.
4. The recurring approval is removed only by the repository owner, after
   `check_release_governance.py --live` passes. `release.yml` no longer prompts
   for it.

### Consequences

Until the owner applies the declaration (environments, ruleset, App and its
variables), the live check fails and the approval stays: removing it earlier
would rest on guarantees GitHub does not yet enforce.

### Rollback

Restore the required reviewer on `release`. Nothing in the code depends on its
absence.

### Validation

`tests/deployment/release_automation/test_release_governance.py` proves every
condition holds on this tree, breaks each one on a copy (12 breaks) and requires
the checker to fail it and to refuse the approval's removal, and checks the live
read-back. `test_release_tag_main_binding.py` covers the tag-author check.

## Amendment 2026-12-24: the Graphiti MCP server's image is published here

Decision owner: the founder, who approved it in chat on 2026-12-24 ("yes to all", to letting this
repository publish the Graphiti image, so that search by meaning comes back).

### Context

The Graphiti MCP server gives Memory its search by meaning. Its image was built on the old C1 and was
in no registry, so it was lost with that server. Core's container-release was the only OCI publisher
allowed here. It publishes a release of this product and requests its deployment, which does not fit
a supporting server.

### Decision

1. `.github/workflows/graphiti-mcp-image.yml` publishes exactly one other image: the pinned upstream
   server with the reviewed patch and `config.yaml`. It holds no code of this package and no secret.
2. It runs from `main` only, may write packages and nothing else, and requests no deployment. The
   image reaches a server only when `.l9/deployment.yaml` names its digest, through a release.
3. The image is a tag of the package `l9-graphiti-memory`, `graphiti-mcp-<commit>`. l9-deploy pulls
   a supporting container's image without a login. That package is public, and a new one would not be.
4. Everything else stays with Core's container-release. `test_release_workflow.py` admits this one
   workflow by name.

### Consequences

The upstream Dockerfile installs its system packages and tools unpinned, so two builds of one commit
differ. The digest in the contract, not the tag, says what runs.

### Rollback

Remove the workflow and the container from `.l9/deployment.yaml`. Memory then answers from PostgreSQL
alone, as in 3.4.12.

## Amendment 2026-12-24: one publish run per release

### Context

Since 3.4.11 the release-tag App pushes the tag, and a push by an App starts `publish.yml`, which a
push by the job's own token never did. `release.yml` still dispatched it as well, so 3.4.11 and
3.4.12 were published by two successful runs each. The second uploaded nothing, but it repeated the
whole suite, and Core's binding engine pins the release's publish run and refuses to choose between
two. Cursor-Governance therefore stayed on 3.4.10 while 3.4.12 ran on C1.

### Decision

A release that has just created its tag dispatches nothing. It waits for the run that the tag push
started. Only a release that finds its tag already there dispatches `publish.yml`, as before.

### Consequences

If the push starts no run, the `tag` job fails after five minutes. Running the release again finds
the tag and dispatches. A manual second publish of one version still leaves two runs, and the engine
still refuses that.

### Rollback

Restore the unconditional dispatch.
