# ADR-109: Shared Contract Bounds and Literal Namespaces

**Date:** 2026-11-22
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `l9_graphite_memory.contracts` (requests, memory, identity,
projection) and `l9_graphite_memory.authz.policy` in
`Quantum-L9/l9-graphiti-memory`

Amends the bounds in the original request, record and projection contracts and
ADR-006's namespace grant model. Campaign layer1-memory-repair-v1, lane CON
(findings L1-002 / CTO-A1-02, CTO-A1-01, L1-03, F14).

## Status

Proposed

The author of this change does not accept its own decision record. Merging
this record on the default branch by the decision owner accepts it; the index
status changes in that same merge.

## Context

Four bounds disagreed with each other:

1. `MemoryWriteRequest.idempotency_key` had no minimum, so `""` was accepted
   as an operation identity, while `CloseRequest.idempotency_key` required one
   character.
2. Requests and `MemoryRecord` bounded a namespace at 300 characters;
   `ProjectionLink` and four projection receipts bounded it at 255. A record in
   a 256–300 character namespace could be admitted but never linked.
3. `MemoryPrincipal` allows 200-character tenant and principal ids, so
   `audit_subject` (`tenant:principal`) reaches 401 characters, but
   `MemoryRecord.created_by` and `MemoryStatusEvent.actor` stored at most 300.
   A principal whose subject exceeded 300 could authenticate and then fail
   every write with a `ValidationError`.
4. Grants are `fnmatchcase` patterns and namespaces had no grammar, so a
   namespace could itself contain `*?[]`, and the reach of a glob grant across
   `/`, `:` and `.` was undocumented.

## Decision

### One constant per bound

`contracts/limits.py` holds the shared bounds:

- `NAMESPACE_MAX_LENGTH = 300` bounds every contract in this lane's paths that
  carries a namespace. 300 is the value every persisted namespace already
  satisfies: requests and records have allowed it since the first contract,
  the SQLite and Postgres stores persist namespaces as `TEXT`, and the Graphiti
  group id is a digest of the namespace (`graph/scope.graph_group_id`), so no
  provider imposes a shorter limit.
- `PRINCIPAL_COMPONENT_MAX_LENGTH = 200` bounds `MemoryPrincipal.tenant_id` and
  `principal_id` (unchanged value).
- `AUDIT_SUBJECT_MAX_LENGTH = 2 * 200 + 1 = 401` bounds every field in this
  lane's paths that stores `audit_subject`: `MemoryRecord.created_by`,
  `MemoryStatusEvent.actor`, and the projection receipts' `actor`. The
  consumer is widened to the producer's longest output; nothing is truncated,
  so two principals can never collide on a stored subject.

### Idempotency key

`MemoryWriteRequest.idempotency_key` requires at least one character. An empty
key is refused at the contract, before any store is touched. An omitted key
still means "a new operation" (ADR-071).

### Literal namespaces

Every namespace a request names (`MemoryWriteRequest.namespace`,
`MemorySearchRequest.namespaces`, `HydrationRequest.namespaces`,
`PhaseLockRequest.namespace`, `CloseRequest.namespace`) is a literal:
`require_namespace` refuses the fnmatch metacharacters `*`, `?`, `[`, `]` and
blank values. Nothing else is refused, so every real namespace form remains
valid: registry slugs (`cursor-governance`, `ib-odoo-19`), derived repository
namespaces, legacy namespaces (`quantum-l9-github`), the workspace namespace,
and the path-like namespaces callers already use (`project-group/l9`,
`l9.constellation/other-repo`).

The grammar is applied to requests only, not to `MemoryRecord` or
`ProjectionLink`, so a stored record or link is never made unloadable by it.

### Grant glob semantics (documented, unchanged)

Grant matching stays `fnmatchcase`, with no separator awareness. `*` matches
any run of characters including `/`, `:` and `.`: the grant `team-*` reaches
`team-a`, `team-a/secret` and `team-a:other`. A grant meant for one namespace
must name it exactly. This record pins that reach in tests rather than
changing it; making matching separator-aware would narrow existing grants and
is a separate decision.

### Contract impact

- Narrowed: an empty `idempotency_key` on a write, and a namespace containing
  `*?[]` or blank on the five requests above, now raise `ValidationError`.
- Widened: projection namespaces (255 → 300), `created_by` / status-event
  `actor` (300 → 401), projection receipt `actor` (400 → 401).

### Exact wiring path

`contracts/limits.py` → `contracts/requests.py` (field bounds and namespace
validators), `contracts/memory.py`, `contracts/projection.py`,
`contracts/identity.py` (field bounds); `authz/policy.py`
(`NamespacePolicy._matches` documentation). The service, CLI, MCP and SDK
reach these through the contracts they already construct.

## Alternatives Considered

1. **Narrow the producer**: cap `tenant_id + principal_id` so `audit_subject`
   fits 300.
2. **Truncate or hash** `audit_subject` into the 300-character columns.
3. **Widen the consumers** to the longest subject the producer can emit.
4. **A strict slug grammar** for namespaces (`^[a-z][a-z0-9-]{0,61}$`, the
   group resolver's derivation grammar).
5. **Refuse metacharacters only**, keeping every existing namespace form.
6. **Separator-aware grant matching**, so `*` stops at `/` or `:`.

## Rejected Alternatives

- (1) would reject principals that authenticate today and can still read.
- (2) loses identity and lets two principals collide on one stored subject.
- (4) would reject namespaces already in use (`project-group/l9`,
  `l9.constellation/other-repo`, the workspace namespace forms in tests).
- (6) changes the reach of existing grants; it is a separate decision for the
  decision owner, not part of a bounds repair.

Chosen: (3) and (5), with today's grant semantics documented and pinned.

## Invariants

- Every contract in scope that carries a namespace has the same bound.
- Every field in scope that stores `audit_subject` accepts the longest subject
  `MemoryPrincipal` can produce.
- A request namespace is a literal; only a grant is a pattern.
- No bound on a persisted model is narrowed, so every stored object loads.
- Caller identity stays server-derived (AGENTS.md invariant 2): only stored
  lengths change, not where the subject comes from.

## Consequences

Principals with long ids can write. Records in 256–300 character namespaces
can be projected. A crafted pattern namespace (`team-[x]`) is refused before
authorization runs.

## Security Impact

Closes the pattern-namespace path: a namespace can no longer be built to read
as a glob, so a grant's reach is decided by the grant alone. The documented
`*` reach across separators is unchanged and is now pinned by tests, so any
future narrowing is a visible, reviewed change. Rejecting the empty
idempotency key removes an identity that every caller would otherwise share.

## Migration Impact

None required. Every change to a persisted model widens a bound, so every
existing stored record, status event, link and receipt still loads. The
narrowing applies only to new requests. The MCP layer already maps an empty
`idempotency_key` to "omitted"; a CLI caller passing `--idempotency-key ""`
now receives a validation error instead of a new operation.

## Validation Requirements

`tests/regression/test_l1_con_idempotency_key.py`,
`test_l1_con_namespace_bounds.py`, `test_l1_con_audit_subject.py`,
`test_l1_con_namespace_grammar.py`: each finding fails on the base revision
and passes with this change.

Remaining gaps outside this change's paths: Bounds outside this lane's paths are not changed here: `contracts/receipts.py`
and `contracts/maintenance.py` still bound `actor` at 400, one short of
`AUDIT_SUBJECT_MAX_LENGTH`, and other request models (e.g. maintenance
requests) do not yet apply `require_namespace`.

## Rollback Conditions

Revert this change if a real namespace form containing `*?[]` is found in use,
or if a downstream consumer depends on the 255 projection bound. Rollback
restores the previous bounds; records written under the wider bounds would
then need to be checked before the revert.

## Supersedes / Superseded By

Supersedes nothing. Amends the namespace and actor bounds of the original
contracts and documents ADR-006's grant matching. Superseded by none.
