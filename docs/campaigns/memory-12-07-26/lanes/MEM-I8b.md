Brief-Kind: builder

# CTO ASSIGN MEM-I8b to pool slot P1 (MEM-CAMPAIGN): per-row read isolation

Authority:
- MEM-Q15, which approved your options (a), (b) and (c).
- The auditor's residual on #291 (comment 7506081703).
- MEM5: no new semantic primitive and no weakened verification.

Base: fresh main. #294 (MEM-I8 part 1) has merged.

## WORK
1. (a) Store port. Add `refused: tuple[RefusedRow, ...]`, where RefusedRow = {record_id, sha256 of the stored record_json}, to RecordPage, SearchCandidateWindow and the list_records return. The SQLite, Postgres and in-memory stores catch a SchemaRegistry.read_record refusal per row, record it as a RefusedRow and keep going.
2. (b) Service mapping, existing receipt fields only:
   - search: status=PARTIAL, with stores_failed["canonical"] naming the refused ids;
   - hydrate: status=PARTIAL, with warnings;
   - list: status=PARTIAL.
3. (c) Snapshot. ports/phase_lock.snapshot_digest includes {record_id, stored_digest} for each refused row, and the store's in-transaction recompute uses the same representation.
4. Witnesses:
   - a namespace with one refused row and N good rows: list and search return the N good rows and report the refusal;
   - the digest changes when the refused row changes;
   - the digest is BYTE-IDENTICAL to the pre-change digest for a namespace with zero refused rows (a pinned fixture value or a computation against the old function);
   - a governed write into a namespace that holds an unchanged refused row does not fail as "namespace moved".
   Cover SQLite, plus Postgres following the existing gated pattern.
5. Write this lane text, with the exact digest rule, as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I8b.md`. If ADR-029 needs a note, append it with status Proposed.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8b.md`
- `contracts/listing.py`, `ports/record_store.py`, `ports/phase_lock.py`, `adapters/sqlite_store.py`, `adapters/postgres_store.py`, `adapters/in_memory_store.py`, `services/memory_service.py` (all under src/l9_graphite_memory)
- ADR-029 (append only)
- New test files under tests/unit and tests/integration. Existing tests stay unchanged; ask before changing any.
- `src/l9_graphite_memory/retrieval/planner.py`, for the search mapping only (added by CTO answer MEM-Q20).

## NON-GOALS
- No change to any MCP or CLI response schema. RefusedRow is an internal port type only.
- No new status value.
- No storage schema change, no migration, no data rewrite.
- No grant, namespace or admission change. No release, no C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8b.md`
- A refused row never fails the whole namespace read and is never silently dropped. Tests prove both for SQLite and for Postgres (gated).
- snapshot_digest is byte-identical for namespaces with no refused rows, and it changes when a refused row changes. Tests prove both.
- Store and service compute the same digest, so an unchanged refused row never produces "namespace moved". A test proves it.
- No MCP or CLI response schema changes. The PR diff touches only the WRITE PATHS.

## PUBLISH
1. Make a scoped commit.
2. Run begin, then authorize-release, as separate calls.
3. Run `PR_REMEDIATE=0 make pr`. Base: main.
4. Subscribe to the PR, repair CI at the root, and resolve every thread.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM23.

---

## Exact rules (builder, 2026-12-08, main `0188a10a`)

### RefusedRow

- `contracts/listing.py` `RefusedRow(record_id: str, stored_digest: str)`. It is
  a frozen dataclass and an internal port type; no MCP or CLI response carries
  it.
  - `record_id` is the row's stored `record_id` column.
  - `stored_digest` is `sha256(record_json.encode("utf-8")).hexdigest()` of
    the stored `record_json` text, byte for byte.
- A row counts as **refused** when `SchemaRegistry.read_record` raises
  `UnsupportedSchemaVersion` or a pydantic `ValidationError`. Any other failure,
  a JSON decode error or a driver error for example, still propagates.

### Where refusals are carried

- `RecordPage.refused` and `SearchCandidateWindow.refused` are tuples that
  default to `()`.
- `list_records` returns `ports.record_store.RecordList`, a `list[MemoryRecord]`
  with a `refused` attribute, so every existing caller is unchanged.
  `ports.record_store.refused_rows(records)` reads it.
- The stores' four read paths decode row by row: the snapshot recompute,
  `list_records`, `search_record_window` and `list_record_page`. Files:
  `adapters/sqlite_store.py` and `adapters/postgres_store.py`, through
  `_decode_rows`, with `record_id` added to those SELECTs.
- The in-memory store holds decoded records and can never refuse, so its
  `refused` is always `()`.

### Snapshot digest

`ports/phase_lock.snapshot_digest(records, refused=())` builds one entry per
item:

- per decoded record:
  `{"record_id", "digest": normalized_digest, "state", "valid_from", "valid_to", "recorded_at"}`,
  exactly as before;
- per refused row: `{"record_id", "refused_record_json_sha256": stored_digest}`.

All entries are sorted by `str(record_id)`, and the digest is
`sha256_text(canonical_json(entries))`.

- **Zero refused rows.** The entry list is exactly the pre-MEM-I8b list in the
  same order, so the digest is byte-identical. In-flight phase locks still
  verify.
- **Changes to a refused row.** Any change to its stored JSON changes its
  `stored_digest`, so the namespace digest changes.
- **Both sides.** The service (`MemoryService._snapshot_digest` over
  `store.list_records(..., limit=None)`) and the store's in-transaction
  recompute (`_require_phase_lock_snapshot`) both pass `refused_rows`. They
  therefore agree, and an unchanged refused row never reads as "namespace
  moved".

### Receipt mapping (existing fields only)

- `memory.list`: `MemoryListReceipt.status = PARTIAL` when the page has a
  refused row (`services/memory_service.py`, `list_page`).
- `memory.conflicts` and `memory.phase_lock`: the digest covers refused rows.
  `ConflictReport.status` stays COMPLETE, because `phase_lock` grants only on
  COMPLETE (`memory_service.py`, `phase_lock`). Marking it PARTIAL would refuse
  every governed write beside a refused row, against constraint 3.
- `memory.search` (CTO answer MEM-Q20): right after `search_record_window`
  (`retrieval/planner.py`), a non-empty `window.refused` sets
  `stores_failed["canonical"]` (`REFUSED_ROWS_STORE_KEY`) to
  `"<n> unreadable stored row(s): <id>, …"`.
  - The receipt becomes PARTIAL through the existing `stores_failed` path.
  - The store itself stays in `stores_succeeded`, because the key is not the
    store's name.
- `memory.hydrate`: hydrate already takes the inner search's status, so it is
  PARTIAL. `MemoryService._warn_pending` adds one warning,
  `"canonical store: <that text>"`.

### Residual (not in this lane's port list)

- Other per-row readers still decode without isolation: `get_record`,
  `find_by_*`, `list_referencing_records`, `list_unprojected_records` and
  `list_expired`.
- **Pagination edge case.** A `list_record_page` page whose rows are all
  refused has no readable last record, so `next_cursor` is `None` and the
  listing stops. The receipt is PARTIAL, so this is visible, but later rows are
  not reached.
