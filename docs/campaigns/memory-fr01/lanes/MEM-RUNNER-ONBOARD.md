Brief-Kind: builder

# CTO ASSIGN MEM-RUNNER-ONBOARD: onboard l9-graphiti-memory to Core's release runner (config only)

Campaign MEMORY-OPERATIONAL-ACTIVATION. Memory CTO: session_0144YsS1PeqpLHhHQpgMJLRH.
Repository: Quantum-L9/l9-graphiti-memory.
Operator decision, typed in the master session at about 22:45Z: "A for 3.4.7, major_tag yes".

This lane is a release-config prerequisite, not a feature, and it is off the 3.4.7 critical path. Release 3.4.7
ships through the in-repo, receipt-gated `release.yml`. This PR MUST NOT merge before v3.4.7 has shipped that way,
so that the runner never tags 3.4.7 a second time. Say this in the PR body.

## Required change
1. Add `.l9/release.json` with exactly the five fields of Core's closed schema `l9.release/v1`
   (Quantum-L9/l9-ci-core `tools/l9_release/release.schema.json` at the pinned revision in Cursor-Governance
   `ops/config/release-core.json`, 499268ce2b26…), and no other field:
   `{"schema": "l9.release/v1", "adapter": "python-uv", "version_authority": "pyproject.toml",
     "changelog": "CHANGELOG.md", "major_tag": true}`
2. Add `CHANGELOG.md` with one dated `## X.Y.Z - YYYY-MM-DD` section per release, in the exact format the engine
   parses (`identity.changelog_section`). Build it only from the existing release history:
   - annotated tags, and their dates (`git for-each-ref refs/tags --format='%(refname:short) %(creatordate:short)'`);
   - `docs/receipts/l9-memory-release-*.md`;
   - `CHANGE_SUMMARY.md`;
   - `docs/campaigns/**/release-*/RELEASE_NOTES.md`.

   Nothing invented. A release with no recorded date is omitted, not guessed. Each section's text summarizes only
   what those sources state. Cite the source of each date in REPORT.md, not in the CHANGELOG.

   Decide 3.4.7 by the engine's own rule. If `plan` requires a section for the version in pyproject.toml at main's
   tip, and 3.4.7 has no recorded date yet, report that verbatim as a CTO-QUESTION. Do not invent a date.
3. Trial plan, inside a Python 3.12 Docker container (operator rule): run
   `make -C "$HOME/.cursor-governance" release WS=<checkout> DRY_RUN=1` against your branch, or run the pinned
   engine the same way. Quote the output and exit code verbatim in REPORT.md and in the PR body. Never run
   `DISPATCH=1`.
4. `docs/campaigns/memory-fr01/MEM-RUNNER-ONBOARD/REPORT.md` contains:
   - the source of every CHANGELOG date;
   - the omitted releases and why each was omitted;
   - the dry-run output.
5. First commit: this brief, verbatim, as the lane spec at `docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md`.

## WRITE PATHS
- `.l9/release.json`
- `CHANGELOG.md`
- `docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md`
- `docs/campaigns/memory-fr01/MEM-RUNNER-ONBOARD/REPORT.md`

If a repository validator (for example `check_recursive_alignment.py` `ALLOWED_TOP_LEVEL`) rejects a new root file,
report it as a CTO-QUESTION quoting the rule. Do not edit the validator.

## SPEC
Spec file: docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md
- `.l9/release.json` validates against `l9.release/v1` at the pinned Core revision, with exactly the five fields
  and the values above.
- Every `## X.Y.Z - YYYY-MM-DD` section in CHANGELOG.md traces to a dated source listed in REPORT.md. No guessed
  dates.
- `make release DRY_RUN=1`, run in a Python 3.12 container, is quoted verbatim with its exit code.
- No other file changes, and every existing check stays green.
- The PR body states that it must not merge before v3.4.7 ships through release.yml.

## PUBLISH
- Branch from freshly fetched origin/main with `ops/scripts/agent_worktree_start.sh`. Never rebase.
- Make scoped commits with explicit pathspecs.
- Run `l4_local.py begin --contract-id MEM-RUNNER-ONBOARD`, then `authorize-release`. Then, as a separate call, run
  `PR_REMEDIATE=0 make pr`.
- Report `CTO-STATUS: published <pr> <head>`.
- Drive CI green (fix-first), then report `CTO-STATUS: ready-to-merge <pr> <head>`.

## SCOPE AMENDMENT (CTO ANSWER 2026-12-09T23:04Z)
The WRITE PATHS gain `tools/assurance/check_recursive_alignment.py`. The only allowed change there is adding
`CHANGELOG.md` to `ALLOWED_TOP_LEVEL`, as was done for #312. It is not a wildcard, and any other unlisted root
entry must still raise `forbidden top-level entry`. With the 3.4.6 version at main's tip, `plan` reports
`work_pending: false`, so CHANGELOG.md needs no 3.4.7 section. No date is invented.
