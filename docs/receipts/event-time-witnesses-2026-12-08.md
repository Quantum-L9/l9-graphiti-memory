<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/event-time-witnesses-2026-12-08.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-08
/L9_META -->

# Event time is never replaced by ingestion time (MEM-I3)

Campaign `memory-12-07-26`, lane MEM-I3 (`docs/campaigns/memory-12-07-26/lanes/MEM-I3.md`). Issue: memory#282.

Source examined: `main` at `655e54cb1c4dbc906b007d1a77ff7a04f3e2391e`.

**This lane changes no `src/` file.** Every witness passed on unmodified source, so no product defect was found on the paths named in the brief.

## Did #282 land?

**Yes.** It merged as `9c9635eb592e118828b04f8908a323b40626e52d` on 2026-12-07, titled "fix(projection): forward temporal.valid_from to Graphiti add_memory as reference_time (#282)". It is an ancestor of `main`, 9 commits below the tip.

`git show --stat 9c9635e` lists five files:

| File | Change |
| --- | --- |
| `docs/campaigns/SCU_2026_12_MEMORY/M3_NATIVE_CENSUS.yaml` | 18 lines changed |
| `src/l9_graphite_memory/adapters/graphiti_projection.py` | +2 |
| `src/l9_graphite_memory/transport.py` | +20/−1 |
| `tests/unit/test_transport_reference_time.py` | 145 lines changed |
| `tools/assurance/suite_declared_removals.json` | +12 |

The brief listed four of these. The census YAML is the fifth, and its line counts for the test file differ from the brief's.

What the source change does:

- `adapters/graphiti_projection.py` passes `reference_time=record.temporal.valid_from` on both `add_memory` paths: the JSON body and the rendered text.
- `transport.py` forwards a timezone-aware `datetime` as its `isoformat()`. It refuses a naive datetime, or any non-`datetime` value, before any tool call. It admits `reference_time` as the only optional `add_memory` argument. When the caller gives no event time, it adds nothing.

## Is it released?

**No.**

- Tag `v3.4.5` is the annotated tag object `b53e0137e3e637233409714e033dcf1c2e21d19e`. It points at commit `e2784039bdd65c998af249dea46c3f91cd7ee08f` ("fix(runtime): run readiness probes off the event loop; release 3.4.5"). Source: `git cat-file -t v3.4.5` gives `tag`, and `GET repos/…/git/ref/tags/v3.4.5` returns object `b53e013…` of type `tag`.
- `git merge-base --is-ancestor 9c9635e v3.4.5` fails, so #282 is not in the tag.
- `GET repos/…/compare/v3.4.5...main`: `status: ahead`, `ahead_by: 17`, `behind_by: 0`.
- `GET repos/…/compare/v3.4.5...9c9635e`: `ahead_by: 9`.

The deployed 3.4.5 therefore sends no `reference_time`. Releasing is an operator action and is outside this lane.

## Declared removals in #282

#282 added three entries to `tools/assurance/suite_declared_removals.json`:

| Removed node | Declared reason | Covered event-time behaviour? |
| --- | --- | --- |
| `test_transport_reference_time.py::test_write_forwards_no_reference_time_to_add_memory` | Test defect: it encoded a false contract, that v0.30.2 `add_memory` has no `reference_time`. Replaced by `test_write_without_reference_time_sends_the_five_required_arguments` and `test_write_forwards_tz_aware_reference_time_as_isoformat`. | Yes, but it asserted the wrong side: no event time on the wire. The replacements keep its exact five-argument assertion for writes without an event time, and add forwarding. |
| `…::test_write_time_default_is_distinct_never_a_synthesized_timestamp` | Duplicate, merged. Its assertions are kept verbatim in `test_write_without_reference_time_sends_the_five_required_arguments`. | Yes: the transport never synthesizes a wall-clock `reference_time`. The assertion survives in the named test, which is on `main` and passes. |
| `…::test_write_refuses_a_caller_supplied_reference_time` | Test defect: v0.30.2 accepts `reference_time`. String and naive inputs are still refused by `test_write_refuses_string_reference_time_before_any_tool_call` and `test_write_refuses_naive_reference_time_before_any_tool_call`. | Partly: the refusal of malformed times is retained. The blanket refusal was the defect. |

No event-time guarantee was lost. The "never synthesize a write-time default" assertion is retained, and witnesses (a)–(c) below add end-to-end coverage that did not exist before. `tests/unit/test_transport_reference_time.py` and `tools/assurance/suite_declared_removals.json` are byte-identical to `main` in this PR (`git diff --quiet origin/main -- …`). No removal is declared here.

## The upcaster candidate path

`src/l9_graphite_memory/schema/upcasters.py:32`:

```python
reference_time = raw.get("reference_time") or raw.get("timestamp") or _now_iso()
```

That value becomes both `valid_from` and `source_observed_at` (`:46`, `:49`).

**It is not reachable for a record that carries an event time.**

- **Legacy episode records.** `_now_iso()` is used only when both `reference_time` and `timestamp` are absent or empty. An empty string is not an event time. A naive legacy value is read as UTC (`contracts/temporal.py:46-61`, `coerce_utc`), not replaced.
- **Legacy v1 records** (`v1_to_v2`, `:89-152`):
  - An event time in a nested `temporal` object is kept, because the upcaster uses `setdefault`.
  - A flat top-level `valid_from`, `reference_time` or `timestamp` is never consumed. `MemoryRecord` forbids extra fields, so the read is refused (`ValueError`, extra input not permitted). That is a loud refusal under ADR-035 ("missing paths fail loudly"). The `raw.get("valid_from") or _now_iso()` at `:103` therefore cannot produce a record that carried a flat event time.
  - The `_now_iso()` branch produces a record only when the v1 record has no event time at all.
- **Where the upcaster runs.** It runs on every store read of a row whose `schema_version` is older than current: `sqlite_store.py:793`, `:1553`, `:2105` and `postgres_store.py:936`, `:1875`, through `SchemaRegistry.read_record` (`schema/registry.py:84-85`). Rows written at the current schema are not upcast.

## Witnesses

`tests/unit/test_event_time_witnesses.py` runs offline.

- **Graphiti boundary.** Graphiti is faked only at `HttpMcpTransport.call_tool`. The real `HttpMcpTransport.write` builds the `add_memory` arguments, so the asserted `reference_time` is the serialized wire value.
- **Frozen clocks.**
  - The service and outbox-worker clocks are frozen at `2026-12-08T09:30:00Z`.
  - The upcaster clock (`upcasters._now_iso`) is frozen at `2026-12-08T09:45:00Z`.
  - Every event time differs from both: 2018-01-02, 2019-03-14 and 2024-06-07, all UTC.
- **Delivery path.** Records are written through `MemoryService.write` and delivered by `OutboxWorker.run_once`, the production delivery path.

| Witness | Test (line) | Result |
| --- | --- | --- |
| (a) historical event (2019 `valid_from`) reaches `add_memory` with `reference_time` equal to it. `recorded_at` is the frozen ingestion clock, and the wire time differs from it. | `test_a_historical_event_reaches_add_memory_with_its_own_valid_from` (158) | PASSED |
| (b) two records delivered newest event first (2024, then 2018) each carry their own time. Neither carries the delivery clock or the other's time. | `test_b_records_delivered_newest_first_keep_their_own_reference_time` (179) | PASSED |
| (c) replay: the first delivery fails at the provider, the clock advances 3 days, and redelivery carries the original time. | `test_c_redelivery_after_a_failed_attempt_carries_the_original_reference_time` (201) | PASSED |
| (c) replay: a stored record is re-projected 400 days later and carries the original time. | `test_c_reprojecting_a_stored_record_later_carries_the_original_reference_time` (219) | PASSED |
| (d) legacy episode with `reference_time` or `timestamp`: upcast `valid_from` and `source_observed_at` equal it. | `test_d_legacy_episode_event_time_becomes_valid_from[reference_time\|timestamp]` (247) | PASSED ×2 |
| (d) legacy v1 with a nested `temporal.valid_from` keeps it. | `test_d_legacy_v1_nested_event_time_becomes_valid_from` (263) | PASSED |
| (d) legacy v1 with a flat `valid_from`, `reference_time` or `timestamp` is refused, never given the upcast clock. | `test_d_legacy_v1_flat_event_time_is_refused_never_replaced[…]` (283) | PASSED ×3 |
| (d) a naive legacy time is read as UTC, not replaced. | `test_d_naive_legacy_event_time_is_read_as_utc_not_replaced` (300) | PASSED |
| (d) an upcast legacy event time reaches `add_memory` unchanged. | `test_d_upcast_event_time_reaches_add_memory_unchanged` (309) | PASSED |
| (d) a legacy record with **no event time at all** (episode and v1) gets `valid_from` equal to the upcast clock. Asserted explicitly. | `test_d_legacy_record_with_no_event_time_takes_the_upcast_clock_explicitly[episode\|v1]` (331) | PASSED ×2 |

Run on `main` `655e54c`: `pytest tests/unit/test_event_time_witnesses.py` gave **14 passed**. The nearest group, the witnesses plus `test_transport_reference_time.py`, `test_schema_registry.py` and `test_projection_lifecycle_fidelity.py`, gave **31 passed**.

**Sensitivity check (local, not committed).** I removed the two `reference_time=record.temporal.valid_from,` lines that #282 added to `graphiti_projection.py` and re-ran the witnesses. Witnesses (a), (b), both (c) tests and the upcast-to-wire (d) test **failed: 5 failed, 9 passed**. The file was then restored with `git restore`. The witnesses therefore detect a regression of #282.

## Defects

**None fixed.** No witness failed on the source, so no `src/` path changed.

Two observations remain open. Both are outside the "substitution of an existing event time" question, and both are raised to the CTO rather than fixed here:

1. **A legacy record with no event time gets the read clock, not a write time.** The write-time default for a record with no stated time is defined for new records: `TemporalCoordinates.valid_from` and `MemoryWriteRequest.valid_from` default to `utc_now` (`contracts/temporal.py:69`, `contracts/requests.py:39`). ADR-075 acknowledges it (amendment 2026-11-22: "`valid_from` is the write-time default"; `MemoryRecord` cannot distinguish a stated time from the default). For a legacy row, the upcaster runs on every read, so:
   - `valid_from` is the time of that read, not a fixed write time;
   - for episodes, `source_observed_at` is also set to that clock, an observation that never happened;
   - nothing labels the value as a fallback.

   No ADR or schema document defines a read-time fallback for upcast legacy rows. The witness asserts today's behaviour so that it is explicit, not implicit; it does not endorse it.
2. **A flat v1 record is unreadable.** `v1_to_v2` reads `group_id`, `kind` and `valid_from` but leaves them in the payload, which `MemoryRecord` refuses as extra fields. This loses no event time, since the read fails loudly. Fixing it changes the v1 reader's shape, which is beyond event-time scope.
