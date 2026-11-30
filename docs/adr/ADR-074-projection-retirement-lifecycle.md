# ADR-074: Projection Retirement Lifecycle

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-074-projection-retirement-lifecycle.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-09-04
/L9_META -->


**Date:** 2026-08-20
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.3+

## Status

Accepted

## Context

`ProjectionAdapter` had two operations: `project` and `erase`. `project` ran
when a record was admitted; `erase` ran only under verified privacy deletion.

Nothing ran when a record stopped being current. A superseded record kept its
projection, so a graph or semantic search continued to surface a fact the
canonical store had already replaced. An archived record kept its projection
too, so retention withdrew a record from canonical retrieval while the
derivation kept serving it. The projection and the canonical store disagreed,
and the projection won for any caller that searched it.

The only available remedy was `erase`, and reaching for it would have been
worse than the problem. Erasure carries privacy semantics: a deletion receipt,
a tombstone digest, redaction of canonical content, and an audit trail asserting
that content was destroyed on request. Superseded and archived records must keep
their content — that is what bi-temporal memory is for. Using the erasure path
for lifecycle transitions would have produced deletion receipts for records
nobody asked to delete and destroyed the history the archive was preserving.

## Decision

The projection lifecycle has three operations, not two.

**project** — the record is current; make it retrievable in the derivation.

**retire** — the record is no longer current, because it was superseded or
archived. Withdraw the projection so retrieval stops surfacing it. The canonical
record keeps its content, evidence, provenance, and lifecycle history. No
deletion receipt, no tombstone, no redaction. The projection remains rebuildable
from canonical state.

**erase** — verified privacy deletion. Destroy the projected copy under a
`DeletionReceipt`, alongside canonical redaction.

`MemoryService` emits a `memory.record.retire` outbox event in the same
transaction as the canonical transition that caused it: alongside the
supersession status events in `write`, and alongside the archive status events
in `apply_retention`. The transition and the retirement intent commit together
or not at all, so the two cannot diverge.

`OutboxWorker` handles `memory.record.retire` by calling `projection.retire`
and deleting the projection link. This handler never touches canonical record
state and never calls `complete_deletion`. A record with no projection link has
nothing to withdraw, so retirement is already satisfied and the event settles as
delivered rather than dead-lettering.

Graphiti exposes no native "mark inactive" primitive; `delete_episode` is its
only removal operation. `GraphitiProjection.retire` therefore calls the same
provider tool as `erase`. That shared primitive is the full extent of the
overlap. The operations differ in what they are permitted to touch, what
receipts they produce, and what survives: retirement leaves canonical content
whole and the projection rebuildable, erasure does not. A provider that later
offers a genuine deactivation primitive can implement `retire` against it
without any change above the adapter.

## Alternatives Considered

- Reuse `erase` for supersession and archive
- Leave stale projections in place and filter them at read time
- Re-project superseded records with a status marker instead of withdrawing them
- Add a distinct `retire` operation with its own outbox event type

## Rejected Alternatives

- Reusing `erase` would emit privacy deletion receipts for records nobody asked
  to delete and would redact the canonical history archiving exists to preserve.
- Read-time filtering requires resolving every projection hit against canonical
  state before returning it, which discards the latency benefit the projection
  exists to provide, and still leaves the provider index wrong for any consumer
  that queries it directly.
- Re-projecting with a status marker depends on every provider supporting
  queryable status and every query filtering on it; Graphiti offers no such
  guarantee, so stale facts would still surface.

## Invariants

- Supersession and archive emit retirement intent in the same transaction as
  the canonical transition
- Retirement never redacts canonical content or produces a deletion receipt
- Retirement never transitions a record to `DELETED`
- Erasure remains reachable only through verified deletion
- A record with no projection link retires successfully
- Projections stay rebuildable from canonical state after retirement

## Consequences

Positive: The projection stops contradicting the canonical store. Retention and
supersession have a lifecycle path that does not borrow privacy machinery.
Deletion receipts again mean only what they say.

Negative: Supersession and archive now generate projection traffic, so a bulk
retention run enqueues one retirement per archived record. Where a provider has
no deactivation primitive, retirement removes the projected episode, so
re-activating an archived record requires re-projection rather than a flag flip.

## Security Impact

Retirement narrows exposure: superseded and archived content stops being served
from the external provider while remaining available in the access-controlled
canonical store. It is not a privacy control and must not be presented as one —
only `erase` under a verified deletion receipt makes that claim.

## Migration Impact

Existing deployments carry projections for records already superseded or
archived. Those were created before retirement existed and are not retired
retroactively by this change; they are withdrawn by rebuilding the projection
from canonical state, which projects only active records. No canonical data
changes.

## Validation Requirements

- Tests prove supersession emits retirement intent atomically with the
  canonical transition, and that a failed commit leaves neither
- Tests prove the worker retires the superseded projection and drops its link
- Tests prove archive retires while canonical content, evidence, and state are
  preserved and no deletion receipt exists
- Tests prove verified deletion still erases and tombstones
- Tests prove retirement of an unprojected record settles as delivered

## Rollback Conditions

Reverting restores stale projections for superseded and archived records.
Retirement events already delivered have removed provider episodes; those
records are restored to the projection by a rebuild, not by the rollback.

## Supersedes / Superseded By

Extends ADR-025 (projections are rebuildable derivations) and narrows ADR-057
(verified erasure) to privacy deletion only.

No later ADR supersedes this decision as of 2026-08-20.

## Amendments

**2026-09-04 — every lifecycle transition carries projection intent.**

The forensic codebase audit (`docs/audits/L9_GRAPHITI_MEMORY_FORENSIC_CODEBASE_AUDIT.md`,
findings F-02, F-03, F-04) found three paths on which the projection and the
canonical store still diverged:

- Scheduled maintenance (ADR-075) superseded and archived records through the
  store's `transition_state` primitive, which emits no outbox event, so the
  projection kept serving them. `MemoryService.transition_lifecycle` is now the
  only path for a lifecycle transition outside `write` and `apply_retention`.
  It commits the status events, a `LifecycleTransitionReceipt`, and the
  `memory.record.retire` event (or a `memory.record.project` event when
  governance reactivates a record) in one `commit_lifecycle` transaction.
  `MaintenanceService` calls it; nothing else calls `transition_state`.
- The `memory.record.project` handler projected whatever record it found,
  including one that had been superseded, archived, or deleted since the event
  was enqueued. It now projects only a record that is still `ACTIVE` and
  settles the event as delivered otherwise. The mirror holds for retirement:
  a retire event for a record that governance has since reactivated is settled
  without withdrawing anything.
- The `memory.record.erase` handler dead-lettered when the projection link had
  already been withdrawn by retirement, leaving the deletion permanently
  `DELETION_PENDING`. With nothing left to erase it now completes the deletion,
  mirroring the retire handler's no-link rule.

Allowed transitions on this path: `ACTIVE → SUPERSEDED`, `ACTIVE → ARCHIVED`
and `SUPERSEDED → ARCHIVED` under `MAINTAIN`; `SUPERSEDED → ACTIVE` and
`ARCHIVED → ACTIVE` under `ADMIN`. Quarantine and deletion states are not
governed here.

**2026-11-24 — projection erasure integrity (Layer 2 lane P).**

Campaign layer2-memory-intelligence-repair-v1. This amendment tightens the
erasure guarantees above; it removes none of them.

**A copy delivered after its record left ACTIVE is an obligation (P-01).**
When the worker's post-provider re-read (or the link install) finds the record
no longer ACTIVE, the delivered copy, which is possibly only queued
(`pending_ingest`, a name locator), is first persisted as a live projection
link carrying `outbox_event_id`, with any legacy obligations of the link it
replaces carried. Only then is the copy withdrawn (`erase` when the record is
DELETION_PENDING or DELETED, `retire` otherwise), and the link is dropped only
after the provider confirms the removal. A failed withdrawal keeps the link: the
project event retries and finishes the withdrawal on its retry (a not-ACTIVE
skip still withdraws a link that event wrote), and any retire or erase event
finds the link. Verified deletion therefore never completes over a copy the
provider still holds.

The obligation is written only while the worker still holds the event's lease.
The claim excludes an aggregate only until that lease expires, after which
another worker may redeliver the event and complete the deletion. A link written
after that point would outlive every event able to remove it. A worker whose
lease has expired therefore removes the copy directly and logs
`projection_post_race_lease_expired`. It never writes the link. One residual
remains: a provider call that outlives its lease *and* a copy that is not yet
ingested leaves that copy unremoved. The error log names it, with the locator,
for an operator.

**One aggregate is never delivered by two claimers at once (P-02).**
`claim_outbox` does not claim an event whose aggregate has another event
PROCESSING under an unexpired lease. One claim may still carry several events of
one aggregate, which its single worker delivers in `created_at` order. The
in-memory and SQLite stores decide this under their write lock. PostgreSQL
adds a transaction-scoped advisory lock per aggregate and re-checks in a fresh
READ COMMITTED snapshot, since `SKIP LOCKED` alone leaves two claim
transactions able to split an aggregate. An expired lease frees the aggregate,
as before.

**Not ingested yet is pending, not rejected (P-03).** When a name-located
episode is not listed (and the listing was not truncated), the Graphiti adapter
raises `EpisodePendingIngest` (`pending_ingest = True`, a `ProjectionError`).
The worker keeps such an event in RETRY with its usual backoff and never
dead-letters it: a dead erase would strand a copy that is ingested later.
Fail-closed is not silent: once its attempts reach `outbox_max_attempts`, every
further pending retry logs the warning `projection_pending_ingest_overdue`
(`event_id`, `record_id`, `target_identity`, `attempts`) and keeps the capped
backoff, so an operator sees a copy that never appears holding a deletion
pending. A
truncated listing and a provider error remain ordinary failures under the retry
budget. Neither one, and no DEAD event, removes the link or completes a deletion,
so DEAD is never reported as erased.

Validation: `tests/regression/test_l2_p_projection_erasure.py` (in-memory,
SQLite, PostgreSQL).
