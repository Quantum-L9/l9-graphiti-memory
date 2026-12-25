# ADR-112: Per-Actor Agent Principals With Autonomous Sign-In

**Date:** 2026-12-15
**Decision owner:** Quantum-L9 memory architecture (Founder rulings of 2026-12-15)
**Applies to:** the OAuth door (`http_auth_mode=oauth`) of `l9-memory-server` in `Quantum-L9/l9-graphiti-memory`

This record amends the records below for agent principals only. An agent principal
is a client-credentials token whose client id the operator bound to one
canonical L9 actor. Everything else in each record stands:

| Record | What it says today | What changes for an agent principal |
|---|---|---|
| ADR-100 | Invariant: "OAuth subject and client identity do not prove actor or surface." | A bound confidential client proves its actor (*Why a bound client proves the actor*). It still proves no surface. |
| ADR-103 | *Tokens without an end user are refused*; invariants 1, 2 and 6 | A bound agent client is admitted without an end user, and its actor comes from the binding for its client id. Invariant 3 stands. |
| ADR-108 | Rejected alternative: bind the machine client as an actor. Invariant 1: a user-less token is a principal only when bound as a hook | A second binding admits agents. Hooks stay non-agents. |
| ADR-102 | "The server does not limit token lifetime" | An agent token is refused 15 minutes after it was issued. |
| ADR-083 | OAuth deployments need no identity authority receipt; an identity assertion carries an HMAC | A server with an agent binding needs the receipt. The assertion carries no HMAC and is consumed as a claim. |
| ADR-044 | Trust caps per door; what happens to caller `agent:`, `surface:` and `hook-surface:` tags | The cap row and the tag rules under *Principal*. |

Person OAuth (ADR-103) and hook principals (ADR-108) are otherwise unchanged.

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
actor registry (`semantics/actor_registry.yaml`) lists seven actors: the six
agent actors above and `human`. `codex` and `chatgpt` are distinct actors and
`openai` is not one.

Release and runtime identity change every session, so no credential can be
provisioned per full identity in advance. The actor is the stable dimension.

## Decision

### Credential: one machine login per actor

One Auth0 machine-to-machine application per bound canonical actor (see
*Staged rollout*) obtains access tokens with the client-credentials grant for
the audience the resource server already verifies (ADR-102). No browser,
consent screen or human click is part of sign-in.

### Why a bound client proves the actor

ADR-100 refuses a client id as an actor because a public client id is known to
every caller (ADR-103, *Alternatives Considered*). A client bound here is
confidential. The issuer gives it a client-credentials token only when the
caller proves that it holds the client's secret, and only that actor's minter
holds the secret (*Secret custody*). The verified client id is then evidence
that the secret was used, not a name anyone can state.

The amendment covers exactly that case: a client-credentials token from a
confidential client whose client id is bound here to one actor. Public
clients, person tokens and unbound clients stay under ADR-100's rule. The
reason depends on custody: a session that can read another actor's secret can
be that actor, so the custody requirements are a condition of rollout.

### Secret custody

An agent surface is model-controlled. It is assumed able to read its own
environment, files, process table and child processes (Cursor-Governance
`ops/secrets/surface_trust.py`, `6067eef5`). So neither an actor's client
secret, nor a vault login able to read one, may be reachable from an agent
session.

- **Where the minter runs.** A token minter is an operator-run service on the
  C1 host, outside every agent runtime and separate from the Memory service.
  Each bound actor has its own minter. The code is not part of this package,
  which issues nothing and stores no client secret (ADR-102).
- **What a minter can read.** Each minter has its own vault identity. That
  identity reads its own actor's client id and secret and no other actor's.
- **Where the secrets live.** In a vault project that no agent session's vault
  login can read. Infisical project `cursor-governance` does not qualify: a
  name in it binds on agent surfaces (Cursor-Governance
  `ops/secrets/capability_bind.py`, `6067eef5`).
- **How a session authenticates to the minter.** With a session credential: a
  short-lived credential for that one session and one actor, issued by the
  surface's platform or by an operator-run process outside the session. The
  minter verifies it and refuses one that names another actor. It is neither a
  client secret nor a vault login, and it yields only access tokens.
- **What the session receives.** An access token for the Memory audience. No
  refresh token is issued to or held by the session. The minter reuses one
  token per actor until it is close to its maximum age, then mints another.
- **Rotation.** Each actor's client secret is rotated at least every 90 days,
  and at once on any suspected exposure.

Cursor-Governance `ops/secrets/run_vault_mcp_bridge.sh` is not the pattern to
follow. The agent's own MCP configuration starts it inside the agent's
runtime, and it reads the vault with a machine login held in that runtime's
environment.

### Token age

The service refuses an agent token 15 minutes after its `iat`, plus the 30
seconds of clock skew ADR-102 allows, whatever its `exp` says. An agent token
without `iat` is refused.

The limit is enforced here because Auth0 sets access-token lifetime per API,
not per client: `token_lifetime` belongs to the resource server and applies to
access tokens issued for that API ([resource server
reference](https://auth0.com/docs/api/management/v2/resource-servers/patch-resource-servers-by-id)),
with a default of 86,400 seconds ([access token
lifetime](https://auth0.com/docs/secure/tokens/access-tokens/update-access-token-lifetime)).
Lowering it would also shorten person and hook tokens, so this record leaves
it alone. Auth0's machine-to-machine Action lists no method that sets a
token's expiry ([Action API
object](https://auth0.com/docs/customize/actions/explore-triggers/machine-to-machine-trigger/credentials-exchange-api-object)).
All three pages were read on 2026-12-23.

### Administration credential

Clients and client grants are created, read, updated, deleted and rotated
through the Auth0 Management API, never the dashboard. The Management API
credential is held by the operator or by a governed runner, never by an
agent and never inside a model-controlled runtime. "No human click" describes
sign-in: an agent obtains its token without a person approving it. It does not
mean that any agent holds Auth0 administration.

Its scopes, for this tenant only, as the Management API reference lists them
(read 2026-12-23):

| Action | Scope |
|---|---|
| Create, read, update, delete a client | `create:clients`, `read:clients`, `update:clients`, `delete:clients` |
| Rotate a client secret | `update:client_keys` ([rotate secret](https://auth0.com/docs/api/management/v2/clients/post-rotate-secret)) |
| Create, read, update, delete a client grant | `create:client_grants`, `read:client_grants`, `update:client_grants`, `delete:client_grants` |

- It does not hold `update:resource_servers`, because no step here changes the
  API's token lifetime.
- It does not hold `read:client_keys`. The secret is taken from the create or
  rotate response and written straight to that actor's store. The pages read
  do not say whether both responses carry the secret without that scope; the
  operator confirms it before the first binding.
- The scopes are tenant-wide: whoever holds this credential can rotate any
  actor's secret and so act as any actor. It must therefore be out of reach of
  every agent session. It is not today: Cursor-Governance's vault registry
  (`ops/secrets/infisical-cursor-governance.yaml`, `6067eef5`) lists the
  tenant's administration client in project `cursor-governance`, whose names
  bind on agent surfaces. It is moved and rotated before the first binding.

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
    "read_namespaces": ["<least-privilege read namespaces for claude-code>"],
    "write_namespaces": ["<least-privilege write namespaces for claude-code>"],
    "promote_namespaces": []
  }
}
```

The namespace values above are placeholders, not a grant. Each actor's
binding lists only the namespaces that actor needs, decided per actor when it
is bound; no binding grants `*` and no binding grants promote.

- The actor comes from this binding, never from a token claim or a client id
  string. `actor_ref` must name an agent actor in the actor registry; a
  retired, unknown or alias-only actor, and `human`, is refused at startup.
- At most one client per actor, and one actor per client.
- `surface_refs` lists the surfaces the actor may assert; each must be a
  current surface in the surface registry.
- This package carries no projection of either registry today: ADR-103 checks
  only a coordinate's form. A verified projection of both ships with the code
  that reads this binding.
- The binding, the grants and the identity authority receipt are operator
  data. No agent session's vault login may write them.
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
header (base64url JSON, the encoding of ADR-098). ADR-098's
`L9-Identity-Assertion-HMAC` is not sent: its key would be one more secret in
the session.

Without that HMAC the assertion is the session's own statement. The session
writes it and sends it, and `assertion_digest` is an unkeyed SHA-256 that
whoever writes the object can compute. The service uses it to catch a mismatch
and to record what the session claims, never as proof. The service:

1. applies the checks ADR-083 and ADR-098 define for an assertion, except the
   HMAC: schema, digest, `result` equal to `resolved`, the Memory product, and
   the required provenance. ADR-083's receipt check applies: the four governing
   coordinates must equal the receipt the operator pinned in
   `L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`. A server with an agent binding
   and no valid receipt refuses to start. The receipt check shows that the
   assertion names the current registries, not that its statements are true;
2. refuses the request unless the asserted `actor_identity` equals the
   binding's `actor_ref` and the asserted `surface_identity` is one of the
   binding's `surface_refs`;
3. writes the asserted surface, product, release, runtime and constellation
   dimensions, unknowns included, and the assertion's digest to
   `metadata.claimed_identity` on every record the request writes. The server
   writes that key; no tool argument reaches it.

A missing or malformed assertion is refused; it is never inferred.

What is proven and what is claimed:

| Value | Source | Status |
|---|---|---|
| Actor | The binding for the token's verified client id | Server-derived |
| Surface, when the binding lists exactly one | The binding | Server-derived: sets `surface_ref`, stamped `surface:<surface_ref>` |
| Surface, when the binding lists more than one | The assertion | Caller claim: `surface_ref` stays null, stored as `claimed-surface:<surface>` |
| Product, release, runtime, constellation | The assertion | Caller claim |
| Session id | The session (*Session id*) | Caller claim |

`claude-code` has two surfaces, so its surface is a claim. A surface claim can
become server-derived only when it carries proof the session cannot produce,
for example the minter's signature over a surface the minter verified itself.
No such proof exists today; accepting one is a later record. A session that
writes its own assertion can choose what it claims. It cannot obtain a
server-derived surface or another actor.

### Session id

The assertion cannot tell two sessions of one actor apart. Its schema
(`56e0bb25`) has no session field. The producer
(`ops/memory/print_agent_assertion_env.py`, `Quantum-L9/Cursor-Governance`
`6067eef5`) always writes `runtime_identity` as `unknown`, and its evidence
digest records only whether a session id was present. Two concurrent sessions
therefore send the same assertion.

The session id travels separately, in an `L9-Session-Id` header that the same
host helper adds beside the token. Its value is the host's own session id, for
Claude Code `CLAUDE_CODE_SESSION_ID`. The service stores it in the existing
field `provenance.session_id` of every record the request writes, as a caller
claim. A write from an agent principal without it is refused, as ADR-111
refuses one without `repository`; a read does not need it.

It tells apart sessions that report their own id. It does not stop a session
from sending another session's id. Neither the header nor the server code that
reads it exists yet, so per-session attribution is not available until both
do, and no actor is bound before then.

### Principal

A bound client becomes a `MemoryPrincipal` with:

| Field | Value |
|---|---|
| `principal_type` | `agent` (new value) |
| `auth_method` | `oauth_agent_client_credentials` (new value). `oauth_client_credentials` stays the hook principal's alone (ADR-108) |
| `principal_id` | `agent:<actor id>:client:<client fingerprint>`, the form ADR-108 uses |
| `agent_id` | The actor id from the binding |
| `actor_evidence_refs` | One server-built reference: the variable's name and a digest of the binding, the form ADR-103 uses |
| `surface_ref` | The binding's surface when it lists exactly one, otherwise null |
| `oauth_client_id` | The verified client id |
| `user_id`, promote and maintain namespaces, administrator flags | Never set |

No `actor_ref` field is added: the actor coordinate is `agent_id` under the
registry prefix, as ADR-103 builds it. Records carry
`provenance.source_agent_id` equal to the actor id, set by the server.

**Write checks.** ADR-103's rule that a consequential tool needs
server-verified actor evidence applies to this `auth_method` too. An agent
principal reaches the tools an ADR-103 principal with a bound actor reaches. It
has no verified person, so ADR-103's consent evidence never applies to it: a
write that needs explicit evidence quarantines or is rejected.

**Trust.** The door cap is 0.8, the cap ADR-044 gives every other agent door.
Without its own row this `auth_method` would fall to ADR-044's 0.6 for an
unclassified method.

**Tags.** For agent principals only:

| Caller tag | ADR-044 today | Agent principal |
|---|---|---|
| `actor:` | Refused | Refused, unchanged, even when it names the right actor |
| `claimed-surface:`, `claimed-hook-surface:` | Refused | Refused, unchanged |
| `agent:` | Stored as sent | Stored when it names the principal's own actor id, otherwise refused |
| `surface:` | Equal to the server stamp: dropped as its duplicate. Otherwise stored as `claimed-surface:` with a warning | Equal to the server stamp: dropped as its duplicate. Otherwise refused |
| `hook-surface:` | Same rule as `surface:` | Refused; an agent has no hook stamp |

The stricter `agent:`, `surface:` and `hook-surface:` handling is a deliberate
behaviour change. The credential already names the actor, and the assertion is
the one place a surface claim is made, so a tag that says something else is a
contradiction. Agent principals skip ADR-044's transition (decision D25), which
ends in the same refusal. Person principals (ADR-103) and hook principals
(ADR-108) keep ADR-044's rules.

### Staged rollout

An actor is bound only when all of these hold:

1. Cursor-Governance's canonical resolver (`ops/memory/agent_identity.py`,
   `6067eef5`) yields a resolved actor and a resolved surface from host
   markers. Today that is `claude-code`, `cursor`, `manus` and `gemini`.
2. The actor has a way to put the token, the assertion and the session id on
   every request and to renew the token, and no accepted client rule forbids
   it.
3. Every item under *What must exist first* is closed.

How each actor would deliver its headers (client documentation read
2026-12-23):

| Actor | Path and renewal | Stage |
|---|---|---|
| `claude-code` | A Streamable HTTP server entry with a `headersHelper`. Claude Code runs the helper at session start and on reconnect, re-runs it after a `401` or `403`, and retries the call once ([Claude Code MCP](https://code.claude.com/docs/en/mcp)). As documented, that renews a 15-minute token. Not yet observed against this service. | First, once Cursor-Governance `CANONICAL_LAW.md` §8.10 item 4 (`6067eef5`) changes: today it gives the Claude MCP client to the account-managed connector, which signs in as the person. |
| `cursor` | None. The managed entry can hold no header, bearer or token (ADR-064, 2026-12-01; ADR-100, 2026-12-01), and ADR-098 records no way for Cursor to refresh a header. | Later. Needs a renewal path and amendments to both rules. |
| `gemini` | None shown. Gemini CLI documents custom `headers` for a server and no way to refresh them ([Gemini CLI MCP](https://geminicli.com/docs/tools/mcp-server/)). | Later. Needs a renewal path. |
| `manus` | None shown. Manus documents a server URL and a credential, and no way to renew it or add a per-session header ([Manus custom MCP](https://manus.im/docs/integrations/custom-mcp.md)). | Later. Needs a renewal path. |
| `codex`, `chatgpt` | Not examined. The resolver derives `codex` only from `L9_MEMORY_AGENT_ID`, with surface unknown, and has no resolver for `chatgpt`. | Later. Each needs a host-marker resolver and a path. |

A local stdio bridge is not a path: Cursor-Governance `CANONICAL_LAW.md` §8.10
item 1 does not accept one as the Memory transport. An actor in a later stage
is bound in a later change that adds its row here.

### What must exist first

Each of these is open today. No actor is bound until all are closed:

1. The minter service, with one vault identity per actor.
2. A session credential the minter can verify, for the surfaces of the actor
   being bound. No platform-issued session credential was found for a Claude
   Code cloud session.
3. Actor secrets and the Auth0 administration credential in stores that no
   agent session's vault login can read, and the binding, grants and receipt
   out of reach of its writes.
4. The host helper that sends the token, the assertion and `L9-Session-Id`.
   Whether Claude Code passes the host markers and `CLAUDE_CODE_SESSION_ID` to
   a `headersHelper` is not documented on the page read; it is checked first.
5. The server code this record describes (*Migration Impact*).
6. A check that the Auth0 plan's machine-to-machine quota covers the minters.
   The hook client has already exhausted it once (Cursor-Governance
   `docs/DEGRADED_MODE_CONTRACT.md`, 2026-12-01).

### Roles and private namespaces

A mode such as `/planner` is a governance profile, not identity, and is not
an authorization input here. A namespace meant for one consumer (for example
`founder.private`) is granted to the agent principal whose binding names it.
Granting it more narrowly than one actor, for example to a dedicated Plan
Keeper runtime, is a later decision and a later record.

## Alternatives Considered

- **One login per actor and surface pair (about eight).** Rejected by the
  Founder on 2026-12-15 in favour of one per actor. Surface is constrained by
  `surface_refs`, and it is a claim for an actor with more than one.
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
- Mint tokens inside the agent's runtime, as `run_vault_mcp_bridge.sh` binds
  its key. The session could read the same vault login.
- Treat the asserted surface as server-proven. The session writes it.
- Lower the Memory API's `token_lifetime` to 900 seconds. It also shortens
  person and hook tokens.
- Reuse `oauth_client_credentials` for agents. The contract reserves it for
  hooks, and a check keyed on it could not tell the two apart.
- Carry the session id in `runtime_identity`. That dimension names a running
  realization of the asserted product, not an agent session.

## Invariants

1. A user-less token is an agent principal only when its exact verified client
   id is bound in `L9_MEMORY_AGENT_PRINCIPALS_JSON` to one registered agent
   actor.
2. The principal's actor comes from server configuration and must equal the
   request's asserted actor; a mismatch, unknown or unresolved assertion is
   refused.
3. `surface_ref` comes only from a binding that lists exactly one surface.
   Nothing in a request sets it (ADR-103 invariant 3).
4. Every record an agent principal writes names its actor in server-set
   provenance, and carries the asserted dimensions and the session id labelled
   as claims.
5. An agent principal never carries a `user_id`, a promote or maintain grant,
   or administrator authority.
6. An agent token is never accepted more than 15 minutes (plus the 30-second
   skew) after it was issued.
7. No client secret, and no credential able to read or replace one, is
   reachable from an agent session.
8. Person OAuth (ADR-103) and hook principals (ADR-108) are unchanged.

## Consequences

- A bound actor stops signing in as the founder. Once every agent has moved,
  the founder's person login is the founder's alone, and its grant can be
  narrowed independently.
- Memory authorship becomes credential-backed per actor instead of tag-based.
  Surface, for an actor with more than one, and session stay claims.
- Sign-in has no human step; a lost or leaked secret is rotated by API.
- Cursor-Governance's resolver leaves release and runtime `unknown` today, with
  `product_ref` set to the memory product. Those gaps are recorded as unknown
  claims rather than refused, since only the actor is consequential.
- When Cursor-Governance projects a new identity revision, the operator pins
  the matching receipt in the same change, or every agent request is refused
  (ADR-083, 2026-12-01).
- This binding does not use the token variables in Cursor-Governance
  `environment/agents/agent_registry.yaml` (`6067eef5`). That registry gives
  each agent actor a `principal_id`, but a `token_env` only to `cursor`,
  `claude-code` and `manus`; operator decision D18 (2026-12-01) retired those
  of `codex` and `gemini`, and `chatgpt` has none.

## Security Impact

- New credential class: per-actor machine tokens. Authority is server
  configuration, never a token claim (L9-AUTH-001).
- One leaked actor secret exposes that actor's grant only, never the
  founder's or another actor's. A leaked administration credential exposes
  every actor.
- An agent session never holds an actor's secret or a login that can read one.
  It holds a session credential, which yields tokens for its own actor only,
  and an access token accepted for 15 minutes. Any session holding a live token
  can act as that actor until then.
- Concurrent sessions of one actor share its grant. This record does not
  isolate them from each other. The recorded session id separates honest
  sessions and is not evidence against a dishonest one.
- The assertion, the surface it names and the session id are caller-written.
  No authorization decision relies on them, except to refuse a mismatch.
- Revocation without a redeploy: delete or rotate the actor's Auth0 client,
  or delete its client grant, through the Management API. Auth0 documents that
  the old secret may still be accepted for up to 30 seconds after a rotation
  ([rotate client
  secret](https://auth0.com/docs/get-started/applications/rotate-client-secret),
  read 2026-12-23). After that no new token can be minted, and the service
  refuses tokens already issued once they are 15 minutes old.
- Logs and errors name clients by fingerprint only.

## Migration Impact

- New optional variable `L9_MEMORY_AGENT_PRINCIPALS_JSON`; absent, behaviour
  is ADR-108's.
- `L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON` becomes required on the hosted
  service as soon as one agent is bound.
- Contract changes in this package:
  - `MemoryPrincipal.principal_type` gains `agent`. The principal's validator
    admits it only with the new `auth_method`, an `agent_id` and actor
    evidence, and without a user, a hook envelope, a promote or maintain grant
    or administrator flags.
  - `auth_method` gains `oauth_agent_client_credentials`. The door trust caps,
    the actor-evidence check, the administrator refusal and the surface stamp
    recognise it.
  - The resource server reads the agent binding, applies the 15-minute maximum
    age to agent tokens, and reads `L9-Identity-Assertion` and `L9-Session-Id`
    for agent principals only.
  - `provenance.session_id` is set on agent-principal writes, and
    `metadata.claimed_identity` is a new server-written key. Neither changes
    the record schema.
  - The tag rules under *Principal*.
  - A verified projection of the actor and surface registries.
  - `docs/REMOTE_MCP_CONTRACT.md` gains an agent-principal section.
- No stored record or receipt changes shape.
- Operator steps, all by API with the administration credential, for each
  actor as it is bound (first `claude-code`): move and rotate the
  administration credential, create the actor's Auth0 machine client and its
  grant on the Memory API, write the secret to that actor's store, deploy its
  minter, pin the identity authority receipt, write the binding, redeploy.
  The Memory API's token lifetime is not changed.
- Until each bound actor's hosted witness passes, agents stay on the person
  connector under the existing grant for subject
  `google-oauth2|109720409360060239454`, with no promote (Founder ruling
  MC-A-FR-MB1). The founder's person grant is narrowed only after every bound
  actor's hosted witness has passed. An actor that is not yet bound still
  depends on that grant, so narrowing it narrows that actor too.

## Validation Requirements

- Unit: a bound client with a matching resolved assertion is admitted as
  `principal_type=agent` with server-set actor provenance; an unbound client,
  a client bound to an unregistered actor or to `human`, a duplicate actor
  binding, a client bound as both hook and agent, an actor mismatch, a surface
  outside `surface_refs`, a non-`resolved` result, a bad digest, a governing
  coordinate that differs from the pinned receipt and a missing assertion are
  each refused. An agent binding without a valid receipt stops startup.
- Unit, self-made assertion: a session that writes its own assertion, with a
  valid digest and copied governing coordinates, for each surface of a
  two-surface binding, gets a null `surface_ref`, no `surface:` stamp and a
  `claimed-surface:` tag. For a one-surface binding the stamp is the binding's.
- Unit, token age: a token inside its `exp` and more than 15 minutes 30 seconds
  past its `iat`, and one without `iat`, are refused for an agent; the same
  person and hook tokens are admitted as before.
- Unit, tags and trust: each row of the tag table; the 0.8 cap; a hook
  principal and a person principal keep ADR-044's behaviour.
- Unit, session id: two writes with different `L9-Session-Id` values store
  different `provenance.session_id` values; a write without one is refused.
- Integration over a socket: an agent token writes a record whose provenance
  names its actor and whose claims are labelled, and is refused a namespace
  outside its grant; person and hook tokens behave as before.
- Custody, run from inside an agent session of the actor being bound: reading
  that actor's client secret, another actor's client secret and the Auth0
  administration credential, with every credential and vault login the session
  can reach, all fail; its session credential is refused by another actor's
  minter; writing the binding, the grants or the receipt fails. The client
  secret and any vault login able to read one are shown absent from the
  session's environment, argv, files and child-process environment.
- Witness on the hosted service, for each actor when it is bound, first
  `claude-code`: it signs in with no human step, keeps working past one token
  renewal, and two concurrent sessions each write one record attributed to the
  actor, not to a person, with different session ids.
- No test exercises the live tenant.

## Rollback Conditions

For immediate revocation of one actor, delete or rotate its Auth0 client or
client grant through the Management API; no redeploy is needed and the service
stops accepting existing tokens within 15 minutes. The permanent unbind is to remove the
variable or a client's key and redeploy: those tokens are then refused again
with no code change. Revert this record and its code if an agent
principal is shown to act as another actor, to carry a person identity, or to
reach a namespace outside its binding.

## Supersedes / Superseded By

Amends, for agent principals only:

- ADR-100, the invariant that OAuth client identity does not prove an actor.
  Limited to a client-credentials token from a confidential client bound here
  to one actor. The surface half of the invariant stands.
- ADR-103, user-less tokens (invariants 1, 2 and 6).
- ADR-108, agents as actors of a machine client, and its invariant 1.
- ADR-102, the statement that the server does not limit token lifetime.
- ADR-083, the statement that OAuth deployments need no identity authority
  receipt, and the assertion's HMAC, which this door does not carry.
- ADR-044, the door trust caps and the caller `agent:`, `surface:` and
  `hook-surface:` tag rules. Its refusal of caller `actor:` and `claimed-` tags
  is unchanged.

Supersedes nothing. Builds on ADR-107 and ADR-111. Does not amend ADR-064:
Cursor is not bound until a later record changes its entry. Superseded by:
none.
