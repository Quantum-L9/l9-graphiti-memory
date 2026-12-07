# M2 — Projection Lifecycle Fidelity

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/SCU_2026_12_MEMORY/M2_LIFECYCLE_FIDELITY.md
layer: campaign
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-06
/L9_META -->

**Campaign:** SCU-2026-12-MEMORY
**Milestone:** M2 — projection lifecycle fidelity
**Scope:** observable progression of a canonical record through the projection
derivation, and the failure modes that must not corrupt that progression.

## Objective

Pin the observable progression

```
commit -> delivery -> provider acceptance -> materialization -> retrievability
```

and prove that a provider reply which only *queued* a write is never reported as
materialized. The milestone also covers outbox settlement, ambiguous-outcome
recovery, supersession versus verified erasure, and a projection outage during
which canonical Memory stays usable.

## The progression, in canonical facts

| Stage | Observable fact |
| --- | --- |
| **commit** | `MemoryService.write` persists the record and its `memory.record.project` outbox intent in one transaction; the store reports an outbox backlog of one. |
| **delivery** | `OutboxWorker.run_once` leases and delivers the intent; the backlog returns to zero. |
| **provider acceptance** | `GraphitiProjection._settle_write` accepts only a positive reply: a real locator or the official queued-success message. An error beside a locator is refused (F-001). |
| **materialization** | The projection link's `locator` is a provider-issued episode uuid and `transport_result["pending_ingest"]` is `False`; `confirmed_records` lists the episode. |
| **retrievability** | The provider's strategy returns the record, and canonical search credits it with a `projection` match. |

## A queued reply is acceptance, not materialization

Graphiti's `add_memory` queues the write and answers
`Episode '<name>' queued for processing in group '<group>'` with no episode uuid.
`_settle_write` therefore cannot record a provider locator: it sets
`pending_ingest` and locates the copy by its canonical episode name
(`graphiti-episode-name:`). That name locator is a pointer to a copy the provider
has not yet materialized, so it must never be read as materialization.

The distinction matters for erasure: a removal whose copy is not listed yet is a
pending removal (`EpisodePendingIngest`), never a confirmed absence, and stays in
RETRY rather than dead-lettering (ADR-074 amendment 2026-11-24, P-03).

## Failure modes covered

- **Outbox settlement** — a failed delivery retries and later settles as
  DELIVERED; the backlog never hides an unsettled intent.
- **Ambiguous-outcome recovery** — a worker that dies mid-delivery leaves an
  expired lease; the next claimer recovers and settles the intent (ADR-073).
- **Supersession (retirement)** — superseding a record retires its projection:
  canonical content and history are preserved, no deletion receipt is produced
  (ADR-074).
- **Verified erasure** — a privacy deletion tombstones the record and completes
  only once every projection copy is erased (ADR-057, ADR-084).
- **Outage with canonical Memory usable** — a down provider degrades retrieval
  to PARTIAL and retries delivery, while canonical writes, reads, and search
  keep working.

## Validation

```
python -m pytest -q -p no:cacheprovider tests/unit/test_projection_lifecycle_fidelity.py
```

The suite runs against an in-memory canonical store and a controllable Graphiti
transport; no database is required.

## Invariants

- A queued projection is linked by name, not by a provider uuid, and is never
  reported as materialized until the provider lists the episode.
- Provider acceptance is positive only: an error beside a locator is refused.
- Retirement never redacts canonical content or produces a deletion receipt.
- Erasure completes only after every durable projection copy is removed.
- A provider outage never turns a canonical read or write into a failure.

## References

- `src/l9_graphite_memory/adapters/graphiti_projection.py`
- `src/l9_graphite_memory/services/outbox_worker.py`
- `src/l9_graphite_memory/services/memory_service.py`
- `docs/adr/ADR-057-verified-deletion-and-projection-erasure.md`
- `docs/adr/ADR-073-leased-outbox-claims.md`
- `docs/adr/ADR-074-projection-retirement-lifecycle.md`
- `docs/adr/ADR-084-projection-runtime-and-target-aware-lifecycle.md`
