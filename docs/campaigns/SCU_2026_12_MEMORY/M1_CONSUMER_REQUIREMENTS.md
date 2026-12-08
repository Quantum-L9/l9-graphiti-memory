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

### R1 status 2026-12-08 (lane MEM-C1): CONFLICTS WITH CG §8.9 AND OPERATOR DECISION MEM3

R1 is kept above as written. It is not to be implemented in that form.

- **Conflict 1: Cursor-Governance CANONICAL_LAW §8.9** ("SessionStart is memory
  health-only (2026-10-13)", `CANONICAL_LAW.md` line 1396 at Quantum-L9/Cursor-Governance
  `main` `ea11dc917e8a1e8579760b6d77c078310efdd067`). SessionStart makes one bounded
  `health` call. It does not hydrate or search, and the `claude-session-start`
  hook envelope admits only `resolve`, `health` and `capabilities` (§8.9 item 1).
  Retrieval is on demand (§8.9 item 2). R1's rationale, "the SessionStart read
  must reach the same eligible namespaces", asks for a read that §8.9 removed.
- **Conflict 2: operator decision MEM3 (2026-12-08, CG#1541).** Automatic
  retrieve-before-work hooks stay a dormant candidate only. All automatic Memory
  I/O stays disabled until separately qualified and authorized. An explicit,
  authorized agent Memory search through the existing hosted service is
  distinct from automatic hook retrieval.
- **Permitted form.** The "Before work" step in section 2 runs only as an
  explicit, authorized agent-lane call to `memory.search` / `memory.hydrate`
  (or `l9-memory search` / `l9-memory hydrate`) through the existing hosted
  service, under the agent's own grants. It is not a hook binding and it is not
  automatic.
- **Not granted.** No hook principal gains `search` or `hydrate`, and no hook
  `read_namespaces` grant is added or widened. `search` and `hydrate` remain
  defined hook operations in `src/l9_graphite_memory/authz/hook_principal.py`
  lines 66–67 (`HOOK_OPERATION_TOOLS`). Binding them to a hook principal is
  the widening this status refuses; the code is unchanged.
- R5's `read_namespaces` clause depends on R1 and falls with it. R5's write
  bound stands.

### R2 note 2026-12-08 (lane MEM-C1): hook bindings use stored MemoryClass names

A hook binding's `record_classes` are resolved and stored as `MemoryClass`
values when the server starts:

- `src/l9_graphite_memory/authz/hook_principal.py` lines 173–182: each spelling
  goes through `resolve_memory_class`. An unknown spelling refuses the binding
  (lines 177–178). The envelope keeps only the resolved value (lines 181–182, 193).
- `src/l9_graphite_memory/authz/hook_principal.py` lines 363–376: a call is
  checked against the stored class. For `ingest_candidate`, that is the class
  the candidate type maps to (`_candidate_class`, lines 322–334).

R2's list (`semantic`, `decision`, `observation`, `constraint`, `meta`) already
uses stored names. Section 4 is narrower than written. Checked with
`resolve_memory_class` at `655e54c` on 2026-12-08:

| Spelling in a hook binding | Result |
| --- | --- |
| `session_continuation` | **refused**: not a `MemoryClass` and not an alias (`ValueError: unknown memory class`), so the binding fails at startup (hook_principal.py lines 177–178) |
| `session_summary` | **accepted, stored as `episodic`**: alias in `src/l9_graphite_memory/contracts/class_vocabulary.py` line 54; the envelope holds `episodic`, not `session_summary` |

Write stored names (`episodic`, `semantic`, …) in hook bindings, not envelope
spellings.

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
