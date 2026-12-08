# ADR-029: Temporal Coordinate Model

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-029-temporal-coordinate-model.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-09-04
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Temporal fields appeared under several names across packs: timestamp, reference_time, valid_at, created_at, invalid_at, source time, and transaction time.

## Decision

TemporalCoordinates is canonical: valid_from, valid_to, recorded_at, source_observed_at, superseded_at. All values are timezone-aware UTC. valid_to is exclusive. recorded_at is assigned by the service clock, never trusted from unprivileged callers.

## Alternatives Considered

- Store arbitrary timestamp maps
- Use naive datetimes
- Let providers define interval semantics

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- All persisted datetimes are timezone-aware
- Service owns transaction time
- Interval validation rejects inverted ranges

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Timezone validation tests
- Boundary query tests
- Legacy timestamp upcasters

## Rollback Conditions

Convert legacy timestamps through explicit upcasters and retain raw values in migration metadata.

## Supersedes / Superseded By

Expands ADR-004 with field-level law.

No later ADR supersedes this decision as of 2026-07-21.

## Amendments

**2026-09-04 — the boundary enforces the law.**

The forensic codebase audit (finding F-08) found that nothing enforced "all
values are timezone-aware UTC": request contracts accepted naive datetimes,
SQLite compared the stored ISO text lexically so a `+02:00` coordinate filed
against its UTC neighbours in the wrong order, and the in-memory store raised a
`TypeError` that retrieval swallowed into a FAILED receipt.

`contracts.temporal.require_utc` now rejects naive values and normalises every
aware value to UTC on `MemoryWriteRequest`, `MemorySearchRequest`,
`HydrationRequest`, and `TemporalCoordinates`. `coerce_utc` reads a naive value
already persisted as UTC on `MemoryRecord`, `MemoryStatusEvent`, `ConsentGrant`,
`Provenance`, `EvidenceRef`, and `Confidence`, so rows written before the
boundary existed stay readable. Normalising to UTC makes the stored ISO text
lexically ordered, which is what the SQLite comparisons required all along.

### Read-time fallback for legacy rows (2026-12-08)

**Status:** Proposed. The Memory owner accepts or rejects it by merge decision.
Campaign memory-12-07-26, lane MEM-I3b; operator ruling MEM15. This amendment
appends to the record and changes no line above it.

**Context.**
- `schema/upcasters.py` runs on every store read of a legacy row: a v0.2
  episode or a v1 record.
- It filled missing coordinates and identity from the clock and from
  `uuid4()`, so the same stored row read back differently each time. The
  affected values were `valid_from`, `source_observed_at`, `recorded_at`,
  `created_at`, `transformed_at`, `calibrated_at`, `record_id` and the episode
  `name`.
- The write-time default, `TemporalCoordinates.valid_from` = `utc_now`, is
  defined for new records only (`contracts/temporal.py`; see also the ADR-075
  amendment of 2026-11-22). No contract defined a read-time fallback.
  Ingestion time must never substitute for event time.

**Decision.**

1. *No upcaster reads the clock or a random source.* An upcast is a pure
   function of the stored row (ADR-035). The same row upcasts to byte-identical
   output under any clock.
2. *A legacy row with no event time takes its valid time from its own
   persisted timestamp.*
   - Event time is the episode's `reference_time` or `timestamp`, or the v1
     row's `valid_from`, whether flat or nested in `temporal`.
   - When the row has no event time, `valid_from` is the row's persisted
     `created_at`, else its `recorded_at`.
   - `source_observed_at` is then null: nothing was observed at read time, and
     the fallback is never copied into it.
   - `recorded_at`, `created_at`, `provenance.transformed_at` and
     `confidence.calibrated_at` take the persisted timestamp. When the row has
     none, they take the event time.
   - A v1 row with a partial nested `temporal` keeps every coordinate it
     carries. A missing one is filled by these rules, never left to a model
     default that reads the clock.
3. *A legacy row with neither an event time nor any persisted timestamp is
   refused on read, never fabricated.*
   - The upcaster raises `UnsupportedSchemaVersion` ("no safe migration path
     exists"), an `L9MemoryError`.
   - It propagates out of the stores' `_row_to_record`
     (`adapters/sqlite_store.py`, `adapters/postgres_store.py`, both through
     `SchemaRegistry.read_record`).
   - At the MCP boundary it becomes an `isError` tool failure (`server.py`,
     `tool_error`).
4. *A missing identity is derived deterministically.*
   - A row with no `record_id` gets
     `uuid5(LEGACY_RECORD_ID_NAMESPACE, f"{group_id}\n{original_digest}")`,
     where `group_id` is the episode `group_id` or the v1 `namespace`, and
     `original_digest` is the normalized content's original digest.
   - A missing episode `name` becomes `legacy-<that id>`.
   - `LEGACY_RECORD_ID_NAMESPACE` is `1c2e358b-8a4e-5959-ae68-38478964c9be`,
     which is `uuid5(NAMESPACE_URL,
     "https://github.com/Quantum-L9/l9-graphiti-memory/schema/legacy-record-id")`.
     It never changes.
   - Two rows with the same content in the same group derive the same id. They
     already shared one `idempotency_key` (`legacy:<group>:<normalized
     digest>`), so they were already treated as one record.
5. *Provenance is unchanged.* `provenance.tool` stays `legacy-migration`. No
   field is added.

**Consequences.**
- Reads are deterministic, and an id-less legacy row keeps one identity across
  reads.
- A stored legacy row with no time at all, which previously read back with
  the current time, now fails to read. That is the honest outcome: its time
  is unknown and must not be invented.
- No stored row is rewritten.
- The flat-v1 reader shape is unchanged; that is lane MEM-I8.

**Validation.**
- `tests/unit/test_legacy_upcast_determinism.py` covers:
  - byte-identical upcasts under two frozen clocks;
  - the persisted-timestamp fallback with a null `source_observed_at`;
  - refusal of a row with no timestamp at all;
  - a derived `record_id` that is stable across reads and distinct across rows.
- `tests/unit/test_event_time_witnesses.py` (d) now asserts the refusal in
  place of the previous read-clock fallback.
