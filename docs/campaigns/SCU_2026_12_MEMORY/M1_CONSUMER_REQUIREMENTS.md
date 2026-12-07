# M1 consumer requirements — Cursor-Governance hook and envelope changes (SCU-2026-12-m-activation / TASK-102)

Repo: `Quantum-L9/l9-graphiti-memory`. Task: `TASK-102`.

This document is the consumer-requirements companion to `M1_LEARNING_LOOP.md`
(TASK-101). It states, as requirements, every Cursor-Governance hook or envelope
change the M1 learning loop needs. The l9-graphiti-memory side does not edit
Cursor-Governance: each item below is a requirement the Cursor-Governance
hook/envelope configuration must satisfy, not an edit, and this task makes no
Cursor-Governance change.

## 1. Objective

The M1 learning loop makes an agent search eligible namespaces for applicable
discoveries before starting work and record reuse after a discovery is used,
using only operations that already exist in the memory control plane. This
document lists the hook and envelope changes the Cursor-Governance side must
make for that loop to run, and the one privilege it must not grant.

## 2. Loop consumer behavior (existing operations only)

| Step | Behavior | Existing operation |
| --- | --- | --- |
| Before work | Search every eligible namespace — the namespaces the principal holds a READ grant for — for applicable discoveries | `l9-memory search` / `memory.search`; `l9-memory hydrate` / `memory.hydrate`; generated-data context `l9-memory search-context` / `l9-memory hydrate-context` |
| After use | Record the reuse outcome; never mutate or delete the source record | `l9-memory record-reuse` / `memory.record_reuse` (agent lane) |
| Capture at a boundary | Persist each lifecycle-boundary discovery as a governed candidate | `l9-memory ingest-governed-candidate` / `memory.ingest_governed_candidate` (hook lane `ingest_candidate`) |

No new candidate type, memory class, CLI command, MCP tool, or hook operation is
introduced. `CANDIDATE_CLASS_MAP` is untouched (`M1_LEARNING_LOOP.md` §2).

## 3. Cursor-Governance hook and envelope requirements

Each requirement names the hook/envelope change the loop needs. "Never" items
are constraints the envelope must keep satisfying.

| # | Requirement | Existing service operation | Rationale |
| --- | --- | --- | --- |
| R1 | Bind `search` (and `hydrate` for bounded hydration) in the hook envelope, and grant `read_namespaces` over every eligible namespace the loop may read — explicit repository/campaign namespaces, or the `@l9-repositories` derived token expanded by ADR-107. | `memory.search`, `memory.hydrate` | The loop reads memory before work; the SessionStart read must reach the same eligible namespaces the agent searches. |
| R2 | Bind `ingest_candidate` in the hook envelope, and grant `record_classes` `semantic`, `decision`, `observation`, `constraint`, `meta` — exactly the stored classes the seven lifecycle boundaries resolve to (`M1_LEARNING_LOOP.md` §3). | `memory.ingest_governed_candidate` | Every lifecycle boundary is captured as a governed candidate through this one hook operation. |
| R3 | Never grant `record_reuse` to a hook principal: `record_reuse` must stay in `HOOK_FORBIDDEN_OPERATIONS` and absent from `HOOK_OPERATION_TOOLS`. | — | Reuse telemetry is recorded by the agent through `record-reuse`; a reuse observation as learning is a `dependency_finding` candidate, not a `record_reuse` call (`M1_LEARNING_LOOP.md` §2.4). |
| R4 | Never grant record class `identity` or `preference`; the hook envelope refuses both at startup regardless. | — | Identity and preference require purpose-bound consent and evidence the hook lane never carries (ADR-108). |
| R5 | Grant `write_namespaces` over the capture namespaces and `read_namespaces` over the search namespaces without widening: no `*`, `main`, `default`, `test`, or empty namespace. | `MemoryService` namespace decision | The envelope is a bound, never a grant; `MemoryService` remains the namespace decision (ADR-108). |

## 4. Envelope class-vocabulary note

Cursor-Governance envelope class names `session_continuation` and
`session_summary` are not service classes. For the M1 loop: the handoff
discovery is a `session_continuation` candidate (`primary_class`) stored as
`semantic`, not an envelope class; a `session_summary` envelope spelling
resolves to `episodic` through the one class vocabulary (ADR-108). A hook
envelope that lists these names as `record_classes` is refused at startup, so
the Cursor-Governance side must express classes in the service vocabulary.

## 5. Not changed here

- No new candidate type or `MemoryClass`; `CANDIDATE_CLASS_MAP` is untouched.
- No transcript capture; raw subagent packets stay Cursor-Governance-owned.
- No hook-principal privilege change; `record_reuse` remains forbidden for hooks.
- No direct store or provider write; every durable write stays on the
  `MemoryService.write` path.

## 6. Validation

`tests/unit/test_learning_loop_capture.py` proves each boundary candidate is
admitted by the generated-data contract and that `record_reuse` stays refused
for a hook principal. The refusal-test binding there uses `operations: ["write",
"ingest_candidate", "close", "search"]` and record classes
`["observation", "decision", "meta", "semantic"]` — an example consistent with
R1, R3 and R4; the full loop class set in R2 additionally includes `constraint`
for the `context_requirement` boundary.
