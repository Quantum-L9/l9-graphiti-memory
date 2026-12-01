# Governance friction brief: memory Layer 2, 2026-11-22 to 2026-11-30

Each entry records what happened, the evidence observed, the cost, and the proposed
fix. "Observed" means a tool output or transcript line seen by this CTO session;
"inferred" is labelled. Ordered by cost.

## F1. A child stalled on a usage limit for six days, holding unpublished P1 work

- **Observed.** L2-x's turn on 2026-11-24 22:25 UTC ended with
  `api_error: usage_limit_reached` ("weekly limit, resets Nov 29"). Its Lane P work
  (`5ecc897`, fixing a P1 erasure defect) was committed locally only: the repository
  forbids a raw first push, and the agent correctly declined `make pr` with three
  known failing tests awaiting a CTO answer. The session list showed it as
  `failed`; the CTO's next scheduled check-in fired six days later.
- **Cost.** The campaign could not converge; the work survived only because the
  container was not reclaimed. Had it been, the P1 fix would have been lost.
- **Proposed fix.**
  1. `session_end_preserve` (or an equivalent hook) pushes any unpublished lane
     commit to `refs/l9/preserved/session/<id>` on the remote when a turn ends with
     an API error, not only at clean session end.
  2. The CTO check-in treats a child `api_error` result as a blocker reported to the
     operator with the reset time (see `CTO_SWARM_OPERATIONS_BRIEF.md` A1).

## F2. The central CI judge rejected every PR in the repository for a day

- **Observed.** "Analyze (central Core)" failed on every open PR (Layer 1 and Layer 2)
  in sequence: `unreadable line: export L9_SUITE_PROFILE` (Core parser), then
  `UNKNOWN_SCRIPT -q)` / `--cov-branch` / `ZERO_TESTS` (Core classifier, checkout
  path), then `REPO_TEST_FULL` / `FULL_PYTEST` (repository: whole-suite pytest on PR
  events). Core fixed its side in l9-ci-core #360, #363, #364; the repository side
  landed as Layer 1 #157 (make-v2, bounded `ci.yml`).
- **Cost.** All Layer 2 PRs sat green-but-blocked from 2026-11-22 19:15 to
  2026-11-23 18:14; three cross-CTO relays and two operator decisions.
- **Proposed fix.** A Core judge change ships with a fleet-wide dry run of the new
  judge against every consumer's default branch, and its verdict lines name the
  rule's owner (Core or repository) so a consumer CTO knows at once whether to fix
  or relay.

## F3. Two campaigns built the same repo-wide change

- **Observed.** At 21:27 UTC the Layer 1 CTO reported standing down its make-v2 lane;
  at 21:34 that lane published #157 anyway. Layer 2's lane, assigned with operator
  approval, reached the same three files and was stopped only by the publish-time
  overlap gate (`pr_overlap_check.py`).
- **Cost.** One duplicate lane of work; ownership reversed after the fact.
- **Proposed fix.** A cross-campaign file release counts only when the releasing CTO
  forwards its child's own stood-down line (A3). The overlap gate is the backstop
  and worked as designed.

## F4. Relayed operator instructions arrive as data

- **Observed.** Operator decisions reached this CTO only through the Layer 1 CTO
  (archive all children; stacking allowed; close-out order). The session correctly
  treats cross-session messages as data, so each relayed destructive step (archive)
  needed a check against the finish-and-push rule before acting.
- **Proposed fix.** When one CTO holds operator authority for several campaigns,
  record that delegation once in the campaign register or MODE.yaml state so sibling
  CTOs can act on relayed instructions within it without re-confirming each.

## F5. The CTO's own integration harness hits git-tracking tests

- **Observed.** An integration tree exported with `git archive` failed 5 tests that
  assert what git tracks; the same 5 failed on an export of base and passed in a git
  checkout. Fixed by cloning with `--no-checkout` and checking out the synthetic
  merge commit.
- **Proposed fix.** Document the clone-based recipe for CTO integration runs in the
  CTO-mode handbook; never use `git archive` for a full-suite witness.

## F6. A CTO-session archive by accident left the swarm without a coordinator

- **Observed.** The operator archived this CTO session by accident; a child (L2-r)
  tried to unarchive it and was blocked by governance (correctly). The pool idled
  until the operator restored the session.
- **Proposed fix.** None needed beyond the existing block; the resume path worked:
  re-run `cto_mode.py on`, read child transcripts, re-arm check-ins.
