# Lane MEM-FIX-CARRY — carried fixes from the #330 and #329 audits (re-scoped from MEM-REL-349)

The governing brief is the re-scope directive (first block). It keeps items C and D of the original MEM-REL-349 brief (second block) and drops items A and B.

Brief-SHA256: 5b33d0f77a85f39fffdb10caaa76f37c8f6a8a061864e80b3336e47337aefedb (re-scope directive block, first line to last, with a trailing newline)
Brief-SHA256: e14ea4b1f46941db1a6d22a5c8cb29fd0afdd1386050cf882812faa311971d6c (original MEM-REL-349 brief block, first line to last, with a trailing newline)

## Re-scope directive (verbatim)

<!-- brief:begin -->
CTO DIRECTIVE (MEM-REL-349 re-scoped; relays master M-DIR-MEM-156). Operator ruling: "no memory release is authorized until you prove to me that all necessary fixes have landed so don't plan or ask to approve one".
- DROP item A (version cut to 3.4.9 and CHANGELOG version section) and item B. No version change anywhere.
- KEEP items C and D as ordinary fix work. Lane is now MEM-FIX-CARRY; lane spec docs/campaigns/mem-conv-12-10/lanes/MEM-FIX-CARRY.md.
  - C1: advisory-lock lock_timeout exemption for init/backfill, with a real-Postgres test.
  - C2: unreachable-host connect_timeout test.
  - C3: the ADR-039 note that StoreError means UNAVAILABLE for CG S1.
  - D: publish.yml concurrency, the no-double-publish test, and release.yml serialized per version.
- Base: if you have not yet merged #332's branch in, do not. Branch from origin/main and publish with plain `PR_REMEDIATE=1 make pr`, no PR_STACK. These fixes do not depend on ADR-111. If you already merged #332's branch, start a fresh worktree from origin/main and cherry-pick only your C/D commits.
- CHANGELOG: an Unreleased entry only, if the repo convention has one. No version header.
- Report `ready-to-merge #<n> <head>`, plus each finding mapped to its test name. I need that row-by-row for a fixes-landed proof.
<!-- brief:end -->

## Original brief MEM-REL-349 (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-REL-349

START EVERY LANE, including one received by CTO ASSIGN, in its own fresh worktree branched from fetched origin/main via bash "$HOME/.cursor-governance/ops/scripts/agent_worktree_start.sh" --agent-id <id> --task-id <lane>, run from the lane repository; never reuse a previous lane's checkout; when make pr or the L4 check refuses on dirt, commit your own paths, regenerate generated churn, park your own scratch with "$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/scripts/scratch_hold.py", and move your commits to a fresh worktree by cherry-pick when the dirt is foreign; never stash, reset, delete dirty files or bypass hooks.

CTO ASSIGN MEM-REL-349

Brief-Kind: builder

# Lane MEM-REL-349 — Memory v3.4.9 release cut, stacked on #332

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY).
Repository: Quantum-L9/l9-graphiti-memory (attach with push).
Master directive M-DIR-ALL-151: prepare this cut on a branch stacked on #332, so the release follows the moment #332 lands.
No auditor exists. A gate refusal is reported verbatim and never bypassed.

## Facts (verified by the CTO)

- 3.4.9 contents on main since v3.4.8 (tag object 3c4f3063 → 493cd290): #325 (lexical prefilter, ADR-039 amendment), #326
  (3.4.8 receipt), #328 (ADR-109 continuations append), #329 (MEM-AUTO-RELEASE), #330 (Postgres bounds), #331
  (MEM-HANG one log line per call). Plus #332 (ADR-111 org namespace `quantum-l9`), not yet on main.
- #332 head `2ae483169a64ff5efde880a79fc3e2d109b9505d` (branch `agent/claude-code/MEM-ORG-NS`) is green and awaits an
  operator merge instruction.
- Precedent: the 3.4.8 cut — #322 (cut) with child #323 (CHANGELOG) and child #324 (protected carriers), then receipt #326.

## SPEC

Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-REL-349.md (this brief verbatim + Brief-SHA256).

Start the worktree from origin/main with agent_worktree_start.sh, as the standard preamble says; no
`L9_TASK_BASE_AUTHORIZED`. Then, as your first commit, run `git merge --no-edit origin/agent/claude-code/MEM-ORG-NS`. That
is the stack; publish with `PR_STACK=auto`, so the PR bases on #332's branch. Never rebase; merge #332's
branch or main forward when they move.

A. Version cut to 3.4.9, following #322 exactly: every non-protected version carrier #322 changed 3.4.7→3.4.8 (find them
   with `git show --stat 493cd290` and the version-consistency test), plus a CHANGELOG `## 3.4.9 - <date>` section
   naming the PRs in Facts.
B. Do NOT touch the protected carriers: Dockerfile:9, Dockerfile:62, .l9/deployment.yaml:8, .l9/deployment.yaml:258.
   They need the operator's APPROVED, which the CTO obtains. They ship as a separate child PR like #324. If the
   version-consistency test fails only on those four lines, that is expected: name it in your status, and do not weaken
   the test.
C. CARRY from the master's AUDIT PASS on #330 (comment 7636800428):
   1. Exempt or lengthen the session `lock_timeout` for the blocking advisory-lock waits in schema init
      (postgres_store.py ~:750) and backfill (~:783), so a slow concurrent initializer cannot fail startup with
      StoreError. Leave the phase-lock snapshot (~:1047) bounded unless the code shows it is also a startup path. Test it
      against real Postgres, as the #330 tests do.
   2. Add a test that connect_timeout against an unreachable host fails within the bound.
   3. Record in the ADR-039 amendment that a lock or statement timeout surfaces as base StoreError, which the CG client
      (CG-HOSTED-HARDEN S1) must treat as UNAVAILABLE. Making the bounds settings, not only constructor kwargs, is
      optional: do it only if small, else record it as a follow-up in the same amendment.
D. CARRY from the master's audit of #329: add `concurrency` to `.github/workflows/publish.yml` (one group per
   version/ref, no cancel-in-progress), plus a test that a GITHUB_TOKEN-triggered run cannot double-publish. Serialize
   `.github/workflows/release.yml` per version.
E. Run lint, mypy, the targeted tests for each change, `make validate`, and CI's bounded selection. Report the full suite
   as NOT RUN (gate), with CI as the result.

Acceptance criteria:
- every non-protected carrier reads 3.4.9, the CHANGELOG has `## 3.4.9`, and the four protected lines are untouched;
- C1 and C2 have real-Postgres tests that fail before the change and pass after it;
- the C3 amendment text is present;
- D's concurrency blocks are present, and the double-publish test passes;
- every required check is green except a version-consistency failure limited to the four protected lines, stated as
  such.

## WRITE PATHS

- the non-protected version carriers #322 changed, and `CHANGELOG.md`
- `src/l9_graphite_memory/adapters/postgres_store.py` and its tests under `tests/`
- `docs/adr/ADR-039-*.md` (amendment only)
- `.github/workflows/publish.yml`, `.github/workflows/release.yml`, and their tests under `tests/`
- `docs/campaigns/mem-conv-12-10/lanes/MEM-REL-349.md`
- Never: Dockerfile, .l9/deployment.yaml, receipts, tags.

## PUBLISH

Fresh wired worktree from origin/main (agent_worktree_start.sh), then merge `origin/agent/claude-code/MEM-ORG-NS`
into it (see SPEC). Scoped commits;
`l4_local.py begin --contract-id MEM-REL-349`; `authorize-release`; then, as a separate call,
`PR_STACK=auto PR_REMEDIATE=1 make pr`. PR_REMEDIATE=1 supersedes the standing `PR_REMEDIATE=0 make pr` finish
(operator ruling: builders fix their own red CI). Subscribe to your PR and fix red CI yourself.

Never run `ff.sh`, override variables, `*_AUTHORIZED` breakglass variables, force flags or gate-skip knobs (M-DIR-ALL-121).
A refusal is reported verbatim as CTO-BLOCKER. Never merge, tag or dispatch. Report
`CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head>` with the lane-spec path, then `CTO-STATUS: idle`.
<!-- brief:end -->
