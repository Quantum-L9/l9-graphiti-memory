# ADR-036: Canonical Write Bypass Enforcement

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-036-canonical-write-bypass-enforcement.md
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

Direct SQL, provider calls, and subprocess writes repeatedly bypassed validation and governance in older systems.

## Decision

A release-blocking assurance scanner detects direct commit, SQL mutation, and provider write patterns outside approved storage and service modules. Exceptions require an explicit reviewed manifest entry with rationale and expiry.

In addition to the static scanner, every canonical-mutation method on a `RecordStore` (`commit_write`, `commit_deletion`, `commit_archive`, `save_phase_lock`) requires a `ServiceWriteCapability` issued by the `MemoryService` control plane. Store adapters reject any canonical mutation that does not present the single process-wide capability, so the storage side effect is technically dependent on a service-issued capability rather than merely governed by repository-source review. The scanner additionally forbids referencing or forwarding that capability outside the control plane.

Trust boundary (stated explicitly to avoid overclaiming): within a single trusted operating-system process, arbitrary Python can reach any in-memory object through introspection. The capability, the scanner, and the layering rules are therefore a defense-in-depth control that raises the bar against accidental and casual bypass and makes the canonical-write dependency inspectable — not an operating-system privilege boundary. A deployment that must resist hostile in-process code has to place canonical persistence behind a real process or database privilege boundary; this repository's guarantee is that first-party production source cannot bypass the service, enforced at build time by the scanner and at run time by the capability.

## Alternatives Considered

- Rely on reviewer memory
- Allow inline bypass comments anywhere
- Ban all SQL including migrations

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Public adapters never call RecordStore.commit_write
- Canonical store mutations require a MemoryService-issued write capability at run time
- The service write capability is never referenced or forwarded outside the control plane
- Migrations are isolated from runtime code
- Exceptions are visible and temporary

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Run check_memory_write_bypass.py
- Negative fixture test
- Direct-store canonical mutation without the capability is rejected at run time
- Review approved_bypasses.yaml

## Rollback Conditions

Disable a false-positive rule with a narrow manifest entry; do not delete the enforcement gate.

## Supersedes / Superseded By

Harvests GMP-129 bypass detection and strengthens it.

No later ADR supersedes this decision as of 2026-07-21.

## Amendments

**2026-09-04 — the capability covers every canonical mutation.**

The forensic codebase audit (finding F-05) found that `RecordStore.transition_state`
mutated a record's lifecycle state without presenting the capability, and that
the bypass scanner allowed the maintenance package to call it. Both gaps are
closed: `transition_state` and the new `commit_lifecycle` take the
`ServiceWriteCapability` like every other mutation, the scanner guards both
names, and the only callers it permits are `MemoryService` and the three store
adapters. The list of guarded methods in the Decision above therefore reads
`commit_write`, `commit_deletion`, `commit_archive`, `commit_lifecycle`,
`transition_state`, `save_phase_lock`.

## Amendment 2026-11-24 — Verified-deletion completion carries the capability; mutator classification

Campaign `layer1-memory-repair-v1`, lane STO, finding F05. Everything above
stands.

**Defect.** The 2026-09-04 amendment says the capability covers every
canonical mutation, but `RecordStore.complete_deletion` moved a record from
DELETION_PENDING to DELETED, appended to the lifecycle ledger and completed
the deletion receipt without one, and the outbox worker called it directly.

**Decision.**

- `complete_deletion` takes the `ServiceWriteCapability` first, in the
  protocol and in all three adapters, and rejects a call without it.
- The outbox worker never references the capability. It completes a deletion
  through `MemoryService.complete_verified_deletion`, the control plane's
  delegator, which holds the capability and passes it to the store. A
  composer may hand the worker its existing `MemoryService`; otherwise the
  worker builds one over its own store. A service that wraps a different
  store is refused.
- The bypass scanner guards `complete_deletion`: outside the store adapters,
  only `MemoryService` may call it. Inside an adapter, a capability-bound
  composite commit may call it with the capability it was handed: the
  in-memory legacy release completes the deletions it unblocks this way.
  This is the same shape as the adapters' existing `transition_state`
  exception.

**Mutator classification.** Every `RecordStore` method that writes is one of
these two classes. A conformance test
(`tests/regression/test_l1_sto_f05_complete_deletion_capability.py`)
enumerates the protocol and fails on any mutator not classified here.

| Method | Class | Reason |
|---|---|---|
| `commit_write`, `commit_deletion`, `commit_archive`, `commit_lifecycle`, `transition_state`, `commit_conflict_links`, `commit_source_invalidation`, `commit_projection_rebuild`, `commit_legacy_projection_release`, `commit_graph_cutover`, `save_phase_lock` | canonical | already capability-bound (this ADR and its amendments) |
| `complete_deletion` | **canonical** | moves lifecycle state, appends to the lifecycle ledger, completes the deletion receipt |
| `save_projection_link` | bookkeeping | records where a derived provider copy lives; never changes record content, state or lifecycle |
| `save_projection_link_if_active` | bookkeeping | the same, atomic against lifecycle and conflict-checked (ADR-092) |
| `delete_projection_link` | bookkeeping | removes the locator of an erased provider copy. Deletion completion still re-checks that no link remains |
| `save_projection_retirement` | bookkeeping | append-only receipt that a derived copy was withdrawn; the withdrawal intent itself is committed under the capability |
| `save_maintenance_run` | bookkeeping | operation ledger of a maintenance run; the run's canonical effects go through `MemoryService` under the capability |
| `update_outbox`, `claim_outbox` | bookkeeping | lease and settle delivery intents. The intents are written under the capability with the canonical change that caused them |

The bookkeeping methods stay callable by the outbox worker and the
maintenance service, because they record facts about derived or operational
state, not canonical memory. Moving one of them to the canonical class is a
change to this table, the conformance test and the scanner together.

**Validation.** The test module above, on the in-memory, SQLite and
PostgreSQL stores, and `tools/assurance/check_memory_write_bypass.py`.
