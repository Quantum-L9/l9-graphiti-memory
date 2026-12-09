# MEM-I8c — `memory.list` cursors advance past refused rows

## Defect (file:line at b3d8e1c)

`memory.list` minted its `next_cursor` from the last *decoded* record of the
page, not the last *scanned* row. This is the pagination edge case MEM-I8b
left residual: a page whose rows the schema registry refuses still has
`has_more`, but no readable last record from which to mint a cursor.

- `src/l9_graphite_memory/services/memory_service.py:2616` — the cursor was
  built from `ListPosition.of(page.records[-1])`, i.e. the last record the
  store managed to decode.
- `src/l9_graphite_memory/services/memory_service.py:2618` — the guard
  `if page.has_more and page.records` forced `next_cursor` to `None` whenever
  the page had zero decoded records.
- `src/l9_graphite_memory/contracts/listing.py:246` — `RecordPage` carried only
  the decoded `records`, `has_more`, and `refused`; it had no field for the
  position of the last scanned row, so a store could not express "advance past
  this refused row".

Consequences at b3d8e1c:

- a page whose rows are all refused (`records == ()` but `has_more`) yields
  `next_cursor = None`, so the listing stops and later rows are never reached;
- a page whose trailing row is refused mints the cursor from the last
  *decodable* row before it, so the next page re-scans the refused row instead
  of resuming after it.

## Change

Committed as the base of this branch (`e659e04`, "pec: in_memory_store output"):

- `src/l9_graphite_memory/contracts/listing.py` — `RecordPage` gains
  `scanned_position: ListPosition | None = None`; a new `ListPosition.from_row`
  normalizes a store row's `(recorded_at, record_id)` to the same UTC position
  as `ListPosition.of`.
- `src/l9_graphite_memory/adapters/sqlite_store.py` and
  `src/l9_graphite_memory/adapters/postgres_store.py` — `list_record_page` now
  selects `recorded_at` and sets `scanned_position` from the last page row,
  decoded or refused (`None` for an empty page).
- `src/l9_graphite_memory/adapters/in_memory_store.py` — `list_record_page` sets
  `scanned_position` from the last record of the page (its records are always
  decoded).
- `src/l9_graphite_memory/services/memory_service.py:2613` — `list_page` mints
  `next_cursor` from `page.scanned_position`, guarded by
  `page.has_more and scanned is not None`.

## Failing-first tests and their pre-fix failure

Witnesses in `tests/unit/test_list_cursor_refused_rows.py` (four tests). The
first three run against SQLite and — where `L9_MEMORY_TEST_POSTGRES_DSN` is set
— PostgreSQL via the existing shared-backend pattern; the fourth pins the
in-memory store. Each fails against the pre-fix code at b3d8e1c:

1. `test_a_fully_refused_page_returns_a_cursor_and_the_next_page_reads_on` —
   pre-fix, `first.next_cursor` is `None` (the `page.has_more and page.records`
   guard is false for an all-refused page), so the assertion fails and the walk
   cannot continue.
2. `test_a_trailing_refused_row_is_not_repeated_on_the_next_page` — pre-fix, the
   cursor is minted from the last decodable row, so the next page re-scans the
   refused trailing row and `second.records == [last_id]` fails.
3. `test_no_refused_rows_mint_the_same_cursor_as_main` — pre-fix,
   `page.scanned_position` does not exist, so the store-side assertion fails
   with `AttributeError`.
4. `test_the_in_memory_store_sets_the_scanned_position` — pre-fix,
   `page.scanned_position` does not exist, so the assertion fails with
   `AttributeError`.

All four pass at the base `e659e04`.

## Hosted receipt

CI on the PR head is UNKNOWN until it runs.
