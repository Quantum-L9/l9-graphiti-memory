# Governance friction brief: memory Layer 1 campaign, 2026-11-22 to 2026-11-30

Friction met by the Layer 1 CTO while it also ran the Layers 1–3 merge train.
Each entry gives the evidence and the fix proposed. None is binding until a PR
lands it in the rung that owns it.

## F1. The required Core check failed for reasons outside the repository

`Analyze (central Core)` is the only required check (org ruleset). From
2026-11-22 it failed on every PR: first a Core parser gap (`UNKNOWN_SCRIPT`,
`ZERO_TESTS`), then `REPO_TEST_FULL`, `FULL_PYTEST` and `COLLECT_ONLY` judgments
that the repository could only clear by migrating to the make-v2 facade and
bounding its PR test lane (#157). Every lane sat green but unmergeable for about
a day.

Fix: when Core tightens a judge, ship the consumer migration recipe with it and
flag consumers before the tightened judge becomes required.

## F2. Two CTOs claimed the same files under separate operator approvals

Layer 1 lane P and Layer 2 lane M were both given the make-v2 files
(`Repo.mk`, `Makefile`, `.l9/repo-workflow.json`), each "with the operator's
approval". The collision was found only at a publish gate; ownership flipped
twice in 20 minutes.

Fix: a single path-lock register per repository, consulted before any lane is
dispatched, with the collision authority named in it.

## F3. Retargeting a stacked child before its parent merged caused a squash

The CTO's merge watcher squash-merged #161 because the CTO had retargeted the
stacked child #162 to `main`, which hid the stack from `stack_safe_merge.py`.
#162 and #163 had to be republished as #180 and #181.

Fix: `stack_safe_merge.py` should treat any open PR whose head contains the
candidate's head as a stack child, whatever its base, and refuse a squash.

## F4. A usage limit stranded unpushed work in a child container

Layer 2 child L2-x hit its weekly usage limit mid-turn on 2026-11-24 with lane P
committed locally (`5ecc897`) and never pushed. For six days the only copy lived
in that container, and an archive would have lost it.

Fix: children push their branch (not publish a PR) at every green local commit,
so the work survives the container.

## F5. Archiving a session drops its container

Unarchiving the Layer 3 CTO to write this close-out gave it a fresh container;
its scratch registers were gone and had to be rebuilt from the transcript and
GitHub.

Fix: CTO registers live in the governance repository (or memory), not only in
the scratchpad. Never archive a CTO before its end-session brief is published.

## F6. Child questions went unanswered for hours

SVC raised three CTO-QUESTION lines at 19:32Z on 2026-11-23; they were answered
around 01:20Z. The CTO's check-ins read PR state, not child transcripts.

Fix: every check-in greps each child's latest events for `CTO-QUESTION` and
`CTO-BLOCKER` before reading PRs.

## F7. Environment-dependent test

`tests/regression/test_phase6_operator.py` fails from a `/tmp` checkout and passes
from `/root`. The CTO deselected it in integration runs. Still open.

Fix: make the test independent of the checkout path, then remove the deselect.

## F8. Cleanup refused by guardrails

`rm -rf` of a temporary git clone and remote branch deletion are both denied to
the agent. Correct as policy, but the CTO had no sanctioned way to clean up its
own disposable clone.

Fix: a governance helper that removes a disposable clone the session created,
proven by a session receipt.

## F9. Worker restarts dropped pending operator questions

`AskUserQuestion` prompts were lost several times when the worker restarted; the
CTO fell back to plain-text questions.

Fix: host-side; record pending questions so they survive a restart.
