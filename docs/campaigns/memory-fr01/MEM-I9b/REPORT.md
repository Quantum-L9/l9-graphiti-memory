# MEM-I9b report — an unread candidate window reports truncation as unknown

Lane spec: [`../lanes/MEM-I9b.md`](../lanes/MEM-I9b.md). Supersedes #305 (red on gate V-001).

## Defect

`src/l9_graphite_memory/retrieval/planner.py` initialised `window_truncated = False`
before calling `store.search_record_window`. When that call raised (a store
error, or a deadline interrupt that defers the search), the value was never
overwritten, so the receipt stamped `candidate_window_truncated=False`: a "the
window was not full" claim about a window that was never read
(L9-UNKNOWN-001).

## Change

- `src/l9_graphite_memory/retrieval/planner.py` — `window_truncated: bool | None = None`.
  It is set only from `window.truncated` after a successful read, so an
  answered read carries the store's explicit `True`/`False` exactly as on
  main, and a read that raised carries `None`. Status, hits, `stores_failed`,
  strategies and `result_digest` are unchanged in every case: the value enters
  no status decision except `if window_truncated and not hits ...`, which is
  falsy for both `False` and `None`, and it is not part of the result digest.
- `src/l9_graphite_memory/contracts/receipts.py` — field comment: a bool for
  every answered read, `None` only when the read FAILED.

## Reversed expectation (MEM-Q32)

`tests/unit/test_mem_i9_truncated_window.py::test_a_failed_store_read_still_stamps_a_boolean`
asserted that a FAILED read still stamps a bool. CTO answer MEM-Q32 reverses
that: on a FAILED read nothing was observed about the window, so any bool is an
unsupported claim. The test is renamed
`test_a_failed_store_read_stamps_no_window_claim`, keeps its FAILED-status
assertion, and asserts `candidate_window_truncated is None` both on the receipt
and in `model_dump(mode="json")`. Every other test in the file is byte-identical
to main, so answered reads (COMPLETE and PARTIAL) are still proven to carry an
explicit bool on the wire by `test_every_planner_receipt_stamps_an_explicit_boolean`.

The rename removes three collected node ids (the `memory`, `sqlite` and
`postgres` backends). They are declared in
`tools/assurance/suite_declared_removals.json` with the MEM-Q32 reason, which is
what #305 lacked and why gate V-001 failed there.

## Evidence (local)

- `pytest tests/unit/test_mem_i9_truncated_window.py`: 15 passed, 7 skipped
  (PostgreSQL backend: no `L9_MEMORY_TEST_POSTGRES_DSN` locally; CI runs it).
- Neighbouring suites touching the window, deadline and planner receipt, plus
  `tests/unit`: 2437 passed, 118 skipped (same PostgreSQL skip reason).
- `ruff check .`, `ruff format --check`, `mypy src/l9_graphite_memory`: clean.
- V-001: `load_declared_removals` accepts the file (no duplicate), and the three
  ids removed relative to `origin/main` are all declared. The full generator
  consumes CI collection logs and was NOT RUN locally.
- Full suite: NOT RUN (gate); CI runs it.
