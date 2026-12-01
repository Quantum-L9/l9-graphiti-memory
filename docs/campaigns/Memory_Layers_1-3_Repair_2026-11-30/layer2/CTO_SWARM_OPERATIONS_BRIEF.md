# CTO and swarm operations brief: memory Layer 2 repair

Governing contract: `governance/cto-mode/MODE.yaml` (`operating_protocol`, as
loaded on 2026-11-22; technical-coordination composition digest
`sha256:9c159475edeb9a71b50242f51169675a8badd8a897ea9bf83fdda3eb236c6df4`).
Nothing here grants authority.

## 1. How the campaign ran

| Duty              | How it ran                                                                                                                                                                                                                                       |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Verification      | CTO verified four audits itself against `16491ab` (source reads, SQLite probes, supplied regression tests) before any launch; operator approved D1–D4 after an example-per-decision explanation                                                  |
| Lane design       | 4 lanes planned (X extraction, M maintenance, R retrieval/readiness/graph, P projection erasure); P and R-04 gated on Layer 1 merges; disjoint paths, no stacking                                                                                |
| Pool              | 3 agents launched in one sitting via `cto_mode.py launch-spec` (rendered child prompt verbatim, Cursor-Governance source, lane repo via `add_repo`); Lane P and R-04 later assigned to idle agents by `CTO ASSIGN` / `GATE`; no further launches |
| Collision control | Layer 1 file map extracted from the Layer 1 CTO transcript before launch; `git merge-tree` probes against every open Layer 1 and Layer 3 PR at each check-in; Layer 1 CTO cleared Lane P's exact hunks before its GATE                           |
| Integration       | CTO built `main + #152 + #155 + #156` with `merge-tree`/`commit-tree`, ran the full suite in a disposable git checkout (2,552 → 2,568 → 2,807 passed as main moved); verified R-04 tests fail at base (6/7) and pass at head                     |
| Merge             | Not by this CTO: the Layer 1 CTO ran the merge train for layers 1–3 on the operator's instruction (#152, #155, #156 on 2026-11-24; #183 the same day)                                                                                            |
| Wake-ups          | `send_later` check-ins every 20–40 minutes; three-idle stop observed once (parked 2026-11-22 23:39)                                                                                                                                              |

## 2. Pool record (at close, 2026-11-30)

| Agent | Session                            | Lanes                       | Work                                                                        | State                                                                                          |
| ----- | ---------------------------------- | --------------------------- | --------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| L2-x  | `session_013kCcgMNQgMJpA8TketBRRK` | X; then P                   | #155 merged; Lane P on `l2-p/projection-erasure` merged as #193 (`1c18d4f`) | Stood down after Lane P merged; archived once it confirms nothing unpushed                     |
| L2-m  | `session_013kCcgP2vxKgfS22YpurkTU` | M; then L2-CI-MV2 (retired) | #152 merged; local `b885546` redundant with #157                            | **Holding, not assignable** (unpublished commit); archive after the operator rules on the drop |
| L2-r  | `session_013kCcgNhc7C3nubtXzxRQrX` | R; then R-04                | #156, #183 merged; nothing unpushed                                         | **Archived** 2026-11-30                                                                        |

## 3. Operator approval cost

Operator interactions, from this session's transcript: campaign kickoff and three
audit deliveries; D1–D4 explanation request and approval; make-v2 owner choice
(a); one "anything unfinished?" query; one resume after an accidental archive of
this CTO session. Cross-session operations needing no operator approval: 3
`create_session`, about 40 `send_message` (lanes, Layer 1 CTO, CI-Core architect),
about 20 `send_later`, 1 `archive_session`.

## 4. Proposed amendments

- **A1. Stall detection is part of the check-in.** A child whose last result is an
  `api_error` (usage limit, overload) is a blocker the operator hears about at the
  next check-in, with the reset time; it never counts as idle. (See friction F1.)
- **A2. Preserve before stall.** Child prompt adds: after any commit, if the lane is
  not yet publishable, push it to the preserved-ref namespace so a container loss
  cannot erase it. Requires the governance hook in friction F1.
- **A3. A cross-campaign file release is a two-party record.** The releasing CTO
  forwards its child's `CTO-STATUS: stood-down` line; intent alone does not release
  files. (Friction F3.)
- **A4. Cross-CTO coordination worked best with one merge-train owner.** The Layer 1
  CTO acting as merge authority for layers 1–3, with each layer CTO supplying audited
  PR number + head SHA + file list, removed all merge approvals from layer CTOs.
  Record this as the default when campaigns share one repository.
- **A5. A relayed operator instruction to archive is confirmed against the
  finish-and-push rule before acting.** This session archived only a child with no
  unpushed work and no open PR; the two others stayed open with their state
  reported.
