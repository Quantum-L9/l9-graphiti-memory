# ADR-006: Namespace Authorization

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-006-namespace-authorization.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

The old MCP server trusted caller-supplied group_id values. Remote clients could potentially select another repository namespace.

## Decision

Authenticated MemoryPrincipal claims are established server-side. NamespacePolicy evaluates read, write, promote, archive, and administration independently. Requested namespaces are intersected with claims; identity fields in payloads are ignored. Local CLI and stdio principals are repository-scoped or explicitly configured, and administrator authority is disabled unless `local_is_admin` is deliberately enabled.

Administrator authority (`is_admin`) is scoped to the principal's own tenant. It grants elevated operations — such as reading quarantined or deleted records, deletion, and archival — *within* that tenant only, and never crosses the tenant boundary. Acting on records that belong to a different tenant requires the distinct, explicitly modelled `is_global_admin` claim, which is disabled by default (`local_is_global_admin: false`) and carried as a separate principal/token field so that tenant-admin and global-superadmin semantics are never collapsed into a single boolean.

## Alternatives Considered

- Authorize by group_id format
- Use one global namespace
- Trust local network location as identity

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Caller identity is never writable by the request body
- Read authority does not imply write authority
- No cross-tenant record is returned even if record ID is known
- `is_admin` grants authority only within the principal's own tenant; crossing the tenant boundary requires the explicit `is_global_admin` claim
- Local and stdio operation never imply wildcard or administrator authority

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Auth token integration tests
- Cross-tenant get/search tests
- MCP spoofing tests
- Local and stdio no-implicit-admin tests

## Rollback Conditions

Fall back to loopback-only local mode with an explicit local principal; remote unauthenticated mode remains prohibited.

## Supersedes / Superseded By

Replaces caller-chosen group authorization.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment 2026-11-22 — Shared contract bounds and literal namespaces

Campaign layer1-memory-repair-v1, lane CON (findings L1-002 / CTO-A1-02,
CTO-A1-01, L1-03, F14). Proposed: the author does not accept their own
amendment; merging it on the default branch by the decision owner accepts it.
The sections above stand; this amendment adds to them.

### Context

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

### Decision

#### One constant per bound

`contracts/identity.py` holds the shared bounds (kept in an existing module so
the production-module count is unchanged):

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

#### Idempotency key

`MemoryWriteRequest.idempotency_key` requires at least one character. An empty
key is refused at the contract, before any store is touched. An omitted key
still means "a new operation" (ADR-071).

#### Literal namespaces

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

#### Grant glob semantics (documented, unchanged)

Grant matching stays `fnmatchcase`, with no separator awareness. `*` matches
any run of characters including `/`, `:` and `.`: the grant `team-*` reaches
`team-a`, `team-a/secret` and `team-a:other`. A grant meant for one namespace
must name it exactly. This record pins that reach in tests rather than
changing it; making matching separator-aware would narrow existing grants and
is a separate decision.

#### Contract impact

- Narrowed: an empty `idempotency_key` on a write, and a namespace containing
  `*?[]` or blank on the five requests above, now raise `ValidationError`.
- Widened: projection namespaces (255 → 300), `created_by` / status-event
  `actor` (300 → 401), projection receipt `actor` (400 → 401).

#### Exact wiring path

`contracts/identity.py` (shared bounds) → `contracts/requests.py` (field bounds and namespace
validators), `contracts/memory.py`, `contracts/projection.py`,
`contracts/identity.py` (field bounds); `authz/policy.py`
(`NamespacePolicy._matches` documentation). The service, CLI, MCP and SDK
reach these through the contracts they already construct.

### Alternatives Considered

1. **Narrow the producer**: cap `tenant_id + principal_id` so `audit_subject`
   fits 300.
2. **Truncate or hash** `audit_subject` into the 300-character columns.
3. **Widen the consumers** to the longest subject the producer can emit.
4. **A strict slug grammar** for namespaces (`^[a-z][a-z0-9-]{0,61}$`, the
   group resolver's derivation grammar).
5. **Refuse metacharacters only**, keeping every existing namespace form.
6. **Separator-aware grant matching**, so `*` stops at `/` or `:`.

### Rejected Alternatives

- (1) would reject principals that authenticate today and can still read.
- (2) loses identity and lets two principals collide on one stored subject.
- (4) would reject namespaces already in use (`project-group/l9`,
  `l9.constellation/other-repo`, the workspace namespace forms in tests).
- (6) changes the reach of existing grants; it is a separate decision for the
  decision owner, not part of a bounds repair.

Chosen: (3) and (5), with today's grant semantics documented and pinned.

### Invariants

- Every contract in scope that carries a namespace has the same bound.
- Every field in scope that stores `audit_subject` accepts the longest subject
  `MemoryPrincipal` can produce.
- A request namespace is a literal; only a grant is a pattern.
- No bound on a persisted model is narrowed, so every stored object loads.
- Caller identity stays server-derived (AGENTS.md invariant 2): only stored
  lengths change, not where the subject comes from.

### Consequences

Principals with long ids can write. Records in 256–300 character namespaces
can be projected. A crafted pattern namespace (`team-[x]`) is refused before
authorization runs.

### Security Impact

Closes the pattern-namespace path: a namespace can no longer be built to read
as a glob, so a grant's reach is decided by the grant alone. The documented
`*` reach across separators is unchanged and is now pinned by tests, so any
future narrowing is a visible, reviewed change. Rejecting the empty
idempotency key removes an identity that every caller would otherwise share.

### Migration Impact

None required. Every change to a persisted model widens a bound, so every
existing stored record, status event, link and receipt still loads. The
narrowing applies only to new requests. The MCP layer already maps an empty
`idempotency_key` to "omitted"; a CLI caller passing `--idempotency-key ""`
now receives a validation error instead of a new operation.

### Validation Requirements

`tests/regression/test_l1_con_idempotency_key.py`,
`test_l1_con_namespace_bounds.py`, `test_l1_con_audit_subject.py`,
`test_l1_con_namespace_grammar.py`: each finding fails on the base revision
and passes with this change.

Remaining gaps outside this change's paths: Bounds outside this lane's paths are not changed here: `contracts/receipts.py`
and `contracts/maintenance.py` still bound `actor` at 400, one short of
`AUDIT_SUBJECT_MAX_LENGTH`, and other request models (e.g. maintenance
requests) do not yet apply `require_namespace`.

### Rollback Conditions

Revert this change if a real namespace form containing `*?[]` is found in use,
or if a downstream consumer depends on the 255 projection bound. Rollback
restores the previous bounds; records written under the wider bounds would
then need to be checked before the revert.

### Supersedes / Superseded By

Amends this ADR's namespace grant model by documenting the glob matching and
making request namespaces literal; amends the original request, record,
identity and projection contract bounds. Supersedes no other ADR.

## Amendment 2026-12-11 — Organization namespace (ADR-111)

ADR-111 makes one organization namespace, `quantum-l9`, the write unit of agent
and hook memory. Repository identity becomes `provenance.repository`. A
multi-namespace read searches the authorized subset and reports the refused
namespaces instead of failing whole. Authorization is unchanged: every
namespace a read or write touches still passes `NamespacePolicy` for the
principal. See [ADR-111](ADR-111-organization-namespace.md).
