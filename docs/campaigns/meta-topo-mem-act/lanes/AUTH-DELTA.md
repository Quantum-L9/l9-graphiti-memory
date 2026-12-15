# Lane AUTH-DELTA: smallest authorization delta and this account's OAuth subject

Campaign meta-topo-mem-act, master directive MC-A317 items 2 and 3, Founder
rulings FD-1 and FD-2. CTO session_013kCcgNL9XYYGMqHLiZe3DR, builder 3.
Repository `Quantum-L9/l9-graphiti-memory`, base `main` `cdcd735e`.
Deliverable: [`../AUTH-DELTA.md`](../AUTH-DELTA.md).

## Brief (as relayed)

> Keep three outcomes separate: (a) agent connector availability; (b) hosted
> Topology ingestion P3-5, which the Founder confirms runs through the governed
> deployment runner and does NOT need an agent's `l9.constellation/*` write
> grant; (c) cross-principal consumption.
>
> 1. Table: principal | operation | namespace | existing | proposed | why
>    needed | unblocks (a/b/c). "existing" comes from live config or the ADR,
>    with secrets omitted, and every row cites file:line at a pinned SHA. Do
>    not broaden: drop every grant not strictly required (for example promote,
>    or `l9.constellation/*` write), and say why each was dropped.
> 2. This account's NEW OAuth subject: state exactly how it is obtained
>    (issuer, claim, the artifact it appears in) and whether it can be
>    determined without enabling the claude.ai L9-Memory connector. If it
>    cannot, say so with evidence. Never guess a value.

## Acceptance

- Every table row cites file:line at a pinned SHA, and every proposed grant
  names the outcome (a/b/c) it unblocks.
- The OAuth-subject section names the issuer, the claim and the artifact. It
  gives a yes/no answer, backed by evidence, on whether the subject can be
  determined without the connector.
- All checks are green at the live head, and `mergeable_state` is neither
  behind nor blocked.

## Change

| Path | What |
|---|---|
| `docs/campaigns/meta-topo-mem-act/AUTH-DELTA.md` | The delta: 7 rows, the dropped grants, and the OAuth subject |
| `docs/campaigns/meta-topo-mem-act/lanes/AUTH-DELTA.md` | This spec |

Docs only. There is no change to source, workflow, configuration, tests,
secrets, grants or deployment.

## Decisions (lane-local)

- **"Existing" is what the repository records.** Live grant values sit in
  Infisical, and this lane reads no secret value. Each live value is UNKNOWN.
  The one repository observation is the 2026-12-12 witness refusal.
- **PROMOTE is dropped for the new subject.** The cost is named: the swarm
  lane-close `memory_synthesize_procedures` is refused on this account.
- **Row 7 takes the plan's exact namespaces, not `l9.constellation/*`.** Grant
  globs match across `/`.
- **The hook principal is listed unchanged at its ADR-111 value.** It is
  account-independent and is part of outcome (c).
- **The OAuth subject: no.** An agent cannot determine it without a tenant
  token. A no-write read through the connector returns it in the refusal
  message. The Management API route has UNKNOWN preconditions.
- **The prior account's subject is cited only by line, never written out.**

## Evidence

- Pins: Memory `cdcd735e`, Cursor-Governance `6067eef5`, Topology `1f383778`,
  l9-deploy `5735362b`.
- l9-deploy runner search (row 7 gap): a read-only helper subagent ran the
  greps. The builder confirmed the Topology side, `TOPO-FMT.md:70-94` and
  `P3-2/run.sh:31,157-160`, directly.
- Vendor documentation: Auth0 "Identify users" and "JSON Web Token claims",
  fetched 2026-12-15. Both are silent on whether `sub` equals `user_id`.
  Context7 is unauthenticated on this surface.
