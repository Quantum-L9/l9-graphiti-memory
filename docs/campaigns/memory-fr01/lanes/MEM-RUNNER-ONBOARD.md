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

## REMEDIATION R1 (mem-conv-12-10)

Brief-SHA256: 1cc633778a8ed04a2be41683e7603f6cee53e8702dd10eba5589d0d783d7a115

The CTO brief, verbatim (the digest is over exactly these bytes):

````markdown
Brief-Kind: builder

# Lane MEM-RUNNER-ONBOARD-R1 — bring l9-graphiti-memory#315 current with the shipped 3.4.7 (remediation)

Campaign: mem-conv-12-10 (Convergence Day 2026-12-10, sub-CTO MEMORY session_01X2K62JGXC5EbPGMKJzDqH8).
Repository: Quantum-L9/l9-graphiti-memory (write). You ADOPT the existing PR #315
(branch `agent/mem-runner-onboard/MEM-RUNNER-ONBOARD`, head ea73ceda71d009e5f66263d231cac95b56c07f2b);
its original builder has stood down. One PR per lane: never open a second PR.

Operator mandate (binding): ARCHITECTURE FROZEN. NO NEW FEATURES. NO PEC (Claude Code only). Diagnose first;
decide what source, evidence and recorded decisions determine; escalate only what needs operator authority.
ACTIVE AUTONOMY DIRECTIVE (L9-AUTONOMY-001..003) applies.

## Defect this lane removes (CTO integration verification)

#315's base is eeec36cb. Since then main shipped 3.4.7 (f7e3df4 carriers, #316 receipt
`docs/receipts/l9-memory-release-3.4.7.md`, tag v3.4.7, GitHub Release v3.4.7 created by release.yml on
2026-12-10): `pyproject.toml` at main reads 3.4.7. #315 adds `.l9/release.json` with
`version_authority: pyproject.toml` and a CHANGELOG.md whose newest section is 3.4.6. Its own lane spec
(`docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md`, scope amendment) settled "no 3.4.7 section" only
because main's tip was 3.4.6 then. That premise no longer holds, and the PR's CI never ran on the merged tree.
The spec's merge precondition ("MUST NOT merge before v3.4.7 has shipped through release.yml") is now met.

## SPEC

Lane spec file the PR carries: append a `## REMEDIATION R1 (mem-conv-12-10)` section to
`docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md` containing this brief verbatim and a
`Brief-SHA256: <sha256 of this brief>` line. Do not alter the original text above it.

1. Merge `origin/main` into the PR branch (a merge commit; never rebase, never force-push).
2. Add a `## 3.4.7 - <date>` section to CHANGELOG.md, newest first, in the engine's format, built only from
   recorded sources: the annotated tag v3.4.7's creator date, `docs/receipts/l9-memory-release-3.4.7.md`,
   `docs/campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md`, `CHANGE_SUMMARY.md`. Nothing invented.
3. Re-run the trial plan at the merged tip inside a Python 3.12 Docker container (operator rule):
   `make -C "$HOME/.cursor-governance" release WS=<checkout> DRY_RUN=1` (or the pinned engine the same way).
   Never `DISPATCH=1`. If Docker is unavailable, report that as CTO-BLOCKER, do not substitute a host run.
4. Update `docs/campaigns/memory-fr01/MEM-RUNNER-ONBOARD/REPORT.md` with the 3.4.7 date source and the new
   dry-run output and exit code, verbatim.

Acceptance criteria:
- The PR head contains origin/main (GitHub mergeable_state `clean`, not `behind`).
- CHANGELOG.md's newest section is `## 3.4.7 - <date>` with the date traced in REPORT.md to a recorded source.
- The dry run at the merged tip is quoted with its exit code; it must not propose tagging 3.4.7 again
  (`work_pending: false` or equivalent). If it does propose a 3.4.7 release, STOP and report CTO-QUESTION with
  the output verbatim.
- Every check on the PR's live head is green (fix-first); the repo-native suites `validate (3.12)` and
  `check_recursive_alignment` pass.
- No file outside WRITE PATHS changes.

## WRITE PATHS

- `CHANGELOG.md`
- `docs/campaigns/memory-fr01/lanes/MEM-RUNNER-ONBOARD.md` (append only)
- `docs/campaigns/memory-fr01/MEM-RUNNER-ONBOARD/REPORT.md`
- (the merge commit of origin/main itself)

## PUBLISH

Commit with explicit pathspecs on the PR branch, then `l4_local.py begin --contract-id MEM-RUNNER-ONBOARD-R1`,
`l4_local.py authorize-release` and, as a separate call, `PR_REMEDIATE=0 make pr` (it updates the open PR #315).
Subscribe to #315, drive every check green, then report `CTO-STATUS: ready-to-merge
Quantum-L9/l9-graphiti-memory#315 <head>` and `CTO-STATUS: idle`. Never merge.
````
