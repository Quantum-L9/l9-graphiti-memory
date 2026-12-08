# ADR-110: Reuse Attribution Dimensions

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-110-reuse-attribution-dimensions.md
layer: adr
owner: memory-control-plane
status: proposed
version: 0.1.0
updated: 2026-12-08
/L9_META -->

**Date:** 2026-12-08
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `memory.record_reuse` (`MemoryReuseEvent`,
`GeneratedDataService.record_reuse`) in `Quantum-L9/l9-graphiti-memory`
**Campaign:** memory-12-07-26, lane MEM-I5 (`docs/campaigns/memory-12-07-26/lanes/MEM-I5.md`);
Cursor-Governance#1541, memory side

## Status

Proposed. The Memory owner accepts or rejects it by merge decision. The same
pull request carries the contract fields and the service persistence it
describes. No retrieval, ranking, hook, grant, namespace or MCP-envelope
behaviour changes.

Evidence is cited at `Quantum-L9/l9-graphiti-memory` `main` `ce23acc6` and at
`Quantum-L9/Cursor-Governance` `main` `c9a6081` (written "CG" below).

## Context

Operator decision MEM3 (binding) says: "Memory reuse attribution must
distinguish retrieval, delivery, cognitive influence, resulting action and
independently established benefit. … Do not bypass a denied operation or
introduce another retrieval framework."

Today a reuse event cannot make those distinctions as data:

- `MemoryReuseEvent` (`src/l9_graphite_memory/contracts/generated_data.py`)
  carries `event_id`, `record_id`, a free-text `outcome` and an untyped `body`
  (`extra="allow"`).
- `GeneratedDataService.record_reuse` persists only `outcome` and `body` in the
  reuse record's metadata. Extra top-level keys validate but are not stored.
  CG's finalized event sends `consumer`, `use` and `evidence` at top level, so
  those reach the service and are dropped.
- `docs/campaigns/SCU_2026_12_MEMORY/M6_SIGNAL_LINKAGE.md` rates both "Changed
  behavior" and "Observed net benefit" as `insufficient`. A benefit that is only
  asserted is not evidence of benefit.

CG already has a reuse ladder, so this record must not invent a competing one.
`environment/agents/generated-data/retrieval/reuse_recorder.py` has:

- `ReuseStage`: `SELECTED`, `INJECTED`, `FINALIZED` (lines 90–93).
- Selection and injection are recorded locally only, with
  `proven_reuse: False` (lines 325–353).
- Only `finalize_outcome` dispatches to this service, as a `MemoryReuseEvent`
  carrying `outcome`, `evidence`, `validity_confirmed`, and
  `metadata.proven_reuse: True` (lines 355–404).
- Its module docstring says a memory "becomes proven reuse only when a task,
  verifier, or reviewer finalizes an outcome".

That finalization step merges three of MEM3's dimensions into one stage:
influence, action, and benefit.

## Decision

1. **Five optional attribution fields on `MemoryReuseEvent`.**
   - Each is `str | None`, defaulting to `None`. A present value is an
     **evidence reference**, an id or a URI, from 1 to 2048 characters. A field
     is never a boolean claim.
   - **An absent field means "not established".** It is never defaulted.

   | Field | Dimension | What the reference points to |
   | --- | --- | --- |
   | `retrieval_ref` | retrieval | the search or hydrate receipt that returned the record |
   | `delivery_ref` | delivery | what put the record into the agent's context (a context pack, an injected contract) |
   | `influence_ref` | cognitive influence | the agent's own stated use of the record |
   | `action_ref` | resulting action | the resulting change, such as a commit or pull request |
   | `benefit_ref` | independently established benefit | independent evidence (a test, an audit verdict or a metric) from an actor other than the reusing agent |

2. **Persistence.**
   - `record_reuse` stores the present fields, verbatim and in ladder order,
     under one metadata key, `attribution`.
   - When no field is present, the key is absent.
   - `outcome`, `body` and every other existing metadata key are unchanged.
   - `extra="allow"` stays, so existing callers, CG's finalized event included,
     validate exactly as before.
3. **Benefit is never established by the reusing principal.**
   - A `benefit_ref` is an opaque reference. Nothing in the request or in the
     store binds it to an actor, so the service cannot verify that it names an
     actor other than the authenticated principal.
   - The service therefore stores a supplied `benefit_ref` as
     `attribution.benefit_ref_unverified` and **never** as an established
     `attribution.benefit_ref`.
   - This holds for any principal, because no principal's word establishes it.
   - Establishing benefit is follow-up work: a verifier that resolves the
     reference to evidence authored by a different, authenticated actor. Until
     that exists, no reuse record carries an established benefit.
4. **Mapping of CG's `ReuseRecorder` stages.** The stages are CG's; this record
   adds no stage.

   | CG stage | Recorded where | Maps to | Notes |
   | --- | --- | --- | --- |
   | `SELECTED` (`record_selection`) | CG local state only | `retrieval_ref` | the selection evidence names the search or hydrate that surfaced the record |
   | `INJECTED` (`record_injection`) | CG local state only | `delivery_ref` | `injection_method` and `context_pack_id` identify the delivery |
   | `FINALIZED` (`finalize_outcome`), the agent's outcome | this service | `influence_ref` | the reusing agent's statement of use |
   | `FINALIZED`, a change the task produced | this service | `action_ref` | a commit or PR the finalization evidence names |
   | `FINALIZED`, `validity_confirmed` or a verifier/reviewer outcome | this service | `benefit_ref` (stored as `benefit_ref_unverified`) | only an actor other than the reusing agent can establish it |

   - CG's `proven_reuse: True` on finalization is a CG-side label. Under this
     record it does not imply an established benefit.
   - Splitting it is CG's to adopt; this record changes nothing in CG.
5. **No ranking or retrieval change.** The fields are stored, not read: no
   search, hydrate, ranking, scoring or retrieval path consults them.
6. **No hook calls `record_reuse`.** That is unchanged: `record_reuse` stays in
   `HOOK_FORBIDDEN_OPERATIONS` (`authz/hook_principal.py`, ADR-108).

## Alternatives Considered

- Boolean flags (`retrieved`, `delivered`, `influenced`, `acted`, `benefited`).
- A new reuse ladder, or a stage enum, defined in this package.
- Accept `benefit_ref` as established when the reference text names a
  different actor.
- Leave attribution in the untyped `body`.

## Rejected Alternatives

- **Boolean flags** are claims without evidence. M6 already shows asserted
  benefit is insufficient. A reference can be audited; a boolean cannot.
- **A new ladder** would compete with CG's `ReuseStage`, which MEM3 forbids
  ("do not … introduce another retrieval framework").
- **Trusting the reference text** would let the reusing principal establish
  its own benefit by writing another actor's name into a string. That is
  exactly what MEM3 rules out.
- **Untyped `body`** keeps the dimensions indistinguishable as data, which is
  the defect this record fixes.

## Invariants

- An absent attribution field is "not established" and is never defaulted.
- No reuse record carries an established `attribution.benefit_ref` while no
  verifier exists. A supplied benefit is stored only as
  `attribution.benefit_ref_unverified`.
- `MemoryReuseEvent` keeps `extra="allow"` and `body`, so existing callers
  validate unchanged.
- No retrieval or ranking path reads the attribution fields.
- No hook principal can call `memory.record_reuse` (ADR-108).

## Consequences

- The five MEM3 dimensions become distinguishable as typed data on new reuse
  records.
- Consumers can report, per dimension, what is established and what is not.
- Existing records are not migrated. They have no `attribution` key, which
  correctly reads as "not established".
- Benefit stays unestablished system-wide until the verifier exists. That is
  honest, and it is the point.

## Security Impact

- References are bounded strings, so an oversized or empty value is refused at
  validation.
- They are stored, never dereferenced or fetched, so no new egress or
  server-side request exists.
- A reference may name an internal artifact. It goes into the reuse record's
  metadata in the same namespace, under the same grants as today.

## Migration Impact

- Additive and optional. No existing caller changes, and no stored record is
  rewritten.
- CG may start sending the fields, mapped as in Decision 4, at its own pace.

## Validation Requirements

`tests/unit/test_reuse_attribution.py` proves:

- each field round-trips into stored metadata;
- absent fields stay absent;
- a reuse carrying only `retrieval_ref` is accepted;
- a self-asserted benefit is never stored as established;
- existing callers without attribution still validate;
- an empty reference is refused.

The existing record_reuse suites pass unchanged.

## Rollback Conditions

Reject or supersede this decision if any of these holds:

- The Memory owner defines attribution elsewhere, for example in a CG-owned
  contract this package consumes.
- A benefit verifier is designed whose evidence model needs a different shape
  than a reference string.
- Storing the references is found to expose data that the reuse record's
  namespace grants should not.

Rolling back removes the five optional fields and the `attribution` metadata
key. Records already written keep the key, which then reads as inert history.

## Supersedes / Superseded By

Supersedes nothing. Builds on ADR-080 (quarantine review), ADR-108 (hooks
cannot record reuse) and the M6 signal-linkage findings.

## Note (2026-12-08): offline reuse-value report

**Status:** Proposed. Campaign memory-12-07-26, lane MEM-I7
(`docs/campaigns/memory-12-07-26/lanes/MEM-I7.md`).

Decision 5 says the attribution fields are stored, not read. This note narrows
that, and changes nothing else:

1. An offline report may read the attribution fields. The report is
   `tools/assurance/reuse_value_report.py`. Its input is saved
   `l9-memory list` results or synthetic fixtures. It makes no live call and
   writes nothing to memory.
2. Ranking and retrieval never read them. No search, hydrate, planner or
   admission path consults `metadata.attribution`.
3. V-6 (established benefit) stays 0 until an independent verifier exists. A
   stored `benefit_ref_unverified` is reported apart as V-6u, labelled
   "asserted, not established", and never added to V-6.
