# ADR-109: Admission Authority for Supersession, Bounded Operation Identity, and Denial Audit Budget

**Date:** 2026-11-22
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `MemoryService` admission (`src/l9_graphite_memory/services/memory_service.py`) in `Quantum-L9/l9-graphiti-memory`

This record amends ADR-071 (operation identity) and ADR-075 (maintenance
authority) for the write path. Campaign layer1-memory-repair-v1, lane SVC,
findings F06, L1-001, L1-002, L1-004 and F12. The F06 rule is an operator
decision (2026-11-22) and is not reopened here.

## Status

Proposed

The author of this change does not accept its own decision record. Merging
this record on the default branch by the decision owner accepts it; the index
status changes in that same merge.

## Context

All five findings were reproduced at `16491ab` (package 3.1.0) on the
in-memory and SQLite stores, and F12 on PostgreSQL.

- **F06.** `_admit` authorized a write against the admitting grant only (WRITE
  for ingestion) and then retired every record named in `supersedes`. Retiring
  current truth is the ACTIVE -> SUPERSEDED transition, which
  `_LIFECYCLE_TRANSITIONS` and ADR-075 assign to MAINTAIN. A WRITE-only
  principal therefore had a back door around the lifecycle table.
- **L1-001.** The minted per-call identity `operation:{namespace}:{uuid4}` is 47
  characters longer than the namespace. A namespace of 254-300 characters, all
  admissible under the request contract, produced a key past
  `MemoryRecord.idempotency_key`'s 300-character bound and raised a
  `ValidationError` instead of admitting.
- **L1-002.** The operation identity and the duplicate lookup tested the key's
  truthiness while every receipt tested `is not None`. An empty key was
  therefore "not supplied" to the lookup and "supplied" on the receipt, and two
  calls with `idempotency_key=""` admitted two records, each claiming a
  supplied key.
- **L1-004.** A dry run that resolved to an existing record returned from
  `_duplicate_receipt` without passing through `_dry_run_receipt`, so the
  receipt lacked `DRY_RUN_WARNING`.
- **F12.** A write by a principal with no grant ran the idempotency lookup
  before the verdict was used, and persisted a rejection receipt on every call:
  fifty denied writes left fifty `operation_receipts` rows. No ingress rate
  limiter exists on this path (`rate_limiter.py` governs the outbound
  transport only).

## Decision

1. **Supersession requires MAINTAIN (F06).** A write whose `supersedes` is
   non-empty additionally requires MAINTAIN on `request.namespace`, whatever
   grant admits it and whatever state admission later assigns (a quarantined
   successor names a retirement too). Without it the write is refused as an
   authorization rejection: the receipt's authorization verdict is the MAINTAIN
   evaluation, `allowed=False`, and its reasons end with "a write that
   supersedes records retires them, which requires a MAINTAIN grant on the
   namespace (ADR-109)". When MAINTAIN is held the admitting verdict stands and
   records "supersedes authorized by MAINTAIN grant". Maintenance admissions,
   which already run under MAINTAIN, are unchanged.
2. **Bounded opaque minted identity (L1-001).** A call without a key mints
   `operation:{uuid4().hex}` (42 characters), independent of namespace and
   content. The store already scopes idempotency keys by tenant and namespace
   (ADR-071), so the namespace in the key carried no meaning. Nothing in the
   package parses the old form; the one test that asserted its prefix now
   asserts the new contract.
3. **One "supplied" rule (L1-002).** A key is supplied exactly when it is not
   `None`, for the operation identity, the duplicate lookup and every receipt.
   A supplied empty key names no operation and is refused with an
   `AdmissionError` before anything is read or written. The request contract's
   own `min_length=1` (lane CON) makes this unreachable through validation; the
   service rule stands behind it for requests built without validation.
4. **Dry run named at one boundary (L1-004).** `_admit` decorates the receipt
   of a dry run once, at its single return, whatever verdict produced it:
   admitted, quarantined, rejected or duplicate. Counts are unchanged; a dry run
   still commits nothing.
5. **Denied writes: no lookup, bounded audit (F12).** The idempotency lookup
   runs only when authorization allows the write, so a denied principal learns
   nothing from the store. The denial receipt remains evidence and is
   persisted, within a budget: per `MemoryService` instance, at most
   `DEFAULT_DENIAL_AUDIT_LIMIT` (10) authorization-denial receipts persist per
   (tenant, principal) per fixed window of `DEFAULT_DENIAL_AUDIT_WINDOW` (60 s,
   measured by the service clock). A denial beyond the budget is still returned
   as REJECTED, carrying `denial_audit_coalesced: ...`, and is not stored. The
   budget is keyed on the authenticated principal, never on the namespace the
   caller names, so varying the namespace does not mint a fresh budget. At most
   4096 principals are tracked; evicting the least recently denied only resets
   its window. Rejections for any other reason (class, size, confidence,
   consent) are not budgeted. Both limits are constructor parameters
   (`denial_audit_limit`, `denial_audit_window`).

## Alternatives Considered

- Allow WRITE to supersede only records the same principal created.
- Persist one denial receipt per (principal, namespace) per window.
- Keep the namespace in the minted key, truncated or hashed.
- Coerce an empty key to "absent".
- Enforce the denial budget in the store, shared across processes.

## Rejected Alternatives

- Ownership-scoped supersession contradicts the operator decision and the
  lifecycle table, which grants retirement by authority, not authorship.
- A per-namespace denial key lets a caller mint unbounded rows by varying an
  attacker-chosen string.
- A truncated or hashed namespace in the key adds no scoping the store does not
  already provide, and keeps a format someone might parse.
- Coercing an empty key to absent silently turns a retry into a new operation.
- A store-level budget needs a schema and port change owned by another lane; the
  per-instance budget bounds growth to (instances x principals x 10) rows per
  minute today, and can move to the store later without changing the contract.

## Invariants

- No write retires a record unless its principal holds MAINTAIN on that
  namespace (or is an administrator).
- A minted operation key is at most 42 characters and carries neither namespace
  nor content.
- `idempotency_key_supplied` is true exactly when the lookup ran with the
  caller's key.
- Every dry-run receipt carries `DRY_RUN_WARNING` exactly once.
- A denied write never reads the idempotency index; the first ten denials per
  principal per window are always persisted.

## Consequences

- WRITE-only callers that superseded records now receive a REJECTED receipt.
  Tests that superseded with the WRITE-only fixture principal encoded the old,
  undecided contract and were adapted to a MAINTAIN principal.
- The hook principal (ADR-108) can never hold MAINTAIN, so a hook-lane
  governed candidate that supersedes (session-continuation refinement) is
  refused until a decision covers that flow. This is raised to the campaign
  coordinator; this record does not decide it.
- Denial audit beyond the budget is a returned receipt, not a stored row.

## Security Impact

Closes a privilege escalation (WRITE to effective MAINTAIN) and an
unauthenticated-cost storage amplification on denied writes, and removes a
pre-verdict read of the idempotency index by unauthorized principals.

## Migration Impact

No schema change. Existing records keep their old-form minted keys, which stay
valid and unique. No stored data is rewritten.

## Validation Requirements

`tests/regression/test_l1_svc_admission_findings.py`, parametrized over the
in-memory, SQLite and PostgreSQL stores: every finding case fails at
`16491ab` and passes with this change; guard cases pass at both.

## Rollback Conditions

Revert the service change if a decided caller needs WRITE-only supersession;
that would be a new operator decision superseding item 1. The denial budget can
be widened through its constructor parameters without a code change.

## Supersedes / Superseded By

Amends ADR-071 (the minted identity form and the "supplied" rule) and ADR-075
(supersession on the write path requires MAINTAIN). Superseded by: none.
