# MEM-I9b-R report — b3d8e1c

Commit: `b3d8e1c` — `fix(retrieval): a truncated candidate window is never reported as proven-empty (MEM-I9) (#298)`

PR: #298 (base: main)

## Defect

MEM-AUDIT follow-up findings F1 and F2, re-verified at the commit's parent. File:line references below name the pre-fix state the commit changes.

### F1 — a truncated candidate window with no hit ends COMPLETE (read as proven-empty)

- `src/l9_graphite_memory/retrieval/planner.py:357` — the `else` branch of the status computation leaves `status = OperationStatus.COMPLETE` when no store or strategy failure was recorded, even though the canonical store reported a full (truncated) recency window and the ranked, limit-truncated hit list is empty.
- `src/l9_graphite_memory/retrieval/planner.py:416` — `hits = hits[: request.limit]` is the last decision point before the receipt is assembled. A truncated window that found no match still exits `COMPLETE` with no hit, which consumers read as proven-empty memory even though a match may lie beyond the window.
- `src/l9_graphite_memory/retrieval/budget.py:145` — hydrate sets `status = OperationStatus.DEFERRED if deferred else search.status`, so an empty `COMPLETE` search propagates the same status to hydration.

### F2 — `candidate_window_truncated` cannot say "not reported"

- `src/l9_graphite_memory/contracts/receipts.py:259` — `candidate_window_truncated: bool = False`: `False` meant either "the window was not full" or "nothing was reported".

## Change

### F1 — truncated window with no hit is PARTIAL, never an empty COMPLETE

- `src/l9_graphite_memory/retrieval/planner.py:41` — new constant `TRUNCATED_WINDOW_STORE_KEY = "candidate-window"`.
- `src/l9_graphite_memory/retrieval/planner.py:421-426` — after `hits = hits[: request.limit]`, when `window_truncated and not hits and status is OperationStatus.COMPLETE`, the planner records `stores_failed["candidate-window"]` and sets `status = OperationStatus.PARTIAL`, through the existing `stores_failed` path MEM-I8b uses for refused rows. A truncated window that served hits keeps its status; the field still flags it. No new status and no new field.
- `src/l9_graphite_memory/retrieval/budget.py:145-150` — hydrate inherits the search's `PARTIAL` and appends a "candidate window truncated" warning to its existing `warnings`.

### F2 — "not reported" distinguished from "not truncated"

- `src/l9_graphite_memory/contracts/receipts.py:263` — `candidate_window_truncated: bool | None = None`, where `None` means "not reported". The planner, the only producer, stamps an explicit `True` or `False` on every receipt it produces (`FAILED` and `DEFERRED` included), so the wire never carries `null` from it and a client built against `bool` still validates.
- `tests/regression/test_l1_sto_f01_search_window.py` — `test_search_receipt_truncation_defaults_to_not_truncated` renamed `test_search_receipt_truncation_defaults_to_not_reported`; assertion `is False` changed to `is None` (CTO answer MEM-Q27).
- `docs/adr/ADR-039-retrieval-planning-and-tier-fusion.md` — Proposed amendment recording F1 and F2.
- `tools/assurance/suite_declared_removals.json` — one entry declares the rename as a V-001 removal (MEM-Q28).

## Failing-first tests and their pre-fix failure

The witness suite is `tests/unit/test_mem_i9_truncated_window.py` (new, 190 lines), run over every store backend (in-memory, SQLite, PostgreSQL). The four fail-first tests are:

1. `test_truncated_window_with_no_hit_is_partial_not_empty_complete` — pre-fix failure: a full window that buries the only match ends `COMPLETE` with no hits and no `stores_failed["candidate-window"]` entry, so `assert receipt.status is OperationStatus.PARTIAL` and the `stores_failed` assertion fail.
2. `test_hydrate_over_a_truncated_window_with_no_hit_is_partial` — pre-fix failure: hydrate inherits `COMPLETE` and emits no "candidate window truncated" warning, so both the status and warning assertions fail.
3. `test_every_planner_receipt_stamps_an_explicit_boolean` — pre-fix failure: the truncated no-hit receipt is `COMPLETE`, never `PARTIAL`, so `assert partial.status is OperationStatus.PARTIAL` fails.
4. `test_an_unstamped_receipt_reads_as_not_reported` — pre-fix failure: an unstamped receipt reads `False` (the old default), so `assert unstamped.candidate_window_truncated is None` fails.

The guarding tests (`test_complete_window_with_no_hit_stays_complete`, `test_hydrate_over_a_complete_window_with_no_hit_stays_complete`, `test_truncated_window_with_a_hit_is_not_downgraded`, `test_a_failed_store_read_still_stamps_a_boolean`) pass both before and after, pinning that the change targets only the empty truncated-window case and that complete/partial/failed receipts all carry an explicit boolean.

## Hosted receipt

CI on the PR head (`#298`, `b3d8e1c`) is UNKNOWN until it runs.
