# M1 learning-loop capture — lifecycle boundaries (SCU-2026-12-m-activation / TASK-101)

Repo: `Quantum-L9/l9-graphiti-memory`. Task: `TASK-101`.

This document specifies, for the M1 learning loop, what is captured at each
lifecycle boundary and the governed generated-data candidate type it maps to.
It is a specification, not a code change: every type named here already exists
in `CANDIDATE_CLASS_MAP`
(`src/l9_graphite_memory/contracts/generated_data.py`), and the mapping is
enforced by the existing generated-data contract at admission.

## 1. Objective

Specify capture at seven lifecycle boundaries so the learning loop persists
exactly the knowledge each boundary produces, using only the existing
governed-candidate types. No new candidate type or memory class is introduced,
no transcript is captured, and the hook-principal envelope is unchanged.

## 2. Invariants

1. Every boundary maps onto a key of `CANDIDATE_CLASS_MAP`; the contract maps
   that type to its stored `MemoryClass` (M-H1). No type maps to `identity` or
   `preference`.
2. No new candidate type, no new `MemoryClass`, and no addition to
   `CANDIDATE_CLASS_MAP`. An unknown or invalid type stays a typed refusal,
   never a default.
3. No transcript capture. `session_continuation` carries a structured
   producer-owned capsule (`payload_schema` + `structured_payload`), never raw
   agent or chat transcript. Raw packets remain Cursor-Governance-owned and are
   not stored in memory.
4. No hook privilege change. `record_reuse` stays in
   `HOOK_FORBIDDEN_OPERATIONS` and is absent from `HOOK_OPERATION_TOOLS`, so a
   hook principal can never record reuse telemetry. A reuse observation as
   *learning* is a governed candidate, not a `record_reuse` call.

## 3. Mapping

| Lifecycle boundary | Candidate type (`primary_class`) | Stored `MemoryClass` |
| --- | --- | --- |
| verified discovery | `repository_fact` | `semantic` |
| rejected approach | `rejected_approach` | `decision` |
| reusable audit finding | `dependency_finding` | `observation` |
| successful intervention with applicability | `context_requirement` | `constraint` |
| outcome evidence refs | `artifact_lineage` | `meta` |
| handoff discovery | `session_continuation` | `semantic` |
| reuse observation | `dependency_finding` | `observation` |

`implementation_surface` remains a supported type but is intentionally not
assigned to any M1 boundary: none of the seven boundaries captures
implementation-surface knowledge, and the spec does not force a boundary onto a
type whose semantics it does not carry.

## 4. Per-boundary capture

1. **verified discovery → `repository_fact`** — a discovered, verified fact
   about the repository (for example the canonical durable write boundary).
   Evidence rides in `observed_units` / `derived_units`.
2. **rejected approach → `rejected_approach`** — a decision that an approach
   was tried and rejected, with the reason, so it is not retried.
3. **reusable audit finding → `dependency_finding`** — an observed audit
   finding (dependency or contract) kept reusable across tasks.
4. **successful intervention with applicability → `context_requirement`** — the
   applicability conditions under which a successful intervention applies,
   recorded as a constraint so the intervention is reused only where it
   applies.
5. **outcome evidence refs → `artifact_lineage`** — evidence references linking
   an outcome to the artifacts and revisions that produced it.
6. **handoff discovery → `session_continuation`** — a structured continuation
   capsule carrying what was discovered for the next session; the statement is
   its human-readable summary and the capsule rides losslessly in
   `structured_payload`.
7. **reuse observation → `dependency_finding`** — an observation that a memory
   record was reused and the outcome observed (learning), distinct from the
   `record_reuse` telemetry operation.

## 5. What M1 does not change

- No new candidate type or class; `CANDIDATE_CLASS_MAP` is untouched.
- No transcript capture; raw subagent packets stay out of memory.
- No hook-principal change; `record_reuse` remains forbidden for hooks and
  unlisted in `HOOK_OPERATION_TOOLS`.

## 6. Validation

`tests/unit/test_learning_loop_capture.py` proves that each example candidate
satisfies `GovernedMemoryCandidate` and is admitted by the generated-data
contract, and that `record_reuse` is refused for a hook principal.
