# Governance friction brief: Memory Layer 3, to 2026-11-30

"Observed" means a tool output or log line seen in this session; "inferred" is
labelled. Ordered by cost to the operator.

## F1. A squash merge of a stack parent broke its children

- **Observed.** A retarget removed the stack link of #161, and #161 was squash-merged
  (`036db26`). #162 and #163, stacked on it, went dirty. Lane ADP merged `main` and
  resolved the conflicts to the child side.
- **Cost.** Two PRs re-remediated; a later republish (F2) followed.
- **Proposed fix.** `stack_safe_merge.py` already selects a merge commit for stack
  parents. Make the retarget path record the parent-child link so a parent stays
  recognised as a stack parent after a retarget, and refuse squash in that case.

## F2. gitleaks flagged dummy credentials in test fixtures, in history

- **Observed.** Commit `4153e73` added fixtures holding a dummy Redis URL with a
  user and password. gitleaks failed on it. The lane's safety check refused to
  write `.gitleaksignore`, correctly.
- **Resolution.** Identical trees republished on fresh branches without that commit
  (#180, #181); #162 and #163 closed.
- **Proposed fix.** A repository-level fixture convention (credential-free URLs, or a
  documented placeholder pattern gitleaks already allows) in the memory repo's test
  guide, so dummy values never look like secrets.

## F3. Agent safety checks refused four legitimate CTO actions

- **Observed.**
  1. `.gitleaksignore` write (F2).
  2. `L9_TASK_BASE_AUTHORIZED` combined with `PR_OVERLAP=ignore` for SES. Fixed by
     merging #180 first with a merge commit, then publishing #181 against `main`.
  3. Closing another author's PR (#166). The Layer 1 CTO closed it.
  4. Branch DELETE for `l3/adp-3` and `l3/ses`. Still open; needs the operator.
- **Assessment.** Each refusal was correct. The cost is routing, not risk.
- **Proposed fix.** Document in the CTO-mode protocol which of these the coordinating
  CTO performs (closing a superseded foreign PR with credit) and which always go to the
  operator (destructive branch deletion), so lanes do not discover it by refusal.

## F4. Overlap gate against a frozen foreign PR

- **Observed.** `make pr` blocked on overlap with Cursor PR #166, which nobody was
  going to merge. The Layer 1 CTO cleared `PR_OVERLAP=ignore` for #166 only.
- **Proposed fix.** Let the coordinating CTO record a "superseded by" note that the
  overlap gate reads, instead of a per-publish ignore.

## F5. Flaky Layer 1 test blocked a Layer 3 PR

- **Observed.** #160 `validate` failed on
  `tests/regression/test_l1_sto_f04_postgres_connection_close.py` (race on
  `pg_stat_activity`). Re-running that job alone passed.
- **Closed.** Fixed by Layer 1 STO in #174 (`a5cf163`, 2026-11-24; bounded poll, strict
  assert). See `SESSION_BRIEF.md` §4 item 2.

## F6. Stale scheduled check-ins kept firing after merges

- **Observed.** `send_later` reminders created for in-flight PRs fired after those PRs
  had merged.
- **Proposed fix.** The CTO deletes its own pending check-ins on each merge; add that to
  the CTO wake-up step in `governance/cto-mode/MODE.yaml`.

## F7. Repository-wide CI noise

- **Observed.** SonarCloud runs cancelled repo-wide; "Analyze (central Core)" stayed red
  until #157 landed. Neither was caused by Layer 3 changes.
- **Proposed fix.** None here; owned by Layer 1 / CI. Recorded so the next session does
  not re-diagnose it.

## F8. Container-only test failure

- **Observed.** `tests/regression/test_phase6_operator.py` fails in the cloud container
  and passes in `main` CI. Inferred cause: a `/tmp` checkout assumption.
- **Proposed fix.** Operator decision, already listed in the Layer 1 receipt.
