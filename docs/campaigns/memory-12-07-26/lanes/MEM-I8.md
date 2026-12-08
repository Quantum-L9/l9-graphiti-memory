Brief-Kind: builder

# MEM-I8 (part 1): v1 reader-shape repair

Assigned to pool slot P1 (MEM-CAMPAIGN). CTO ANSWER MEM-Q15 split the original
MEM-I8 assignment. Part 1, this lane, is the v1 reader shape only. Part 2,
per-row read isolation, is lane MEM-I8b, assigned after this lane merges.

Authority:
- MEM15 Q2: flat v1 records are unreadable. This was the builder's own
  finding in MEM-I3, which the builder restated.
- MEM5: no new semantic primitive and no weakened verification.
- MEM-Q15 (Q4): drop `"valid_from"` from the parametrize list in
  `test_d_legacy_v1_flat_event_time_is_refused_never_replaced`, and declare that
  one removed node.

Base: fresh main. It contains #291 (`8dfbdba`), the deterministic upcasters
with refusal (c).

## WORK (part 1, from the original assignment, step 1)
1. **Reader shape (MEM15 Q2).**
   - Write down the exact flat v1 row shape(s) that are unreadable today. Use
     real field names, with `file:line` for the v1 writer that produced them,
     and put this in the lane spec.
   - Repair the v1 reader in `SchemaRegistry` / `upcasters.py` so those rows
     upcast through the existing ADR-029 path. Keep #291's guarantees: no
     clock, no random source, refusal (c) for a row with no persisted
     timestamp.
   - A flat `reference_time` / `timestamp` stays NOT an event time unless
     ADR-029 says otherwise. If you believe it should be one, ask a
     CTO-QUESTION; don't decide it yourself.
2. **Q4 (MEM-Q15).**
   - Drop `"valid_from"` from the parametrize list in
     `tests/unit/test_event_time_witnesses.py::test_d_legacy_v1_flat_event_time_is_refused_never_replaced`.
     Do not repurpose the case. The `reference_time` and `timestamp` cases
     stay unchanged.
   - Add exactly one `tools/assurance/suite_declared_removals.json` entry for
     that node id: reason "MEM15 Q2: flat v1 valid_from is now readable", with
     `tests/unit/test_v1_reader_shape.py` as the replacement coverage.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8.md`
- `src/l9_graphite_memory/schema/upcasters.py` and the `SchemaRegistry` module
- new test files under `tests/unit/`
- `tests/unit/test_event_time_witnesses.py` (the Q4 parametrize edit only)
- `tools/assurance/suite_declared_removals.json` (the one Q4 entry only)

## NON-GOALS
- Per-row read isolation and the snapshot digest. That is lane MEM-I8b.
- No storage schema change and no migration.
- No data rewrite of stored rows.
- No change to write-time defaults, grants, namespaces or admission.
- No release, no tag, no C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I8.md`
- Every flat v1 shape listed in the spec reads through the upcaster without the clock or a random source, proven by tests.
- The only existing-test change is the Q4 parametrize edit, and it is declared in `suite_declared_removals.json`. The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone. Run `l4_local.py begin`, then
`authorize-release`, then `PR_REMEDIATE=0 make pr`, each as a separate call.
Base: main. Subscribe to the PR, repair CI at the root, and resolve every
thread. Then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never
merge.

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
  `Quantum-L9/L9_Original_Repo`. Its `1.0.0` is a packet-envelope schema version (the legacy inter-node message format), not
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
