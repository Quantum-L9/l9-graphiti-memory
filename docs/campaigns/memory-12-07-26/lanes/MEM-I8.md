Brief-Kind: builder

# CTO ASSIGN MEM-I8 to pool slot P1 (MEM-CAMPAIGN): v1 reader-shape repair and per-row read isolation

Authority:
- MEM15 Q2: flat v1 records are unreadable. Your own finding from MEM-I3, which you restated.
- The auditor's residual on #291 (comment 7506081703). Every list and search maps rows through `_row_to_record` with no per-row handling: `adapters/sqlite_store.py:774`, `:870`, `:985`, `:1009`, `:1064`; `adapters/postgres_store.py:957`, `:1200`. So one refused legacy row fails every list, search and snapshot-digest read of its namespace.
- MEM5: no new semantic primitive and no weakened verification.

Base: fresh main. It now contains #291 (8dfbdba), the deterministic upcasters with refusal (c).

## WORK
1. **Reader shape (MEM15 Q2).**
   - Write down the exact flat v1 row shape(s) that are unreadable today. Use real field names, with `file:line` for the v1 writer that produced them, and put this in the lane spec.
   - Repair the v1 reader in `SchemaRegistry` / `upcasters.py` so those rows upcast through the existing ADR-029 path. Keep #291's guarantees: no clock, no random source, refusal (c) for a row with no persisted timestamp.
   - A flat `reference_time` / `timestamp` stays NOT an event time unless ADR-029 says otherwise. If you believe it should be one, ask a CTO-QUESTION; don't decide it yourself.
2. **Per-row read isolation (auditor residual).** A row that `SchemaRegistry.read_record` refuses must not fail the whole list, search or snapshot read of its namespace.
   - Use the store's EXISTING mechanism for reporting an unreadable or quarantined record, if there is one (look at how quarantine and `isError` are already surfaced: #286, `generated_data.py`, `server.py`). A refused row is reported truthfully in the result, never silently dropped.
   - Snapshot digest: the digest must still cover the refused row (for example, by its stored digest). Otherwise a namespace that changed would read as unchanged. Spell out the exact rule in the spec.
   - If no existing mechanism can carry a per-row refusal, STOP and ask a CTO-QUESTION naming the smallest option. Do not invent a new result field or a new status.
3. **Witnesses.**
   - Each unreadable v1 shape now reads.
   - A namespace with one refused row plus N good rows: list and search return the N good rows and report the one refusal.
   - The snapshot digest changes when the refused row changes.
   - Both SQLite and Postgres, or the Postgres-gated equivalent, matching the existing pattern.
4. If ADR-029 needs a note, append it (status Proposed), as #291 did.
5. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I8.md`, together with the shape table from step 1.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8.md`
- `src/l9_graphite_memory/schema/upcasters.py` and the `SchemaRegistry` module
- `src/l9_graphite_memory/adapters/sqlite_store.py`, `adapters/postgres_store.py` (only the read loops named above)
- ADR-029 (append only)
- new test files under `tests/unit/` and `tests/integration/`; existing tests unchanged (if one must change, ask first)

## NON-GOALS
- No storage schema change and no migration.
- No data rewrite of stored rows.
- No change to write-time defaults, grants, namespaces or admission.
- No release, no tag, no C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8.md`
- Every flat v1 shape listed in the spec reads through the upcaster without the clock or a random source, proven by tests.
- A namespace holding one refused row still lists and searches its good rows. The refusal is reported through an existing mechanism, never dropped silently, and this is proven for SQLite and Postgres (or Postgres-gated).
- The snapshot digest changes when a refused row changes, proven by a test.
- No existing test changed without a CTO grant. The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone:
1. Make a scoped commit.
2. Run `l4_local.py begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr` (or `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main.
4. Subscribe to the PR, repair CI at the root, and resolve every thread.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM22.

---

## Step 1 result: flat v1 shape table (builder, 2026-12-08, main `3680ff81`)

**No v1 writer exists. There is no `file:line` to cite.**

- **This repository.** Every store write serialises a current-schema
  `MemoryRecord` (`adapters/sqlite_store.py:586-598`, `_insert_record`). The
  CLI `import` goes through `MemoryService.write` (`cli.py:637-660`). Nothing
  writes a row without `schema_version`.
- **What `1.0.0` means here.** It is only `SchemaRegistry.detect_version`'s
  fallback label for a row with neither `schema_version` nor `episode_body`
  (`schema/registry.py:46-55`).
- **The legacy source.** ADR-033 and `docs/HARVEST_MAP.md:24` name
  `Quantum-L9/L9_Original_Repo`. Its `1.0.0` is a `PacketEnvelope` version, not
  a memory record (`core/schemas/schema_registry.py:99-160` there, read
  read-only under MEM20), and the field `source_observed_at` appears nowhere in
  that repository.
- **What defines the shape.** The only definition of a flat v1 shape is the set
  of keys `v1_to_v2` reads.

Those keys, against `MemoryRecord` (extra fields forbidden), at `upcasters.py`
on `3680ff81`:

| Flat key | Read at (`v1_to_v2`) | Maps to | `MemoryRecord` field? | Readable before MEM-I8 |
| --- | --- | --- | --- | --- |
| `body` | content fallback | `content` | no | refused |
| `group_id` | namespace fallback | `namespace` | no | refused |
| `kind` | class fallback | `memory_class` | no | refused |
| `valid_from` | event time | `temporal.valid_from` | no | refused |
| `valid_to` | | `temporal.valid_to` | no | refused |
| `recorded_at` | persisted timestamp | `temporal.recorded_at` | no | refused |
| `source_observed_at` | | `temporal.source_observed_at` | no | refused |
| `superseded_at` | | `temporal.superseded_at` | no | refused |
| `source` | | `provenance.source` | no | refused |
| `source_id` | | `provenance.source_id` | no | refused |
| `agent_id` | | `provenance.source_agent_id` | no | refused |
| `session_id` | | `provenance.session_id` | no | refused |
| `repository` | | `provenance.repository` | no | refused |
| `confidence_score` | | `confidence.score` | no | refused |

- **Unreadable today:** any v1 row carrying one or more of these 14 keys.
- **Readable today:** a v1 row carrying only `MemoryRecord` fields (`content`,
  `namespace`, `created_at`, nested `temporal`, and so on).
- **Repair (`upcasters.V1_FLAT_KEYS`).** The 14 keys are consumed after they
  are read, and their raw values are kept in `metadata.legacy_payload`
  (ADR-029: retain raw values in migration metadata).
- **Not consumed.** `reference_time`, `timestamp` and any other flat key are not
  v1 fields. They stay in place, so the row is still refused, never
  reinterpreted.
