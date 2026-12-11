# ADR-109: Hook-Written Continuations Append; Supersession Stays With MAINTAIN

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-109-hook-continuation-supersession.md
layer: adr
owner: memory-control-plane
status: accepted
version: 1.0.0
updated: 2026-12-11
/L9_META -->

**Date:** 2026-12-08
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** session continuations admitted through `memory.ingest_governed_candidate`
on the hosted `l9-memory-server` in `Quantum-L9/l9-graphiti-memory`
**Campaign:** memory-12-07-26, lane MEM-C2 (`docs/campaigns/memory-12-07-26/lanes/MEM-C2.md`)

## Status

Accepted (2026-12-11) by the Memory owner: Option A — hook- and relay-written
continuations append without `supersedes`; supersession stays with MAINTAIN;
consumers select the newest continuation per repository and task signature.
Nothing in this record changes code, a grant, an envelope or a deployment profile.

Evidence is cited at `Quantum-L9/l9-graphiti-memory` `main` `655e54c` and at
`Quantum-L9/Cursor-Governance` `main` `4f4b22fddba800532302ef53e4091ae09de3a171`
(written "CG" below).

## Context

### What Cursor-Governance requires

CG `CANONICAL_LAW.md` §8.12 item 6 (lines 2120–2122):

> **One store, one supersession chain.** `relay` and `hosted` both land in the
> hosted `MemoryService`, so a continuation admitted by either supersedes the
> other's; neither supersedes a `local` reference, nor the reverse.

CG puts that into effect at session close. `ops/graphiti/hydration/close_session.py`
lines 665–676 attach `supersedes=[previous]` to every continuation candidate.
`previous` is this session's last admitted continuation in the same store
(`_previous_continuation`, lines 156–185; `ops/memory/hook_carrier.py`
`store_of`, lines 124–133, puts `relay` and `hosted` in one store).

### What the service enforces

1. **Superseding a record requires MAINTAIN.** The ACTIVE → SUPERSEDED
   transition requires `AuthorizationAction.MAINTAIN`
   (`src/l9_graphite_memory/services/memory_service.py` line 159).
   `_authorize_admission` (lines 474–510) adds that check to any write whose
   `supersedes` is non-empty, whatever grant admits the write. Without it, the
   verdict carries `SUPERSEDE_REQUIRES_MAINTAIN` (lines 251–256). The write path
   calls it at line 551 and returns a `REJECTED` receipt (line 601).
2. **A rejected supersession rejects the whole candidate.** Governed-candidate
   ingest passes the candidate's `supersedes` into the write
   (`src/l9_graphite_memory/services/generated_data.py` lines 60, 109). A
   refusal returns `REJECTED` with `storage_committed=False` (lines 112–129).
   So the **new continuation is not stored**, not just left un-chained.
3. **A hook principal holds no MAINTAIN grant.** `HookPrincipalBinding`
   declares `read_namespaces` and `write_namespaces` only
   (`src/l9_graphite_memory/authz/hook_principal.py` lines 113–125). The
   principal built from it sets no `maintain_namespaces` (lines 241–257).
   `NamespacePolicy` answers MAINTAIN from `principal.maintain_namespaces`
   alone (`src/l9_graphite_memory/authz/policy.py` lines 41–42).
4. **The agent doors hold no MAINTAIN grant either.** Re-verifying the lane
   premise that "the relay carrier (agent principal) may succeed" found it
   does not hold in code:
   - The OAuth door's grant has no `maintain_namespaces` field
     (`src/l9_graphite_memory/authz/oauth.py` lines 557–561), and its principal
     sets none (lines 846–849).
   - The signed-assertion door refuses a `maintain_namespaces` key: "the door
     has never granted maintain authority"
     (`src/l9_graphite_memory/authz/signed_assertion.py` lines 73–76). Its
     principal sets none (lines 183–185).
   - Only the local CLI/stdio principal is given MAINTAIN over its own write
     namespace (`src/l9_graphite_memory/runtime.py` line 500). That is CG's
     `local` carrier, which §8.12 item 6 keeps out of the hosted chain.

   The relay carrier is a carried connector call (CG §8.12 item 4, lines
   2109–2116), so on the OAuth door its principal has no MAINTAIN either.
   **UNKNOWN:** whether the deployed hosted service also admits a
   statically configured principal with `maintain_namespaces`
   (`src/l9_graphite_memory/config/models.py` line 48) and whether any carrier
   uses it. No receipt cited here shows the deployed grant configuration.
5. **`memory.close` never supersedes.** `MemoryService.close` (lines 1273–1304)
   writes a `META` record and passes no `supersedes`. The continuation chain is
   formed only by the governed-candidate path above, not by `close`.

### The defect

The lane brief describes two divergent outcomes: hosted refused, relay
admitted. The code shows the outcome is **uniform, and worse**. On the hosted
store, every continuation that names a predecessor is refused whole, whichever
carrier sends it. The first continuation of a session (no predecessor) is
admitted. Each later close of the same session (a resumed conversation, a
Phase B refinement) is `REJECTED` and lost. CG §8.12 item 3 (lines 2104–2106)
treats a `rejected` receipt as a final verdict that is never rerouted. CG
hydration then keeps resuming from the first, stale capsule.

So §8.12 item 6's "supersedes the other's" never happens on the hosted store.
The only working supersession chain is the `local` one.

### How hydrate picks the capsule

CG `ops/memory/hydration.py` `select_continuation` (lines 250–337) reads
continuation records from a search and keeps those matching the repository and
task signature. It orders them by the canonical record's `created_at`
(falling back to `recorded_at`, line 292) and takes the newest
(`pool.sort(..., reverse=True)` and `pool[0]`, lines 327–328). It does **not**
read lifecycle state. The newest capsule wins whether or not its predecessor was
superseded, provided the search returned it. The service's own
`MemoryService.hydrate` (lines 1596 onward) is a relevance-ranked search
bounded by `max_records`; it does not choose a continuation.

## Alternatives Considered

### Option A — hooks append; supersession stays with the maintenance principal

Hooks and relay send each continuation without `supersedes`. Every
continuation is admitted under the existing WRITE grant. Retiring the older
continuations of one chain is consolidation. ADR-075 gives consolidation to a
maintenance principal holding per-namespace MAINTAIN ("A maintainer can
consolidate, supersede, and archive", ADR-075 *Decision*).

- **§8.12 item 6 (single chain).** One store still holds one ordered chain per
  repository and task: hosted and relay records interleave by `created_at` in
  the same `MemoryService`. Between maintenance runs, several continuations of
  one chain are ACTIVE, so "supersedes the other's" is delayed, not immediate.
  CG §8.12 item 6 needs an amendment to say that: ordered by `created_at` at
  write time, superseded by maintenance. That amendment is CG's to make.
- **Hosted carrier.** Each continuation is admitted. The defect above (lost
  continuations) ends. No hook grant changes.
- **Relay carrier.** Same as hosted; no agent-door grant changes.
- **Hydrate's choice.** Unchanged and correct: `select_continuation` takes the
  newest by `created_at` (CG `ops/memory/hydration.py` lines 327–328) and never
  depended on SUPERSEDED state. Residual risk: until maintenance runs, older
  ACTIVE continuations compete for the search's `max_records` slots. If the
  newest is ranked out, the reader falls back to an older one. Maintenance
  consolidation bounds that.
- **Authority.** No new primitive. No grant widening. Writers do not retire
  shared records, which ADR-075 *Context* already rejected ("give every writer's
  credentials the authority to rewrite shared memory").
- **Gap.** The current planner cannot consolidate continuations. Its
  `supersede` operation keys on a structured assertion's subject and predicate
  (`src/l9_graphite_memory/maintenance/planner.py` lines 91–101, 426–436). A
  governed-candidate write sets no assertion (`generated_data.py` line 60
  request), so `_assertion_key` returns `None` and no continuation is matched.
  Option A needs a new bounded maintenance operation (follow-up below).
- **Scheduling.** Operator decision MEM1 disables the unconfigured GitHub-hosted
  nightly maintenance schedule. Memory-owned maintenance belongs inside the
  authorized Memory deployment boundary. Option A's consolidation runs there,
  under ADR-075's existing lifecycle. It adds no new ingress and no automatic
  read.

### Option B — a non-MAINTAIN "supersession request" that admission resolves

The writer asks admission to supersede named predecessors. Admission grants the
transition under WRITE alone when narrow conditions hold (for example, same
namespace, same continuation schema, same repository and task signature, same
writing principal).

- **§8.12 item 6 (single chain).** Met immediately as written, for both remote
  carriers.
- **Hosted carrier.** Admitted, if the conditions hold. A hook principal
  carries no `agent_id` or actor evidence (`hook_principal.py` module
  docstring, lines 17–21). Every hook record is written by one client, so a
  "same writing principal" condition gives no per-session separation. A hook
  could retire any continuation in its write namespaces that matches the
  schema.
- **Relay carrier.** Admitted under the agent's WRITE grant on the same
  conditions. It could also retire a hosted-written continuation, and the
  reverse, which is the cross-carrier link §8.12 item 6 asks for.
- **Hydrate's choice.** Unchanged (newest by `created_at`). Superseded
  predecessors stop crowding the search, so the residual risk under A goes
  away.
- **Authority.** Retiring current truth stops requiring MAINTAIN for one class
  of record. That moves an ACTIVE → SUPERSEDED transition into WRITE, so a
  WRITE grant can now do something it could not. This is the widening the lane
  boundary forbids (MEM3/MEM9), in effect if not in field name. It reverses
  ADR-007 / F06 as `_authorize_admission` states it (lines 480–488). It adds a
  new admission primitive, which MEM5 ("no new semantic primitives") rules out.
  The conditions would also become a second lifecycle authority beside
  `_LIFECYCLE_TRANSITIONS` (lines 157–164).

## Decision

Proposed: **Option A.** Hook-written and relay-carried continuations append. They are
admitted under WRITE without `supersedes`. Retiring older continuations of a
chain is a bounded maintenance operation under MAINTAIN (ADR-075), run inside
the Memory deployment boundary (MEM1). No hook grant, agent-door grant or
envelope widens.

Option B is rejected. It gets immediate single-chain supersession by moving a
MAINTAIN transition into WRITE, a grant widening and a new primitive. Option A
reaches the same chain through authority that already exists. The only cost is
the delay between write and consolidation, and hydrate's reader does not depend
on that consolidation.

## Rejected Alternatives

- **Option B** (above): rejected because it moves the ACTIVE → SUPERSEDED
  transition from MAINTAIN into WRITE and adds an admission primitive.
- **Grant MAINTAIN to the hook principal** (a `maintain_namespaces` field on
  `HookPrincipalBinding`, lines 113–125): not evaluated as an option. It widens
  a hook grant, which operator decisions MEM3 and MEM9 forbid for this lane, and
  it gives automatic callers the authority ADR-075 withholds from writers.
- **Grant MAINTAIN through the OAuth or signed-assertion agent door:** rejected
  for the same reason. The signed-assertion door refuses that key by design
  (`signed_assertion.py` lines 73–76).

## Invariants

- Superseding a record requires MAINTAIN on its namespace
  (`memory_service.py` lines 157–164, 474–510). Unchanged.
- No hook principal and no agent door gains MAINTAIN, and no hook envelope
  gains an operation, record class or namespace.
- A continuation chain is ordered by the canonical record's `created_at`, never
  by a capsule's own clock (CG `ops/memory/hydration.py` lines 250–337).
- Consolidation is additive: superseded continuations keep their content,
  evidence and history (ADR-075 *Consolidation is additive*).
- No automatic Memory read is added (MEM3, MEM8).

## Consequences

- No continuation is lost to a supersession refusal once CG stops sending
  `supersedes` on the remote carriers.
- Between maintenance runs, a chain can hold more than one ACTIVE continuation.
  Hydrate still resumes from the newest one it retrieves.
- CG §8.12 item 6 as written ("a continuation admitted by either supersedes the
  other's") does not hold today on the hosted store, and does not hold
  immediately under this decision. CG needs an amendment.
- The `local` carrier keeps its MAINTAIN over its own write namespace
  (`runtime.py` line 500) and may keep superseding locally. That is unchanged and
  outside §8.12 item 6's hosted chain.

## Security Impact

Neutral to positive. No grant, envelope or door gains authority. Option A keeps
the rule that a writer cannot retire shared records. ADR-075 adopted that rule so
that one writer's credentials cannot rewrite what others wrote. A hook
principal, which has no actor and is shared by every hooked session, stays
unable to retire any record.

## Migration Impact

None in this record. Today, on the hosted store, continuations that name a
predecessor are rejected and were never stored, so there is nothing to migrate.
Continuations that were admitted stay ACTIVE until the follow-up maintenance
operation consolidates them. CG keeps its current behavior until follow-up 4
ships. Until then, hosted and relay closes after a session's first continuation
keep being rejected.

## Follow-up work (not in this lane)

Memory (`Quantum-L9/l9-graphiti-memory`):

1. A bounded maintenance operation that consolidates continuation chains.
   Group ACTIVE records whose metadata `payload_schema` is
   `cursor.continuation/v2` by namespace, `repository_identity` and
   `task_signature`. Keep the newest by `created_at`, and supersede the rest
   through the existing MAINTAIN path. This needs a `MaintenanceOperation`
   member (`src/l9_graphite_memory/contracts/enums.py` lines 102–112), a
   planner method beside the assertion-keyed `supersede`
   (`src/l9_graphite_memory/maintenance/planner.py`), and tests. It needs no
   ingestion field (ADR-075 *No ingestion surface*).
2. Schedule that operation inside the Memory deployment boundary, under the
   existing maintenance lifecycle, per MEM1. No GitHub-hosted runner gets
   database access.
3. Optional and separate: make a candidate refused only for its `supersedes`
   report that reason distinctly, so a producer can tell "chain link refused"
   from "content refused". This must not admit the candidate; that would be a
   behavior change for its own decision.

Cursor-Governance (routed by the CTO; nothing here edits CG):

4. Stop attaching `supersedes=[previous]` when the carrier's store is `hosted`
   (`ops/graphiti/hydration/close_session.py` lines 665–676), keeping it for
   `local`.
5. Amend CG `CANONICAL_LAW.md` §8.12 item 6 (lines 2120–2122). The hosted chain
   is one chain ordered by `created_at`, and the Memory maintenance principal
   performs its supersession.

## Validation Requirements

- A hosted-door integration test shows that a hook principal's continuation
  naming a predecessor is `REJECTED` today with `SUPERSEDE_REQUIRES_MAINTAIN`,
  and that the same continuation without `supersedes` is admitted.
- The maintenance operation's tests show one ACTIVE continuation per
  namespace, repository and task after a run, with predecessors SUPERSEDED and
  unchanged in content.
- No test, grant or envelope grants MAINTAIN to a hook principal or an agent
  door.

## Rollback Conditions

Reject or supersede this decision if any of these holds:
- The Memory owner authorizes a hook or agent-door MAINTAIN grant by a separate
  decision.
- Consolidation cannot be scheduled inside the Memory deployment boundary, so
  continuations would accumulate without bound.
- Hydrate retrieval measurably misses the newest continuation because older
  ACTIVE ones crowd the search.

Rolling back this record changes no code. The follow-up work is where code
would change.

## Supersedes / Superseded By

Supersedes nothing. Builds on ADR-007 (MAINTAIN for supersession), ADR-075
(scheduled maintenance) and ADR-108 (envelope-bound hook principal).
