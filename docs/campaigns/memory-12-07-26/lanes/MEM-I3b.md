Brief-Kind: builder

# CTO ASSIGN MEM-I3b to pool slot P1 (MEM-ISSUES) — legacy upcasters are deterministic: no clock, no random identity on read

This lane implements ruling MEM15 (your MEM-I3 CTO-QUESTION 1) and the directive "ingestion time never substitutes for event time".

Defects at memory main (re-verify them):
- `src/l9_graphite_memory/schema/upcasters.py` runs on every store read of a legacy row, and its fallbacks change on every read:
  - `reference_time = raw.get("reference_time") or raw.get("timestamp") or _now_iso()` (around :32) feeds `valid_from` and `source_observed_at`;
  - `recorded_at: raw.get("created_at") or _now_iso()` (around :48, :105);
  - `created_at` (around :85, :152 `setdefault`);
  - `record_id: raw.get("record_id") or uuid4()` and `name ... or f"legacy-{uuid4()}"` (around :37-40). A legacy row with no id gets a new identity on each read.
- The write-time temporal default for NEW records is defined at `src/l9_graphite_memory/contracts/temporal.py:69`, citing the ADR-075 amendment of 2026-11-22. No contract defines a read-time fallback for legacy rows.

## WORK
1. Contract: append ONE dated amendment section, "Read-time fallback for legacy rows (2026-12-08)", to the ADR that `contracts/temporal.py:69` cites. It is append-only and has status Proposed. It defines:
   - (a) no upcaster reads the clock or a random source;
   - (b) a legacy row with no event time takes `valid_from` from the row's persisted `created_at` (or `recorded_at`), and `source_observed_at` is null;
   - (c) a legacy row with neither event time nor any persisted timestamp is refused on read with a clear error, never fabricated. Cite where read errors surface;
   - (d) a missing `record_id` or `name` is derived deterministically: `uuid5` over a fixed namespace UUID and the row's stable content digest plus `group_id`. Document the namespace UUID;
   - (e) provenance stays `tool: legacy-migration`, the existing field. No new field.
   If any of these conflicts with an existing contract, write a CTO-QUESTION naming it rather than editing it.
2. Code: implement (a)–(d) in `upcasters.py` only. Remove `_now_iso` and `uuid4` from the upcast paths.
3. Witnesses in `tests/unit/test_legacy_upcast_determinism.py`:
   - the same legacy raw row upcast twice under two different frozen clocks yields byte-identical output;
   - no-event-time rows take `valid_from` = `created_at` and `source_observed_at` = None;
   - a row with no timestamp at all is refused;
   - an id-less row gets the same derived `record_id` on every read, and two different rows get different ids.
   Existing tests stay unchanged. `tests/unit/test_event_time_witnesses.py` (from #285) asserts today's behaviour in its (d) witness. If that witness now fails because the behaviour changed as ruled, that is the one allowed test edit. Update only that assertion, say so in the PR, and cite MEM15.
4. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I3b.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I3b.md`
- the ADR file that `contracts/temporal.py:69` cites (appended section only)
- `src/l9_graphite_memory/schema/upcasters.py`
- `tests/unit/test_legacy_upcast_determinism.py`
- `tests/unit/test_event_time_witnesses.py` (only the (d) assertion, as described above)

## NON-GOALS
- No change to write-time temporal defaults, the v1 reader shape (lane MEM-I8 is separate), storage, migrations, grants or namespaces. No data rewrite of stored rows. No C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I3b.md`
- upcasters.py reads neither the clock nor a random source; two upcasts of the same row under different frozen clocks are byte-identical, proven by a test.
- A legacy row with no event time takes valid_from from its persisted timestamp with source_observed_at null, and a row with no timestamp at all is refused, proven by tests.
- An id-less legacy row's derived record_id is stable across reads and distinct across rows, proven by a test.
- The ADR amendment is appended, has status Proposed, and changes no existing line. The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main (fetch fresh). Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM21. MEM20: read-only attachment is pre-authorized.
