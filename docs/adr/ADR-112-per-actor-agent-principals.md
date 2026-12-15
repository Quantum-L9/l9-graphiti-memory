# ADR-112: Per-Actor Agent Principals With Autonomous Sign-In

**Date:** 2026-12-15
**Decision owner:** Quantum-L9 memory architecture (Founder rulings of 2026-12-15)
**Applies to:** the OAuth door (`http_auth_mode=oauth`) of `l9-memory-server` in `Quantum-L9/l9-graphiti-memory`

This record amends ADR-103's *Tokens without an end user are refused* for one
more case: a client-credentials token whose client id the operator bound to
one canonical L9 actor. It amends ADR-108's rejected alternative "bind the
machine client as an actor" for agents only: hooks stay non-agents. Person
OAuth (ADR-103) and hook principals (ADR-108) are otherwise unchanged.

## Status

Proposed

The author of this change does not accept its own decision record. Merging
this record on the default branch by the decision owner accepts it; the index
status changes in that same merge.

## Context

Every agent that reaches the hosted service today signs in through a person
login. On 2026-12-15 a Claude Code cloud session wrote two decision records
through the claude.ai account connector; both receipts name
`principal_id: google-oauth2|<founder subject>` (records `91585ede…`,
`543bb816…`). The service cannot tell the founder from any agent acting
through the founder's login, so it cannot give an agent less than the
founder's grant, and authorship is attributed by a self-reported
`agent:<id>` tag rather than by the credential.

Founder rulings, 2026-12-15:

1. "each agent has a derived identity they should not be signing in as me and
   the signing in needs to become autonomous so i never have to click to
   approve it." Machine tokens without an end user are allowed for agents,
   superseding the 2026-11-13 requirement (ADR-103) for agents only.
2. An agent's identity is its full resolved L9 identity, not a role.
3. One login per actor, and the actors are six: `claude-code`, `cursor`,
   `manus`, `codex`, `chatgpt`, `gemini`.

The org identity model (`Quantum-L9/.github` `semantics/identity_model.yaml`,
`l9.identity-model/global@1`, at `56e0bb25`) defines identity as distinct
dimensions — product, release, runtime, constellation, actor and surface —
carried in one `l9.identity-assertion/v1`
(`semantics/identity_assertion.schema.yaml`). It also says that governance
profile, adapter and provider are not identity, that an assertion is
evidence and not authority, that consumers do not re-derive a valid
assertion, and that an unknown actor blocks consequential authorship. The
actor registry (`semantics/actor_registry.yaml`) lists exactly the six actors
above; `codex` and `chatgpt` are distinct actors and `openai` is not one.

Release and runtime identity change every session, so no credential can be
provisioned per full identity in advance. The actor is the stable dimension.

## Decision

### Credential: one machine login per actor

Six Auth0 machine-to-machine applications, one per canonical actor, obtain
access tokens with the client-credentials grant for the audience the resource
server already verifies (ADR-102). Each client's id and secret live in
Infisical and are bound at session start by the consumer's machine identity,
the way ADR-108's hook client is bound. No browser, consent screen or human
click is part of sign-in. Clients are created and rotated through the Auth0
Management API, never the dashboard.

### Binding

A new optional server variable, `L9_MEMORY_AGENT_PRINCIPALS_JSON` (memory
service Infisical project, environment `prod`, handled like
`L9_MEMORY_HOOK_PRINCIPALS_JSON`), keyed by client id:

```json
{
  "<client_id>": {
    "actor_ref": "l9.actor-registry/global@1#claude-code",
    "surface_refs": [
      "l9.surface-registry/global@1#claude-code-cli",
      "l9.surface-registry/global@1#claude-code-web"
    ],
    "read_namespaces": ["quantum-l9", "@l9-repositories"],
    "write_namespaces": ["quantum-l9"],
    "promote_namespaces": []
  }
}
```

- The actor comes from this binding, never from a token claim or a client id
  string. `actor_ref` must resolve in the actor registry projection; a
  retired, unknown or alias-only actor is refused at startup.
- At most one client per actor, and one actor per client.
- `surface_refs` lists the surfaces the actor may assert; each must resolve in
  the surface registry projection.
- Namespace rules are ADR-108's: no `*`, `main`, `default`, `test` or empty
  namespace; aliases expand through ADR-107's `expand_namespace_grants`; no
  administrator flag.

A user-less token (ADR-103's test, unchanged) is admitted when its verified
client id (`azp`, else `client_id`) is a key here or in ADR-108's hook
binding. A client id bound in both is a startup refusal. Every other
user-less token is still refused with `401`.

### Identity assertion on every request

Each request from an agent principal carries its `l9.identity-assertion/v1`,
produced by the consumer's canonical resolver, in the `L9-Identity-Assertion`
header (base64url JSON, as ADR-098 already transports it). The service:

1. verifies the assertion against the schema and its `assertion_digest`;
2. refuses the request unless `result` is `resolved`, the asserted
   `actor_identity` equals the binding's `actor_ref`, and the asserted
   `surface_identity` is one of the binding's `surface_refs`;
3. records the asserted product, release, runtime and constellation
   dimensions, unknowns included, as provenance on every record and receipt,
   without re-deriving them and without treating them as authority.

The credential proves the actor. The assertion states the rest of the
identity. A missing or malformed assertion is refused; it is never inferred.

### Principal

A bound client becomes a `MemoryPrincipal` with `principal_type=agent`,
`auth_method=oauth_client_credentials`, `agent_id` equal to the actor id,
`actor_ref` and `surface_ref` from the verified assertion, `oauth_client_id`
set, no `user_id`, and the binding's grants. Records carry
`provenance.source_agent_id` equal to the actor id, set by the server. A
caller tag beginning `agent:`, `surface:` or `actor:` that disagrees with the
principal is refused.

### Roles and private namespaces

A mode such as `/planner` is a governance profile, not identity, and is not
an authorization input here. A namespace meant for one consumer (for example
`founder.private`) is granted to the agent principal whose binding names it.
Granting it more narrowly than one actor, for example to a dedicated Plan
Keeper runtime, is a later decision and a later record.

## Alternatives Considered

- **One login per actor and surface pair (about eight).** Rejected by the
  Founder on 2026-12-15 in favour of one per actor. Surface is asserted per
  request and constrained by `surface_refs`.
- **One login per full identity.** Impossible: runtime and release identity
  are per session.
- **One login per vendor (`openai`).** Rejected: the actor registry has two
  OpenAI actors, `codex` and `chatgpt`, and provider is not identity.
- **Keep agents on the person login with an actor binding
  (`L9_MEMORY_OAUTH_ACTORS_JSON`).** Rejected: it needs a human sign-in per
  client, and every client shares the founder's namespace grant.

## Rejected Alternatives

- Signed-agent HMAC over HTTP (ADR-098). Retired on the hosted door by
  ADR-100.
- Role-keyed grants. A role is not identity under `l9.identity-model`.

## Invariants

1. A user-less token is an agent principal only when its exact verified client
   id is bound in `L9_MEMORY_AGENT_PRINCIPALS_JSON` to one registered actor.
2. The principal's actor comes from server configuration and must equal the
   request's asserted actor; a mismatch, unknown or unresolved assertion is
   refused.
3. Every record an agent principal writes names its actor in server-set
   provenance and carries the asserted identity dimensions.
4. An agent principal never carries a `user_id` or administrator authority.
5. Person OAuth (ADR-103) and hook principals (ADR-108) are unchanged.

## Consequences

- Agents stop signing in as the founder. The founder's person login becomes
  the founder's alone, and its grant can then be narrowed independently.
- Memory authorship becomes credential-backed per actor instead of tag-based.
- Sign-in has no human step; a lost or leaked secret is rotated by API.
- Cursor-Governance's resolver must fill the dimensions it can. Today
  `ops/memory/print_agent_assertion_env.py` (`Quantum-L9/Cursor-Governance`
  `6067eef5`) resolves actor and surface and leaves release and runtime
  `unknown`, with `product_ref` set to the memory product; those gaps become
  visible provenance rather than refusals, since only the actor is
  consequential.
- `environment/agents/agent_registry.yaml` (Cursor-Governance) already
  reserves one `principal_id` and `token_env` per actor; this record gives
  those slots a real credential.

## Security Impact

- New credential class: per-actor machine tokens. Authority is server
  configuration, never a token claim (L9-AUTH-001).
- One leaked actor secret exposes that actor's grant only, never the
  founder's or another actor's.
- Any process on a surface holding an actor's secret can act as that actor.
  Isolation between concurrent sessions of one actor is not provided by this
  record.
- Logs and errors name clients by fingerprint only.

## Migration Impact

- New optional variable `L9_MEMORY_AGENT_PRINCIPALS_JSON`; absent, behaviour
  is ADR-108's.
- `MemoryPrincipal.principal_type` gains the value `agent`.
- Operator steps, all by API: create six Auth0 machine clients, write their
  secrets to Infisical, write the binding, redeploy. The consumer then binds
  its actor's secret at session start and sends the assertion header.
- Agents keep the person connector until their actor's principal is proven;
  then the founder grant is narrowed.

## Validation Requirements

- Unit: a bound client with a matching resolved assertion is admitted as
  `principal_type=agent` with server-set actor provenance; an unbound client,
  a client bound to an unregistered actor, a duplicate actor binding, a
  client bound as both hook and agent, an actor mismatch, a surface outside
  `surface_refs`, a non-`resolved` result, a bad digest and a missing
  assertion are each refused.
- Integration over a socket: an agent token writes a record whose provenance
  names its actor and asserted dimensions, and is refused a namespace outside
  its grant; person and hook tokens behave as before.
- Witness on the hosted service: each of the six actors signs in with no
  human step and writes one record attributed to itself, not to a person.
- No test exercises the live tenant.

## Rollback Conditions

Remove the variable or a client's key and redeploy: those tokens are refused
again with no code change. Revert this record and its code if an agent
principal is shown to act as another actor, to carry a person identity, or to
reach a namespace outside its binding.

## Supersedes / Superseded By

Amends ADR-103 (user-less tokens) and ADR-108 (agents as actors) for agent
principals only. Builds on ADR-102, ADR-107 and ADR-111. Superseded by: none.
