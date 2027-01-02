# ADR-044: Authority, Trust, Confidence, and Relevance Separation

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-044-authority-trust-confidence-and-relevance-separation.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-01
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Memory packs and legacy code used trust ladders, role weights, confidence, and importance interchangeably.

## Decision

Authority controls permitted actions. Trust describes source reliability. Confidence describes evidence strength. Relevance describes query match. Importance describes durable operational value. Recency influences ranking. These are separate fields and policies.

## Alternatives Considered

- Collapse all signals into one score
- Let high-authority sources bypass evidence
- Use confidence as authorization

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- No score grants namespace access
- High authority does not guarantee factual truth
- Ranking factors remain inspectable

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Contract field tests
- Policy separation review
- Negative authorization/ranking tests

## Rollback Conditions

Map legacy composite scores into metadata and start canonical factors at neutral defaults.

## Supersedes / Superseded By

Formalizes a key harvest conclusion across all packs.

No later ADR supersedes this decision as of 2026-12-01. The amendment below refines it.

## Amendment 2026-12-01 — Trust is capped per door

Campaign MEM-STATE-01, slice M-D (lane L4); operator decision D14 (question
Q2, option A). Findings X6 and X8 of the executable specification: any MCP
caller could set `source_trust` to 1.0 through `memory.write_agent`, and any
caller could write a `hook-surface:` tag.

**Decision.** A door bounds the trust a caller may assert; it never grants
trust. `MemoryService` clamps `provenance.source_trust` at admission
(`_admit_once`), so every write path, including the server-built ones, is
covered:

| Door (`auth_method` / `principal_type`) | Cap |
|---|---|
| operator CLI and maintenance (`local`), human door (`stdio-human-door`) | 1.0 |
| signed agent (`stdio-agent-assertion`, `http-agent-assertion`) | 0.8 |
| OAuth agent (`oauth`) | 0.8 |
| other agent-reachable doors without a verified secret (`bearer`, `stdio-local`, `http-auth-disabled`) | 0.8 |
| hook (`principal_type: hook`) | 0.6 |
| any unclassified `auth_method` | 0.6 (fails closed) |

A caller may lower its trust and may never raise it above its door's cap. A
value above the cap is stored at the cap and the write receipt carries a
`source_trust_clamped` warning; it is not refused. An omitted `source_trust`
on an MCP write is the door's cap. The server-built session-close record and
the deletion tombstone carry their principal's cap.

**Surface stamp.** The server writes the surface as a server-reserved tag:
`surface:<surface_ref>` from the OAuth actor binding when the operator bound
one (unknown stays unstamped), and `hook-surface:<surface>` from a hook
envelope, as before. A caller `actor:` tag is refused on every MCP door; a
caller `surface:` or `hook-surface:` tag follows the transition rule below. No
provenance field is added and no schema version moves.

**Why this does not collapse the separation above.** Trust still grants no
namespace access and still does not mean truth; authority still decides what
a principal may do. The cap only stops a principal from asserting more
source reliability than its door can vouch for: a component may not expand
its own authority (L9-AUTH-001), and a self-assigned 1.0 was that. Ranking
reads trust exactly as before.

**Rollback.** Remove the clamp; stored records keep the capped values, which
are valid `source_trust` values under every earlier release.

### Transition: caller surface tags (2026-12-01, decision D25)

The pinned Cursor-Governance client stamps surface tags on its own writes:
its agent-write builder sends `agent:<id>` and `surface:<surface_id>`, and its
hook lane sends `hook-surface:<s>` on both the hosted carrier
(`memory.ingest` as the hook principal) and the relay (`memory.write_agent`
through the account connector, an OAuth agent). Refusing those tags would
refuse every write that client makes, so until it stops sending them, on
every MCP door:

- A caller `surface:` or `hook-surface:` tag **equal** to the surface the
  server stamps for that principal on that door is dropped as its duplicate;
  the server stamp is stored once.
- Any other caller value, including one on a door with no server-derived
  surface (signed agent, operator, an OAuth principal with no bound surface,
  `surface:` on the hook door, `hook-surface:` on any non-hook door), is
  stored as `claimed-surface:<s>` / `claimed-hook-surface:<s>` and the receipt
  carries a `surface_tag_claimed` warning. A claimed tag can never equal or
  impersonate a server stamp.
- A caller `claimed-surface:` or `claimed-hook-surface:` tag is refused (the
  server alone writes them). A caller `actor:` tag is refused. `agent:` is not
  reserved and is stored as sent.

A later release refuses caller `surface:` and `hook-surface:` tags outright,
once Cursor-Governance pins a release that no longer sends them.

## Amendment 2026-12-23 — Agent principals (ADR-112)

ADR-112 (proposed 2026-12-15) binds when the decision owner merges it. For
agent principals only, it adds a 0.8 row to the door cap table above and
refuses three caller tags this record stores or rewrites: an `agent:` tag that
names another actor, a `surface:` tag that is not the server stamp, and every
`hook-surface:` tag. The refusal of caller `actor:` and `claimed-` tags, and
every rule for the other doors, is unchanged. See
[ADR-112](ADR-112-per-actor-agent-principals.md).
