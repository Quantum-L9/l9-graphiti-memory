# ADR-007: Admission and Quarantine

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-007-admission-and-quarantine.md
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

Previous systems either wrote everything or rejected it in ad hoc code. Packs proposed relevance, trust, consent, deduplication, and quarantine but did not provide one deterministic contract.

## Decision

AdmissionEngine applies versioned policy after authorization and normalization. It returns admitted, rejected, duplicate, quarantined, or superseded decisions. Safety signals are review signals, not content rewrites. Quarantined records are durable but excluded from normal retrieval.

## Alternatives Considered

- Reject all suspicious text outright
- Silently sanitize and admit
- Delegate admission entirely to an LLM

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Admission is deterministic for the same request and policy version
- Quarantine never leaks into default search
- Every decision records reasons and warnings

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Safety-signal tests
- Quarantine retrieval exclusion test
- Policy-version receipt assertions

## Rollback Conditions

Set quarantine_on_safety_signal false only in an explicit compatibility policy and record that policy version.

## Supersedes / Superseded By

Replaces scattered validation and ad hoc write gates.

No later ADR supersedes this decision as of 2026-07-21.

## Amendments

**2026-09-04 — quarantine has a governed exit.** ADR-080 adds the review
path this decision left open: a scheduled `REVIEW_QUARANTINE` maintenance
operation consults an injected reviewer under a review policy, releases what
it clears through `MemoryService.transition_lifecycle` with the verdict as
evidence, and escalates only serious findings to a person. Admission itself
is unchanged and remains deterministic.

## Amendment 2026-11-22 — Operation identity, dry-run receipts, and the denial audit budget

Campaign layer1-memory-repair-v1, lane SVC (findings L1-001, L1-002, L1-004,
F12, reproduced at `16491ab` on the in-memory, SQLite and PostgreSQL stores).
Refines ADR-071's operation identity on the admission path; nothing else in
this decision changes.

- **Bounded minted identity (L1-001).** A write without a key mints
  `operation:{uuid4().hex}` (42 characters). The old form
  `operation:{namespace}:{uuid4}` was 47 characters longer than the namespace
  and overflowed `MemoryRecord.idempotency_key` (max 300) for admissible
  namespaces of 254-300 characters. The store already scopes keys by tenant
  and namespace (ADR-071), so the namespace in the key carried nothing; no
  code parses the old form, and existing records keep their old keys.
- **One "supplied" rule (L1-002).** A key is supplied exactly when it is not
  `None`, for the operation identity, the duplicate lookup and every receipt.
  A supplied empty key is refused with `AdmissionError` before anything is read
  or written; it is never read as "no key".
- **Dry run named once (L1-004).** `MemoryService._admit` decorates a dry-run
  receipt at its single return boundary, whatever verdict produced it,
  duplicate included. A dry run still commits nothing.
- **Denied writes (F12).** The idempotency lookup runs only when authorization
  allows the write, so a denied principal never reads the index. A denial
  receipt is evidence and is persisted within a budget: per `MemoryService`
  instance, at most 10 authorization-denial receipts per (tenant, principal)
  per fixed 60-second window of the service clock
  (`denial_audit_limit`, `denial_audit_window`). Denials beyond it are still
  returned as REJECTED with a `denial_audit_coalesced` warning and are not
  stored. The budget is keyed on the authenticated principal, never on the
  namespace the caller names, so varying the namespace mints no fresh budget;
  at most 4096 principals are tracked, and evicting one only resets its
  window. Rejections for any other reason are not budgeted. A per-namespace
  key was rejected (an attacker-chosen string mints rows); a store-level budget
  was deferred because it needs a port and schema change outside this lane.

Validation: `tests/regression/test_l1_svc_admission_findings.py`; each finding
case fails at `16491ab` and passes with the change.

## Amendment 2026-11-22 — Supersession on the write path requires MAINTAIN

Campaign layer1-memory-repair-v1, lane SVC, finding F06; operator decision
2026-11-22. ADR-075 assigns retiring current truth (ACTIVE ->
SUPERSEDED) to MAINTAIN, and `_LIFECYCLE_TRANSITIONS` encodes it, but the
admission path authorized a write against its admitting grant only and then
retired every record named in `supersedes`. A WRITE-only principal could
therefore retire records (reproduced at `16491ab` on in-memory and SQLite).

- A write whose `supersedes` is non-empty additionally requires MAINTAIN on
  `request.namespace`, whatever grant admits it and whatever state admission
  later assigns (a quarantined successor names a retirement too).
- Without it the write is an authorization rejection: the receipt's verdict is
  the MAINTAIN evaluation with `allowed=False`, and its reasons end with "a
  write that supersedes records retires them, which requires a MAINTAIN grant
  on the namespace (ADR-007)". The prior records are untouched.
- With it, the admitting verdict stands and records "supersedes authorized by
  MAINTAIN grant". Maintenance admissions, which already run under MAINTAIN,
  are unchanged.
- Ownership-scoped supersession (WRITE may retire only its own records) was
  rejected: it contradicts the operator decision and the lifecycle table,
  which grants retirement by authority, not authorship.

- The rule has no exception, for hook principals included (operator decision
  2026-11-22). A hook principal (ADR-108) can hold no MAINTAIN grant, so it can
  never supersede: the sessionEnd Phase B refinement that names the Phase A
  continuation in `supersedes` is rejected by design, and governed ingestion
  reports it as a REJECTED result with `storage_committed=False` while the
  Phase A record stays ACTIVE. Continuation capsules written by hooks therefore
  accumulate rather than replace one another; retiring superseded capsules is
  maintenance work under MAINTAIN.

Existing tests that superseded with the WRITE-only fixture principal encoded
the old contract and now use a MAINTAIN principal.

Validation: the F06 cases in
`tests/regression/test_l1_svc_admission_findings.py` fail at `16491ab` and
pass with the change.

## Amendment 2026-11-23 — Tenant-scoped reads, search truncation, and deletion completion

Campaign layer1-memory-repair-v1, lane SVC-2: the service half of F13, the
wiring half of F01, and step 1 of F05. The store halves are recorded in the
ADR-072 and ADR-039 amendments of 2026-11-22 (lane STO).

- **Tenant-scoped reads (F13).** Every read that serves a principal goes
  through `RecordStore.get_record_for_tenant(principal.tenant_id, id)`:
  supersession, lifecycle transitions, source invalidation, close replay,
  conflict links, lineage, promotion support, projection-hit hydration in the
  retrieval planner, procedural synthesis sources, and graph anchors. Another
  tenant's record therefore reads as missing before any of its fields is seen,
  and each path refuses it the way it refuses an unknown id. `get` and `delete`
  keep their public error contract (operator decision 2026-11-23): a record that
  exists in another tenant is refused with `AuthorizationError`, mapped to the
  MCP authorization error, not reported as missing. They read through the scoped
  read and, only when it misses, probe the identity read to tell "another
  tenant's" from "absent", as the former post-check did; that record is never
  returned. A principal holding the explicit cross-tenant grant
  (`can_cross_tenant`) reads through the identity read, because crossing tenants
  is its authority, and still checks tenant and namespace on what comes back.
  The outbox worker keeps the identity read, as ADR-072 records: it serves no
  principal and resolves aggregates the service itself committed.
- **Search truncation (F01).** The retrieval planner reads candidates through
  `search_record_window` and copies the store's `truncated` report into
  `SearchReceipt.candidate_window_truncated`. A search whose 20 × `limit`
  recency window was full therefore says that an older lexical match may lie
  beyond it, on every store. The result digest is unchanged.
- **Deletion completion through the control plane (F05, step 1).**
  `MemoryService.complete_verified_deletion` delegates to the store's
  `complete_deletion` with the same arguments. It is the path that holds
  `SERVICE_WRITE_CAPABILITY`, so lane STO's step 2 can require the capability
  on the store method and move the outbox worker onto this delegator without a
  second service change. The store's guards (refuse while a projection link
  remains; idempotent once DELETED) are unchanged and reached through it.

Validation: `tests/regression/test_l1_svc2_tenant_reads_truncation_deletion.py`
on the in-memory, SQLite and PostgreSQL stores; every finding case fails at
`31be0d9` and passes with the change.
