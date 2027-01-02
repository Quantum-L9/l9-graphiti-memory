# ADR-108: Envelope-Bound Hook Principal Over Client Credentials

**Date:** 2026-11-17
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** the OAuth door (`http_auth_mode=oauth`) of `l9-memory-server` in `Quantum-L9/l9-graphiti-memory`

This record amends ADR-103's *Tokens without an end user are refused* for one
case only: a client-credentials token whose client id the operator bound as a
hook principal. Everything else in ADR-100, ADR-102 and ADR-103 stands.
Campaign L9-ORG-MEMORY-SSOT-01, lane L5.

## Status

Proposed

The author of this change does not accept its own decision record. Merging
this record on the default branch by the decision owner accepts it; the index
status changes in that same merge.

## Context

The hosted service admits only person OAuth principals (ADR-100, ADR-103).
Cursor-Governance lifecycle hooks (session close, governed candidates,
SessionStart reads) have no person behind them. Today every automatic hook
record is therefore queued for the agent, and the Stop hook makes the agent
carry it by hand: the relay carrier that Cursor-Governance CANONICAL_LAW §8.11
item 6 names as the thing to retire.

Operator decision (2026-11-17): "memory reads and writes must be frictionless
and 90% + of the time triggered with a hook not manually written although
there is the 10% which i don't want to manually approve either". That
authorizes a non-person, machine-credentialed hook principal bounded by hook
envelopes. Cursor-Governance already declares those envelopes client-side in
`ops/config/memory-hook-envelopes.json` (operations, record classes, record
count, bytes, provenance). The service must enforce them itself, because a
client-side envelope is advisory to a server.

## Decision

### Credential

An Auth0 machine-to-machine application, `l9-memory-hooks`, obtains access
tokens with the client-credentials grant for the Memory API audience the
resource server already verifies (ADR-102: exact issuer, issuer JWKS,
audience `https://memory.quantumaipartners.com/mcp`, `exp`/`nbf`). Its client
id and secret live in Infisical project `cursor-governance` as
`L9_MEMORY_HOOK_CLIENT_ID` and `L9_MEMORY_HOOK_CLIENT_SECRET`, read by the
Cursor-Governance hook client only.

### Binding

A new optional server variable, `L9_MEMORY_HOOK_PRINCIPALS_JSON` (Infisical
project of the memory service, environment `prod`, handled like
`L9_MEMORY_OAUTH_GRANTS_JSON`), keyed by client id:

```json
{
  "<client_id>": {
    "surface": "claude-code",
    "operations": ["write", "ingest_candidate", "close"],
    "record_classes": ["meta", "semantic", "episodic", "decision", "procedural", "insight"],
    "max_records": 1,
    "max_bytes": 65536,
    "provenance_required": true,
    "read_namespaces": [],
    "write_namespaces": ["@l9-repositories"]
  }
}
```

A user-less token (ADR-103's test, unchanged) is admitted only when its
verified client id (`azp`, else `client_id`) is a key here. Every other
user-less token is refused with `401`, exactly as today. Absent or `{}`
binds nobody.

Startup refuses, naming the client only by fingerprint: a malformed entry;
`provenance_required` other than `true`; any operation outside the hook
vocabulary or naming `distill`, `phase_lock`, `promote`, `delete`, `admin`,
`archive`, `retention`, `bootstrap`, `write_agent`, `write_governed`,
`invalidate_source`, `record_reuse` or `synthesize_procedures`; record class
`identity` or an unknown class; a write operation without classes, a record
count of at least one and a byte bound; a byte bound above 1 MiB; a namespace
of `*`, `main`, `default`, `test` or empty; an `@alias` the server cannot
expand. Namespace aliases such as `@l9-repositories` are expanded by the
function of ADR-107 (`authz/derived_grants.py`), never by this module.

### Principal

A bound client becomes a `MemoryPrincipal` with `principal_type=hook`,
`auth_method=oauth_client_credentials`, `principal_id`
`hook-surface:<surface>:client:<client fingerprint>`, `oauth_client_id` set,
and a server-built `hook_envelope`. It has no `agent_id`, no `user_id`, no
actor evidence, no `surface_ref`, no promote or maintain namespace and no
administrator flag; the contract refuses to construct one that does
(L9-IDENTITY-003/005: a hook is never a person and never an agent).

### Envelope enforced by the service

`MCPToolApplication.call` checks every call a hook principal makes before the
handler runs:

| Hook operation | Hosted tool |
|---|---|
| `write` | `memory.ingest` (the existing alias `write` already resolves here) |
| `ingest_candidate` | `memory.ingest_governed_candidate` |
| `close` | `memory.close` |
| `health`, `capabilities`, `hydrate`, `search`, `conflicts`, `verify_phase_lock` | the same-named `memory.*` read |

- A tool whose operation the binding does not list is refused (`-32010`).
  `memory.write_agent` and every graph tool are never reachable.
- Each write persists one record. The record's class is checked against
  `record_classes`: the requested class for `write`, `meta` for `close`,
  `semantic` for `ingest_candidate`. `max_records` must be at least one.
- The request's canonical JSON size is checked against `max_bytes`.
- Provenance is server-stamped: every `memory.ingest` record carries the tag
  and an observation evidence reference `hook-surface:<surface>`, and every
  receipt names the `hook-surface:` principal. A caller tag beginning
  `hook-surface:` is refused.
- `tools/list` offers a hook principal only its bound canonical tools.
- `MemoryService` still decides the namespace against the principal's grant.

Cursor-Governance envelope classes `session_continuation` and
`session_summary` are not service classes: a continuation close is `meta`,
`session_summary` resolves to `episodic` through the one class vocabulary.

## Alternatives Considered

- **Bind the machine client into `L9_MEMORY_OAUTH_ACTORS_JSON` as an actor.**
  Rejected: ADR-100 and ADR-103 forbid a client id from being an actor, and a
  hook is not an agent.
- **A new hosted tool for the hook `write`.** Unneeded: `memory.ingest` is the
  canonical write and already the alias target of `write`.
- **Keep the agent relay.** Rejected by the operator decision above.

## Rejected Alternatives

- Trusting the client-side envelope alone. A server enforces its own bounds.
- Signed agent assertions for hooks. Retired on the hosted door by ADR-100.

## Invariants

1. A user-less token is a principal only when its exact verified client id is
   bound in `L9_MEMORY_HOOK_PRINCIPALS_JSON`.
2. A hook principal never carries an actor, a user, a surface coordinate,
   administrator authority, or a promote or maintain grant.
3. A hook principal calls only the tools its envelope binds, and never
   `memory.write_agent`, promote, delete, distill, phase-lock or admin tools.
4. Every hook write is within its record-class and byte bounds and carries
   server-stamped `hook-surface:<surface>` provenance.
5. Person OAuth semantics (ADR-103) are unchanged.

## Consequences

- Cursor-Governance hooks write directly to the hosted MemoryService; the
  agent relay and the Stop-hook carry obligation can be retired (lane L6).
- A leaked hook secret is bounded by the envelope and the namespace grant;
  rotation is an Auth0 secret rotation plus an Infisical write.

## Security Impact

- New credential class (machine). Its authority is server configuration,
  never a token claim (L9-AUTH-001).
- Over-broad bindings fail closed at startup; out-of-envelope calls fail
  closed per request. Logs and errors name clients by fingerprint only.

## Migration Impact

- New optional variable `L9_MEMORY_HOOK_PRINCIPALS_JSON`; absent, behaviour is
  ADR-103's.
- `MemoryPrincipal` gains `principal_type` and `hook_envelope`, both defaulting
  to `None`; no stored record or receipt changes shape.
- Operator steps (Auth0 application, Infisical writes, redeploy) are in
  `RUNBOOK.md`, "Create the hook principal by API (no UI)".

## Validation Requirements

- `tests/unit/test_hook_principal.py`: bound client admitted with no actor;
  unbound refused; every malformed and over-broad binding refused at startup;
  out-of-envelope tool, class, bytes and forged provenance refused; in-envelope
  write admitted with hook provenance; `tools/list` filtered.
- `tests/integration/test_remote_mcp_oauth.py` over a socket: a bound
  client-credentials token lists only its tools and writes with hook
  provenance; it cannot reach `memory.write_agent`; an unbound client, a
  person client without a user and an `@clients` subject still get `401`; a
  person token beside a hook binding is unchanged.
- `@l9-repositories` in a hook binding expands through ADR-107's
  `expand_namespace_grants` with the field's scope; an unknown token or an
  unusable projection stops startup.
- No test exercises the live tenant.

## Rollback Conditions

Unbind the client (remove its key from `L9_MEMORY_HOOK_PRINCIPALS_JSON`, or
the whole variable) and redeploy: every client-credentials token is refused
again without a code change. Revert this record and its code if a hook
principal is shown to reach a tool, class, namespace or size outside its
binding, or to carry an actor.

## Supersedes / Superseded By

Amends ADR-103 (user-less tokens) for bound hook clients only. Superseded by: nothing.

## Amendment — refusals stay JSON-RPC errors under D4 (2026-11-22)

Operator decision D4 (campaign `layer3-memory-agent-interaction-repair-v1`,
lane L3-MCP, MCP-02) turns input-value and non-authorization domain failures of
a tool into `isError` tool results (ADR-014 amendment of this date). The
refusals this ADR defines are all raised as `AuthorizationError`, so they keep
the JSON-RPC error `-32010` with `data.type` `AuthorizationError`, unchanged;
authentication refusals keep `-32001`. Nothing in this ADR's decision changes.
Tests: `tests/regression/test_l3_mcp_02.py` (refusal codes).

## Amendment — agents are bound separately (2026-12-23, ADR-112)

ADR-112 (proposed 2026-12-15) binds when the decision owner merges it.
Invariant 1 and the rejected alternative that binds a machine client as an
actor then have one exception: a second operator binding, for agent principals,
with its own `auth_method`. A hook stays a non-agent,
`oauth_client_credentials` stays the hook principal's alone, and a client id in
both bindings stops startup. See
[ADR-112](ADR-112-per-actor-agent-principals.md).
