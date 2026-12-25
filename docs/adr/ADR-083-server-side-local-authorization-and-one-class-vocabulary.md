# ADR-083: Server-Side Local Authorization and One Class Vocabulary

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-083-server-side-local-authorization-and-one-class-vocabulary.md
layer: adr
owner: memory-control-plane
status: active
version: 2.6.0
updated: 2026-10-14
/L9_META -->


**Date:** 2026-09-19 (authorization decision revised 2026-09-24; Tier-2 identity rule added 2026-10-07)
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.5+ and its consumer `Quantum-L9/Cursor-Governance`

## Status

Accepted. ADR-100 (2026-10-27) supersedes, for the hosted service, the
signed-agent HMAC door, the static bearer, and the auth-disabled HTTP
principal as the agent credential. Server-derived grants and the one-class
vocabulary remain accepted. The historical decision text below is unchanged.

## Context

ADR-0031 made `memory.write_agent` the model's ordinary durable write: no
phase-lock, no session receipt, visible to the next `hydrate`. The tool takes a
`namespace` argument, which implies the caller may address any repository it is
granted.

It could not. Two defects, found together in a multi-root Claude Code session,
meant the governed agent lane was both less capable and less truthful than the
operator CLI it was meant to supersede.

**The principal was resolved once, from the process's working directory.**
`run_stdio` called `_stdio_principal` before entering its stdin loop, and the
Tier 3 fallback called `resolve_local_context(settings)` with no `cwd`. Grants
therefore came from wherever the host launched the server, and every later
`namespace` argument was validated against that frozen set. A session with a
primary workspace and the governance SSOT mounted as a second root could write
to exactly one of them for the life of the process, and no correct tool usage
from inside the session could change it. Verified rather than inferred:

```
$ readlink -f /proc/$(pgrep -f l9_graphite_memory.server)/cwd
/home/user/Constellation.Gate
memory.write_agent {"namespace": "cursor-governance", "dry_run": true}
  -> authorization.allowed = false
  -> reasons = ["namespace did not match any write grant"]
```

The same fact written through `l9-memory write --workspace /root/.cursor-governance`
was admitted, because the CLI resolves authorization per invocation. The
fallback was the flexible lane and the governed lane was the constrained one.
That inversion is the defect.

The rejection also read like a malformed argument. It named neither the grant
set nor the door the principal came through, so a scope limit was
indistinguishable from a typo — which is what made the diagnosis expensive.

**The two lanes disagreed about what a class name means.** `cli.py` mapped
`lesson` to `procedural`; `mcp_tools.py` mapped it to `insight`. `memory.search`
filters on `memory_classes`, so a caller filtering `["insight"]` silently
missed every lesson the other lane had written. Nothing errored. Worse,
`procedural` was absent from the agent lane's allowlist entirely, so the lane
could not emit the class the operator lane routed every lesson into: the two
could not produce a comparable corpus even in principle. A third hand-kept copy
of the vocabulary sat in the tool description an agent reads before calling,
and `pickup` was valid on one lane while the other only knew `pickup_context`.

**Revision (2026-09-24).** The first version of this ADR fixed the frozen
principal by reading the `namespace` a `tools/call` names and, when it was a
registered repository slug and no local ACL was configured, granting that
namespace read, write, promote and maintain. That let an unauthenticated Tier 3
caller manufacture the very claim its request was then checked against,
including over auth-disabled HTTP. It contradicts ADR-006 (claims are
established server-side; a requested namespace is intersected with them) and
the consumer registry's own contract (`namespace_request_hints`, grants
nothing). The open-PR audit of 2026-09-24 recorded it as F-64-AUTHZ-001. The
authorization decision below replaces it; the vocabulary decision is kept.

## Decision

The agent lane and the operator lane are two adapters over one
`MemoryService`. They must be equally capable and must mean the same thing.

1. **Authorization on a local transport is established server-side, before
   any request is read.** Tier 1 (human door) and Tier 2 (signed agent door)
   read their claims from the environment and are verified once at startup.
   Tier 3 (unauthenticated local-operator fallback) takes its claims from the
   repository the process runs in, or from the operator-configured
   `local_*_namespaces` when present. `StdioPrincipalResolver.for_request`
   ignores the request: a requested namespace is an address that
   `MemoryService` checks against those claims, never a source of them.
   Auth-disabled HTTP serves exactly the stdio principal and is never wider.

2. **Registry membership grants nothing.** The registry resolves repository
   identity from a working directory. A registered slug named in a request
   body is a hint and does not widen any grant. Multi-root access is expressed
   by a trusted server-side claim instead: the signed Tier 2 grant map
   (`L9_MEMORY_AGENT_GRANTS_JSON`, the canonical agent path) or, for a local
   operator, an explicit `L9_MEMORY_LOCAL_*_NAMESPACES` ACL, which remains a
   hard ceiling (ADR-006).

3. **One vocabulary table.** `contracts.class_vocabulary` owns the alias map
   and the agent-lane allowlist. The CLI's `--kind`, every MCP write tool's
   `memory_class`, the `--kind` help text, and the `memory.write_agent`
   description are all derived from it. `lesson` resolves to `procedural`
   everywhere: that is the established meaning, carried by the CLI since the
   legacy kind map was introduced and by the corpus already written through it.

4. **The allowlist is closed under the alias table.** Every class an alias
   resolves to is writable on the agent lane. `identity` is the one class the
   lane refuses, and it is refused as an authority decision — an identity
   record asserts who a subject *is*, which is not a claim an agent may make
   for itself on a lane that takes no lock and no review.

5. **A denial names the grant set and the door.** The authorization receipt's
   reason carries `auth_method` and the granted patterns, so a scope limit is
   legible as one.

6. **The capability receipt reports what the transport exposes.**
   `write_agent` and `write_governed` are named in `MCP_OPERATION_TOOLS`. They
   stay out of `LIFECYCLE_OPERATIONS` because they are MCP-only and the CLI's
   `write` is the operator form of `ingest`, not a twin of either.

## Alternatives Considered

**Resolve Tier 3 per request from the namespace the request names.** This was
the first version of this ADR. Rejected: the request supplies the grant it is
checked against, so any registered repository becomes writable, promotable and
maintainable by an unauthenticated caller. Requiring registry membership does
not help, because the registry is a hints list that grants nothing.

**Union every known root's grants at spawn.** Rejected: it still infers
authority from the registry rather than from a trusted claim, and it grants
more than any single request needs.

**Require Tier 2 for multi-root agent sessions.** Adopted. The signed agent
door carries an explicit grant map and is what the consumer's canonical
launcher already requires; anonymous local fallback there needs an explicit
operator override. A local operator who needs several roots lists them in
`L9_MEMORY_LOCAL_*_NAMESPACES`.

**Let the consumer patch the installed package.** Cursor-Governance consumes a
pinned vendored wheel, so a `site-packages` edit is discarded by the next
`uv sync`, and re-implementing the vocabulary in the consumer would fork a
contract it does not own.

**Change `lesson` to `insight` on both lanes instead.** Rejected: the CLI
mapping is the older of the two and the corpus already written through it
carries `procedural`. Existing code is the source of truth; the newer table
adapts to it.

## Rejected Alternatives

- Deriving any grant from request data, on any transport.
- Treating registry membership as authority.
- Keeping two alias tables and documenting the divergence instead of removing
  it. A documented silent-retrieval-miss is still a silent retrieval miss.
- Allowing `identity` on the agent lane to make the allowlist trivially closed.
- Unifying the receipt envelope across `write`, `search`, and `hydrate` in this
  change. The shapes are load-bearing for the current consumer; they are
  documented below instead and any change to them is a contract bump.

## Invariants

- `INV-AUTHZ-01` A local principal's claims are fixed before any request is
  read; no request field can add a read, write, promote or maintain grant.
- `INV-AUTHZ-02` Configured `local_*_namespaces` are a ceiling and are never
  widened by a request.
- `INV-AUTHZ-03` A forbidden or unregistered namespace is never granted.
- `INV-AUTHZ-04` Auth-disabled HTTP is never wider than stdio.
- `INV-AUTHZ-05` A signed Tier 2 principal can write every namespace in its
  signed grant map and nothing else.
- `INV-VOCAB-01` Exactly one alias table exists; the CLI and every MCP write
  tool resolve a spelling identically.
- `INV-VOCAB-02` No alias points at another alias, and no alias shadows a
  canonical class value.
- `INV-VOCAB-03` Every alias target is writable on the agent lane.
- `INV-VOCAB-04` Descriptions and help text naming classes are generated from
  the table.

## Tier-2 identity rule (2026-10-07)

The signed-agent door now checks two different assertions, and neither one grants namespaces:

1. **Authentication** is the existing HMAC token `agent_id.exp.nonce.hexsig`. It proves possession of that agent's signing key. Its payload and wire format are unchanged.
2. **Canonical identity** is `l9.identity-assertion/v1`, supplied as `L9_MEMORY_IDENTITY_ASSERTION_JSON` and bound by `L9_MEMORY_IDENTITY_ASSERTION_HMAC`. It proves the ActorIdentity resolution. The actor-registry fragment must equal the already authenticated `agent_id`. `subject_ref` must equal `resolved_dimensions.actor_identity`. `result` must be `resolved`. `product_ref` must be `l9-graphiti-memory:product/l9-graphite-memory`.

A resolved surface must be a `l9.surface-registry/global@1#…` coordinate. `surface_identity: unknown` is accepted: ProductTopology makes SurfaceIdentity non-material, and memory does not re-resolve Cursor or Claude runtime markers. Memory does not read Cursor-Governance's registry and does not fetch `.github`.

When `L9_MEMORY_AGENTS_DOOR_SECRET` is set, both identity transport values are mandatory. Missing either one is `AuthenticationError`. The door does not fall through to Tier 3.

Roles and namespaces still come only from `L9_MEMORY_AGENT_GRANTS_JSON`. An identity assertion that names an actor and also carries a role or namespace does not widen `MemoryPrincipal`.

### Provenance and currentness

A resolved assertion is consumed only when it carries the provenance the global contract `l9.contract/provenance-and-coordinate@1` makes mandatory. The door requires `evidence_refs` to be non-empty and to contain `l9.projection/cursor-governance-identity@1`, `l9.cursor-governance/identity-binding@1` and `l9.cursor-governance/agent-bindings@2#<authenticated agent_id>`; `resolver_ref` to equal `l9.cursor-governance/resolver/runtime-agent-identity@1`; and `governing_coordinates` to carry `global_identity_authority_revision`, `identity_projection_ref`, `identity_projection_digest`, `actor_registry_digest`, `surface_registry_digest`, `identity_binding_ref` and `agent_bindings_ref`. The three digests must be `sha256:<64 lowercase hex>`. `identity_projection_ref`, `identity_binding_ref` and `agent_bindings_ref` must equal the coordinates above, and `global_identity_authority_revision` must equal the exact `Quantum-L9/.github` main revision pinned as `GLOBAL_IDENTITY_AUTHORITY_REVISION` in `contracts/identity.py`. That pin is bumped only when the global identity authority is re-projected; a stale or candidate revision is rejected before any grant is loaded.

This is still assertion consumption. Memory does not fetch `.github`, read Cursor-Governance's `agent_registry.yaml`, read Cursor or Claude runtime markers, re-resolve ActorIdentity, or grant a role from the assertion. It compares the coordinates the producer recorded with the coordinates it pins.

`MemoryPrincipal.agent_id` stays the authenticated actor id fragment. `Provenance.source_agent_id` continues to copy that field. `MEMORY_SCHEMA_VERSION` stays `2.2.0`.

### Local assertion digest

`.github` requires `assertion_digest` and does not define a global canonicalization algorithm. This repository and Cursor-Governance share one **interop implementation rule**, which is not global L9 semantic law:

1. copy the assertion object;
2. remove `assertion_digest`;
3. render UTF-8 JSON with `sort_keys=True`, `separators=(",", ":")`, and `ensure_ascii=False`;
4. SHA-256 that text and prefix `sha256:`.

`L9_MEMORY_IDENTITY_ASSERTION_HMAC` is HMAC-SHA256 of the ASCII digest under the same per-agent signing key. It is transport integrity. It grants nothing.

## Consequences

An agent writes to every repository its signed Tier 2 grant names, in one
session, on the lane doctrine tells it to use. An unconfigured Tier 3 process
stays scoped to the repository it runs in; a write to another root is refused
with a reason naming the door and the granted patterns, and the remedy is a
trusted claim (a signed grant or an explicit local ACL), never a request
argument.

`lesson` written through `memory.write_agent` now lands in `procedural` rather
than `insight`. Records written through that lane before v2.5 carry `insight`
and are not migrated: they remain retrievable by content and by a class filter
naming `insight`. The lane is unreleased (2.4.0 was never tagged or published),
so the exposure is limited to sessions that used the vendored candidate wheel.
A consumer filtering strictly by class across the v2.4/v2.5 boundary should
include both until it is satisfied no such records remain.

The receipt shape still differs per operation, and this is now written down
rather than discovered:

| Operation | Payload location |
|---|---|
| `write`, `write_agent`, `write_governed` | `receipt.record_id`, with `receipt.status` and `receipt.admission` |
| `get` | `{"found": bool, "record": {...} \| null}` |
| `search` | `receipt.hits[].record`, each hit carrying `factors`, `matched_by`, `record`, `score` |
| `hydrate` | top-level `record_count` and `record_ids`; no `hydrate_stats` |

## Security Impact

Closes F-64-AUTHZ-001. Tier 3 is the unauthenticated local-operator fallback,
so the first version of this ADR widened unauthenticated authority to every
registered repository, over stdio and auth-disabled HTTP. That path is removed:
Tier 3 authority is again repository-scoped or explicitly operator-configured,
exactly as ADR-006 requires. `is_admin` is not set by any request, tenant
isolation is untouched, and the memory phase-lock continues to govern
memory-write consistency only — it is never repository-write authority.

Naming the granted patterns in a denial reason discloses the principal's own
grant set to the principal itself. That is information the caller already holds
by construction and is what makes the limit diagnosable.

## Migration Impact

No record migration. No schema change: `MEMORY_SCHEMA_VERSION` stays `2.2.0`.
`CONTROL_PLANE_CONTRACT_VERSION` stays `memory-control-plane/v1` — the
lifecycle operation set and every receipt shape are unchanged, and the
capability additions are additive, so a consumer's binding proof still holds.

`_LEGACY_KIND_MAP` remains exported from `cli.py` and is now the shared table.

Downstream, `Quantum-L9/Cursor-Governance` pins this package as a vendored
wheel, so adopting v2.5.0 there requires a wheel rebuild, a re-vendor into
`ops/vendor/wheels/`, and a `pyproject.toml` plus `uv.lock` bump.

## Validation Requirements

- `tests/unit/test_stdio_namespace_resolution.py` — a registered namespace in
  a request widens no read/write/promote/maintain grant on stdio or
  auth-disabled HTTP; explicit local ACL allows only its configured
  namespaces; forbidden and unregistered namespaces are refused; the signed
  Tier 2 grant map works across several roots end to end.
- `tests/unit/test_class_vocabulary.py` — single-source table, no chaining, no
  shadowing, allowlist closure, cross-lane agreement, generated descriptions.
- `tests/unit/test_write_agent_mcp.py` — `lesson` is stored as `procedural`;
  `identity` is refused.
- `python tools/assurance/validate_adrs.py`
- `python -m pytest tests/`

## Rollback Conditions

Roll back the vocabulary half if a consumer depends on `memory.write_agent`
resolving `lesson` to `insight`. The authorization half is not rolled back to
request-derived grants under any condition; a consumer that needs multi-root
Tier 3 configures `L9_MEMORY_LOCAL_*_NAMESPACES`. The vocabulary
half can be reverted independently of the authorization half; they share no
module.

## Supersedes / Superseded By

Amends ADR-0031 (signed agent MCP write classes) on the agent-lane class
vocabulary. Its Tier 3 statement is that of ADR-006: repository-scoped or
explicitly operator-configured. Extends ADR-082 (consumer
control-plane transport parity) with the two write tools the receipt omitted.
Does not supersede ADR-006 (local ACL claims), which it explicitly preserves.

ADR-100 (2026-10-27) supersedes the hosted HMAC, static-bearer, and
auth-disabled HTTP credential. It does not rewrite the vocabulary decision
or the later amendments.

## Amendment — proposed remote per-request trust boundary (2026-10-13)

**Decision date:** 2026-10-13 (operator decision, campaign MEM-HTTP-DOC-01).
**Status:** proposed boundary. The guarantees below are required of any
implementation; the mechanism that meets them is not chosen.
**Implementation status:** not implemented. **Proof status:** not proven.

ADR-038's 2026-10-13 amendment makes authenticated remote HTTPS the target
transport for agents. This amendment extends the scope of this ADR to that
remote boundary. It is a requirement on a future implementation. It does not
change the stdio decision above, the Tier-2 identity rule, or any invariant
already listed, all of which continue to hold for the transports that exist.

### Required remote guarantees

A remote request reaches `MemoryService` only under a `MemoryPrincipal` that
the server established for **that request**, and only when all of the
following hold:

1. **Authenticated agent identity.** The request proves possession of a
   credential bound to exactly one registered agent. A credential that is
   missing, expired, malformed, tampered with, replayed outside its validity
   window, or signed by an unknown key is refused with an authentication
   error. There is no anonymous principal and no fallback to a Tier-3
   local-operator principal on a remote bind.
2. **Canonical identity equivalence.** The resulting principal is held to the
   same proof the signed agent door requires today: the authenticated agent id
   must equal the actor-registry fragment of a resolved
   `l9.identity-assertion/v1` carrying the provenance and pinned coordinates
   listed in the Tier-2 rule. A remote door that authenticates a caller
   without that equivalence is not this boundary.
3. **No client escalation.** Roles, tenant, organization, workspace and
   read/write/promote/maintain grants come only from server-side
   configuration bound to the authenticated agent (today:
   `L9_MEMORY_AGENT_GRANTS_JSON`). No header, query parameter, request body
   field, MCP `_meta` value or identity assertion field adds a grant, selects a
   tenant or sets `is_admin`. `INV-AUTHZ-01`…`INV-AUTHZ-05` apply per request.
4. **Human and administrator separation.** Human-door and administrator
   authority is not reachable through the agent endpoint. A remote
   administrator path, if one is ever added, is a separate, separately
   authenticated door and is out of scope here.
5. **Tenant and namespace isolation** are those of ADR-006, unchanged: a
   requested namespace is an address intersected with claims, never a claim.
6. **Denials stay legible.** The `auth_method` and granted patterns continue to
   appear in a denial reason, as decision 5 requires.

This amendment does **not** choose a wire format for the remote credential.
The MCP 2026-07-28 authorization specification makes authorization optional
for HTTP and, when used, defines an OAuth 2.1 resource-server profile with
protected-resource metadata, audience validation and a ban on token
passthrough. Whether the implementation adopts that profile, carries the
existing HMAC assertion and identity assertion per request, or does both, is
for the implementation campaign to decide and prove. Nothing here should be
read as a promise of OAuth support.

### Why the current HTTP door is not this boundary

The HTTP surface on current `main` (package 2.6.0) authenticates with a static bearer token compared
against a configured token-to-principal map (`TokenAuthenticator`). That
proves possession of a shared string and nothing else. It carries no agent
signing key, no expiry, no canonical identity assertion and no actor-registry
binding, and the token map itself is where the principal's grants live. It is
therefore **not proved equivalent** to the Tier-2 signed agent door and is not
the selected production agent identity contract. A token principal may also
carry `is_admin` and `is_global_admin`, which guarantee 4 forbids on the
agent endpoint.

Two further facts, recorded for the implementation campaign and not changed
by this documentation amendment:

- `verify_assertion` checks signature and expiry but keeps no nonce record, so
  an HMAC agent assertion is replayable until it expires. That is acceptable
  for a process-environment credential on stdio; it is not sufficient for a
  per-request remote credential.
- With `http_auth_required=false`, loopback HTTP serves exactly the stdio
  principal (`INV-AUTHZ-04`). When `L9_MEMORY_HUMAN_DOOR_SECRET` is set, that
  principal is the Tier-1 administrator, so auth-disabled loopback HTTP must
  never run where the human door is configured. The remote target forbids
  auth-disabled serving; enforcing that combination in code is a finding for
  the implementation campaign.

### Proof owed

A remote identity test suite covering, at minimum: missing, expired,
malformed, tampered, replayed and unknown-key credentials; an identity
assertion naming a different actor; grant, tenant and admin escalation through
every request-side field; human-door unreachability; and cross-tenant and
cross-namespace denial — each run against the installed wheel over the real
HTTP endpoint.

## Amendment — remote boundary reconciled with ADR-098 (2026-10-14)

**Decision date:** 2026-10-14 (campaign MEM-DOC-3.0, documentation only).
**Effect:** reconciles the proposed 2026-10-13 boundary above with the ADR-098
candidate (PR #94). No code changes with it.

### Mechanism

The 2026-10-13 amendment left the wire format open. ADR-098 selects it: the
existing HMAC agent assertion in `Authorization: Bearer`, plus the sealed
`l9.identity-assertion/v1` object and its HMAC in `L9-Identity-Assertion` and
`L9-Identity-Assertion-HMAC`, re-verified on every request against
`L9_MEMORY_AGENT_SIGNING_KEYS_JSON`, with grants from
`L9_MEMORY_AGENT_GRANTS_JSON` and the principal built by `agent_principal`, the
function the stdio door uses. No OAuth profile is adopted. The 2026-10-13
"Implementation status: not implemented" line describes `441b741` and is
superseded for the candidate as follows.

Guarantees 1, 2, 5 and 6 are implemented by that mechanism, and guarantee 3
by the server taking claims only from its own grant map. What
`tests/integration/test_remote_mcp_http.py` exercises: missing, expired,
over-ceiling, tampered, unknown-agent and other-actor credentials; another
agent's genuine identity evidence; claims smuggled into the identity
assertion and into request headers; namespace denial; tenant isolation; the
human door. Not exercised: claim smuggling through MCP `_meta`, request-body
or query fields; the presence of `auth_method` and granted patterns in a
denial reason (guarantee 6); and the 2026-10-13 requirement that each case run
against the installed wheel, whose HTTP proof covers only missing
credentials, a tampered identity HMAC, a forbidden `Origin` and the
protocol-version header. Those remain owed.

The human door is unreachable over HTTP, including on auth-disabled loopback
HTTP; that part of the 2026-10-13 finding describes `441b741` and is closed in
the candidate. Auth-disabled loopback HTTP still serves the Tier-3 local
principal, which carries administrator flags when
`L9_MEMORY_LOCAL_IS_ADMIN` or `L9_MEMORY_LOCAL_IS_GLOBAL_ADMIN` is true.

### Replay: one disposition

The 2026-10-13 amendment says, in guarantee 1, that a credential "replayed
outside its validity window" is refused, and, later, that a credential
replayable until expiry "is not sufficient for a per-request remote
credential". ADR-098 accepts bounded reuse. These are reconciled as follows,
and the second sentence is superseded:

- **The property.** A signed agent credential is reusable any number of times
  until it expires. There is no nonce or `jti` ledger. The credential is
  **not** single-use, and nothing in this repository prevents replay inside
  the validity window.
- **The bound.** Expiry is checked on every request; lifetime is capped at
  `http_agent_assertion_max_ttl_seconds` (default 3600, allowed 60–86400) plus
  60 s clock skew; a longer-lived credential is refused.
- **The 3.0.0 policy.** For the stateless design, replay exposure is bounded
  by short credential lifetimes, deployment-specific signing keys (the
  credential is not audience-bound, so a key shared with another deployment
  or with a local stdio door makes its credentials valid there too) and TLS
  on every hop that carries the credential. A deployment chooses the shortest
  lifetime its clients can refresh.
- **Not adopted.** In-window replay prevention would need a shared,
  persistent consumption ledger, which the stateless design deliberately does
  not have. Adopting it is a new decision with its own implementation and
  tests. It is not implied by any document.

### Administrator authority: the requirement and the code differ

Guarantee 4 says administrator authority is not reachable through the agent
endpoint. The candidate does not enforce that categorically: `AgentDoorGrant`
carries `is_admin`, and `agent_principal` copies it into the principal, so a
server-side grant with `is_admin: true` yields an administrator principal over
HTTP. Only the agent id `human` is refused at startup. No test asserts that an
admin grant is refused. In bearer mode, a token's configured principal can
likewise carry `is_admin` and `is_global_admin`.

The disposition:

- **3.0.0 deployment policy (recommended).** Ordinary remote agent grants do
  not set `is_admin`. The C1 deployment runs `http_auth_mode=signed-agent`,
  never bearer mode for agents. Administrative operations are separately
  governed and are not performed through the agent endpoint.
- **What that is today.** A deployment-configuration control, verified by
  reading the deployed grant map. It is not a code guarantee, and no document
  may describe it as one.
- **If guarantee 4 stays a required invariant** (this amendment keeps it as
  the requirement), the implementation campaign owes a guard that refuses, at
  startup, any signed-agent HTTP grant with `is_admin: true`, and a negative
  test that proves the refusal. Until both exist, guarantee 4 is unmet in code.

### Provisioning still owed

The candidate reads the key and grant registry from two environment
variables. It provisions neither. The 3.0.0 deployment needs durable,
per-agent, deployment-specific signing keys held by both the agent and the
server, and a server-side grant map rendered from the existing authorized
agent registry (Cursor-Governance `environment/agents/agent_registry.yaml`)
for the server deployment. Ephemeral keys minted inside hosted agent
containers cannot authenticate to a remote server. Keys, grants and the
PostgreSQL connection string are runtime secrets delivered through the
operator's existing secret path; none is tracked repository content. No new
identity framework is introduced.

## Amendment — administrator-grant guard implemented in the candidate (2026-10-14, integration)

**Decision date:** 2026-10-14 (3.0.0 integration, documentation only).
**Effect:** records that the guard the preceding amendment required exists in
the candidate. The preceding amendment's text is kept unchanged as provenance.

PR #94 at `5507d38` (commit `3530d0f`) adds the guard the preceding amendment
required. `SignedAgentAuthenticator` refuses at startup any grant with
`is_admin` (`src/l9_graphite_memory/authz/remote_agent.py`), and
`_http_local_principal` refuses an administrator agent-door principal on
auth-disabled loopback HTTP (`src/l9_graphite_memory/server.py`). Negative
tests:

- `tests/integration/test_remote_mcp_http.py`:
  `test_signed_agent_mode_refuses_an_administrator_grant_at_startup` and
  `test_auth_disabled_http_refuses_an_administrator_agent_door`;
- `tests/integration/test_installed_wheel_lifecycle.py`:
  `test_installed_wheel_refuses_an_administrator_agent_grant_before_serving`.

Guarantee 4 is met in code for the signed-agent HTTP door. It does not cover
bearer-mode token principals, the auth-disabled Tier-3 local principal, or the
stdio agent door, which still honors `is_admin`.

Superseded for `5507d38` and later, in the preceding amendment:

- "Only the agent id `human` is refused at startup" and "No test asserts that
  an admin grant is refused": an administrator agent grant is now refused at
  startup, and the tests above assert it.
- The installed-wheel HTTP proof coverage list: it now also includes startup
  refusal of an administrator agent grant.
- "What that is today" (a deployment-configuration control, not a code
  guarantee) and "guarantee 4 is unmet in code": for the signed-agent HTTP
  door the refusal is now a code guarantee with its negative tests. For
  bearer-mode token principals and the auth-disabled Tier-3 local principal it
  remains a deployment-configuration control.
- "Auth-disabled loopback HTTP still serves the Tier-3 local principal": it
  now serves the signed agent door when that door is configured, refusing an
  administrator grant, and otherwise the Tier-3 local principal.

## Amendment — human door is a local-stdio presence flag (2026-11-22)

Operator decision D6 (campaign `layer3-memory-agent-interaction-repair-v1`,
lane L3-MCP, MCP-06). Documentation only; no behaviour changes.

`L9_MEMORY_HUMAN_DOOR_SECRET` is a **presence flag**, not a secret that is
checked. When it is set and non-empty, the local stdio process serves the
Tier 1 administrator principal (`_human_door_principal`,
`src/l9_graphite_memory/server.py`). Its value is never compared with anything
a caller sends, so it authenticates no caller: the trust boundary is whoever
can start that stdio process with that environment, which is the same
boundary as the local operator's shell.

The HTTP transport never consults it. `_http_local_principal` (auth-disabled
loopback HTTP) resolves the signed agent door or the Tier 3 local principal and
never calls `_human_door_principal`; the signed-agent, bearer and OAuth modes
derive the principal from request credentials only. The door is therefore
unreachable over HTTP, as the earlier amendment already states for
auth-disabled loopback.

Text this supersedes: any wording in this ADR or its amendments that calls the
variable a human door *secret* in the sense of a verified credential. The name
of the variable is unchanged, so no deployment or consumer changes.

Tests: `tests/regression/test_l3_mcp_06.py`.

Rollback condition: none needed; a rollback would only restore inaccurate
wording.

## Amendment — identity authority coordinates come from an operator-pinned receipt (2026-12-01)

Campaign `memory-last-mile-v1`, lane G2-IDENTITY-RECEIPT (CTO decision: option
A, recorded as the follow-on to D2). Ships in the first release after 3.1.0.

Text this supersedes: in "Provenance and currentness", the sentence that
`global_identity_authority_revision` "must equal the exact `Quantum-L9/.github`
main revision pinned as `GLOBAL_IDENTITY_AUTHORITY_REVISION` in
`contracts/identity.py`. That pin is bumped only when the global identity
authority is re-projected." The constant no longer exists.

### Rule

The server operator pins the consumer's identity projection receipt
(`l9.projection-receipt/v1`, the document Cursor-Governance writes as
`generated/governance/canonical_identity.receipt.yaml`) as JSON in
`L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`. A resolved identity assertion is
consumed only when four of its `governing_coordinates` equal that receipt:

| Assertion coordinate | Receipt member |
|---|---|
| `global_identity_authority_revision` | `projection.source_revision` |
| `identity_projection_digest` | `output.digest` |
| `actor_registry_digest` | `projection.sources.actor_registry.digest` |
| `surface_registry_digest` | `projection.sources.surface_registry.digest` |

The receipt itself is validated before any comparison: `schema` is
`l9.projection-receipt/v1`; `projection.artifact_ref` is
`l9.projection/cursor-governance-identity@1`; `projection.source_repository`
is `Quantum-L9/.github`; the two registry sources name
`l9.actor-registry/global@1` and `l9.surface-registry/global@1`;
`source_revision` is a 40-character lowercase hex commit id; every digest is
`sha256:<64 lowercase hex>`. Unknown receipt members are ignored.

Every other provenance rule above is unchanged: the evidence refs, the
resolver ref, the three fixed coordinate refs, and the digest syntax of the
three digests.

### Fail-closed behaviour

There is no built-in revision and no fallback. An unset or empty
`L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`, unparseable JSON, or a receipt
failing any rule above refuses every canonical identity assertion with
`AuthenticationError`. The message names the variable. An assertion whose
bound coordinate differs from the receipt is refused with the existing message
`identity assertion governing coordinate <key> is not <receipt value>`.

The receipt is server-side configuration only. Neither door reads it from the
assertion, its HMAC, or a request header. A member named like a receipt inside
an assertion is ignored, as unknown assertion keys already are.

The check runs where the assertion is verified: per request on the HTTP
signed-agent door, and once per door resolution on stdio. Both refuse earlier,
at startup. `create_http_app` loads the receipt when signed-agent mode is
configured and stops with `ConfigurationError` ("signed-agent identity cannot
start: …"). The stdio agents door already resolves its principal when the
process starts, so a stdio server spawned with `L9_MEMORY_AGENTS_DOOR_SECRET`
and no valid receipt refuses before it serves.

### Trust

The trust anchor stays the operator, as it already is for
`L9_MEMORY_AGENT_SIGNING_KEYS_JSON` and `L9_MEMORY_AGENT_GRANTS_JSON`. The
change is stricter than the constant: the three digests become bound as well
as the revision. Re-projecting the identity authority no longer needs a memory
release; it needs the operator to pin the new receipt.

### Rollout

Before or with the release that carries this change, set
`L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON` to the receipt the consumer's
assertions are built from (today Cursor-Governance's
`generated/governance/canonical_identity.receipt.yaml`, projected at
`Quantum-L9/.github` `d0d29272`) on:

1. every remote deployment running `L9_MEMORY_HTTP_AUTH_MODE=signed-agent`
   (the hosted memory service). The value sits beside
   `L9_MEMORY_AGENT_SIGNING_KEYS_JSON` and `L9_MEMORY_AGENT_GRANTS_JSON`;
2. every stdio server spawned with `L9_MEMORY_AGENTS_DOOR_SECRET`, which in
   practice is the consumer's MCP launcher (Cursor-Governance
   `ops/memory/run_memory_mcp.sh`) and its exact-head memory lifecycle proof
   workflow. The consumer exports its own receipt into the server environment;
3. any test or CI harness that drives the signed agent door.

Deployments that use only the human door, OAuth, bearer, hook principals or
the Tier 3 local principal verify no canonical identity assertion and need
nothing.

Whenever the consumer re-projects, the operator replaces the receipt in the
same change that moves the consumer's assertions.

### Tests

`tests/unit/test_identity_authority_revision.py` (four-coordinate binding,
superseded revisions, receipt smuggled into the assertion, constant removed),
`tests/unit/test_identity_authority_receipt.py` (unset and malformed receipts,
signed-agent HTTP startup refusal and start), `tests/unit/test_signed_assertion.py`
(golden vector verified against a pinned test receipt) and
`tests/integration/remote_mcp_harness.py` (the integration server environment
pins the receipt).

### Rollback condition

Revert to a pinned constant only if operators cannot provision the variable
before the release. A rollback reintroduces a memory release for every
re-projection and drops the digest binding.

## Amendment — agent principals need the identity authority receipt (2026-12-23, ADR-112)

ADR-112 (proposed 2026-12-15) binds when the decision owner merges it. An OAuth
deployment that binds an agent principal then reads an
`l9.identity-assertion/v1` on each of that agent's requests. The rollout note
above that OAuth deployments "need nothing" does not cover it: the deployment
pins `L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`, and the receipt check applies
unchanged. That assertion carries no HMAC, so the service records it as a
caller claim and never as verified identity evidence. See
[ADR-112](ADR-112-per-actor-agent-principals.md).
