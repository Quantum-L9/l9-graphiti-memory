# l9-graphite-memory 3.4.6 — release notes (candidate)

Campaign memory-12-07-26: prepared in lane MEM-REL-PREP (`../lanes/MEM-REL-PREP.md`,
operator decision MEM17) and refreshed at the cut in lane MEM-REL-CUT
(`../lanes/MEM-REL-CUT.md`, operator decisions MEM18/MEM22). This is not
admission: the admission receipt follows the cut in lane MEM-REL-RECEIPT, and
nothing is tagged, published or deployed here.

**Range.** `v3.4.5` (`e2784039bdd65c998af249dea46c3f91cd7ee08f`) to `origin/main`
`6e84ea26` as of the cut on 2026-12-08, from `git log v3.4.5..origin/main`
fetched fresh: 25 commits. Anything merged after `6e84ea26` must be added here
before the receipt is filled.

## Corrections (change package behavior)

| PR | Commit | Effect for users |
|---|---|---|
| #282 | `9c9635eb` | **Event time reaches the graph.** The Graphiti projection forwards a record's `temporal.valid_from` to `add_memory` as `reference_time`, ISO-8601 with an offset (`src/l9_graphite_memory/transport.py`, `adapters/graphiti_projection.py`). Graph episodes are dated by when the fact happened, not when it was projected. A record with no event time still sends exactly the five required arguments, with no synthesized default. A timezone-naive `reference_time` is refused (`ProjectionError`), never sent as ambiguous UTC. Three tests that encoded the old "no `reference_time`" contract were replaced; the removals are declared in `tools/assurance/suite_declared_removals.json`. |
| #274 | `01489045` | **record_reuse stops reporting a quarantined write as recorded.** `MemoryReuseStatus` gains `quarantined` (`contracts/generated_data.py`). A reuse event that admission held for review now returns `status: "quarantined"` with reason `"reuse event quarantined by admission policy"`, not `recorded`. Also adds advisory graph-discovery recipes (docs, `docs/graph-intelligence/USAGE.md`). |
| #286 | `c4ea7ac7` | **record_reuse outcomes are mapped by allowlist, and a non-recorded outcome is an error result.** `services/generated_data.py`: `admitted` and `superseded` map to `recorded`; `duplicate`, `quarantined` and `rejected` map to themselves; any other write status maps to `rejected`, with a reason naming the status (before, it fell through to `recorded`). `server.py`: the `tools/call` result for `memory.record_reuse` carries **`isError: true`** when the receipt's status is `quarantined` or `rejected`. The full receipt stays in `content`, and no other tool's result changes. |

### Interface change for `memory.record_reuse` callers

From 3.4.6, a `memory.record_reuse` call whose reuse was quarantined or rejected
returns an MCP tool result with `isError: true`, not a success-shaped result.
The receipt JSON in `content[0].text` is unchanged in shape; `status` is
`quarantined` or `rejected`. A caller that treated every non-JSON-RPC-error
result as success must now read `isError` (or `status`). `duplicate` is not an
error: that event is already recorded. A caller that compared `status` to
`recorded` also sees `quarantined` as a new value (#274). Write and read results
of every other tool are unchanged. `MEMORY_SCHEMA_VERSION` stays `2.2.0`:
`MemoryReuseStatus` gains an enum value, but no response model gains a field.
**UNKNOWN:** whether the schema-version policy counts a new enum value. The
release cut must confirm it against `tests/regression/test_l1_sto_f03_schema_version.py`.

## Feature (additive)

| PR | Commit | Effect for users |
|---|---|---|
| #290 | `f16fbbed` | **Reuse attribution dimensions (ADR-110, Proposed).** `MemoryReuseEvent`, the `memory.record_reuse` input, gains five optional evidence-reference fields: `retrieval_ref`, `delivery_ref`, `influence_ref`, `action_ref` and `benefit_ref`. An absent field means "not established" and is never defaulted. `record_reuse` stores the fields that are present, verbatim, under one `attribution` metadata key. The outcome, body and `extra="allow"` behaviour are unchanged, so existing callers are unaffected. The service cannot verify that a `benefit_ref` names an actor other than the reusing principal, so a supplied benefit is stored as `benefit_ref_unverified`, never as established. No retrieval or ranking changes. It also registers ADR-110 in the ADR ledger (index row, validator range, V-003 pin 109 → 110). |

## Test witnesses (no package behavior change)

| PR | Commit | Effect |
|---|---|---|
| #288 | `ce23acc6` | MEM-I6 authorization witnesses for issue #269 (`tests/unit/test_authz_witnesses_269.py`) and receipt `docs/receipts/issue-269-authz-witnesses-2026-12-08.md`. No `src/` change: every witness passed on the unmodified source. The live #269 fix is the operator's hosted grant derivation plus a redeploy; it is not in the package (see *Not in this release*). |
| #285 | `a378ffad` | MEM-I3 event-time witnesses for #282 (`tests/unit/test_event_time_witnesses.py`) and receipt `docs/receipts/event-time-witnesses-2026-12-08.md`. |
| #279 | `80cf0327` | Lifecycle-fidelity and native-census tests (`tests/unit/test_projection_lifecycle_fidelity.py`, `test_projection_manifest_default_glob_audit.py`, additions to `test_transport_reference_time.py`), with lane-M docs (M2–M4, `facts-v10.candidate.yaml` candidate only, `NATIVE_FEATURE_CENSUS.md`). |

## Docs (no package behavior change)

| PR | Commit | Effect |
|---|---|---|
| #289 | `6e84ea26` | MEM-REL-PREP: this release's preparation docs (these notes, the carrier list, the receipt draft and the verification plan). |
| #287 | `4013e932` | ADR-109 (Proposed): hook-written continuations append, and supersession stays with MAINTAIN. It registers ADR-109 in the ADR ledger and its validators (`validate_adrs.py` range, V-003 evidence pin). Release tooling only; nothing in the package changes. |
| #283 | `405639f4` | MEM-C1: SCU_2026_12_MEMORY M0/M1 corrections (live 3.4.5 healthz; R1 conflicts with CG §8.9 and MEM3). |
| #284 | `94a7fc01` | MEM-I2 receipt: graph-substrate credential necessity. |
| #278 | `551c88b0` | Lane-M activation docs (M0 baseline, M1 learning loop and consumer requirements), `rules/03-graphiti-memory.mdc`, `skill/SKILL.md`, and `tests/unit/test_learning_loop_capture.py`. The rules and skill files are not in the wheel. |
| #276 | `7d706010` | Records the 3.4.5 production deployment (l9-deploy run 47231333997, CI evidence) in `docs/REMAINING_PRODUCTION_PROOF.md` and the 3.4.5 receipt. |

## Tooling and formatting (no package behavior change)

These two fit none of the brief's five classes, so they are listed separately.

| PR | Commit | Effect |
|---|---|---|
| #281 | `d436d719` | `Repo.mk` `repo-check` adds `ruff format --check .`. |
| #280 | `d1c92c4f` | `ruff format` line joins in `src/l9_graphite_memory/export_bundle.py` and six test files (formatting only; same statements), plus campaign lane briefs. |

## Dependencies (CI workflows only; nothing in the package)

| PR | Commit | Effect |
|---|---|---|
| #270 | `6a611b93` | `actions/download-artifact` 4.3.0 → 8.0.2 (`c1-graph-ops.yml`). |
| #271 | `a1a9a765` | `actions/setup-node` 7.1.0 → 7.2.0 (TypeScript client workflows). |
| #272 | `4803a34f` | `actions/upload-artifact` 4.6.2 → 7.0.2 (`nightly-maintenance.yml`). |
| #273 | `9a05f729` | `astral-sh/setup-uv` 10.4.0 → 10.4.2 (six workflows, including `publish.yml`, `release.yml` and `release-container.yml`). |

These change the release workflows themselves. The candidate's
`.github/workflows` must equal `main`'s (VERIFICATION_PLAN.md step 5).

## Corpus projection

| PR | Commit | Effect |
|---|---|---|
| #277 | `657c16fb` | Re-projects the canonical repository corpus from `Quantum-L9/.github` `aa10386465ed4945be11b1ce4c37678c8219fd39` (was `acbd296b…`). It changes `src/l9_graphite_memory/resources/repository_corpus.yaml`, `repository_corpus.receipt.yaml` and `group_registry.yaml`, which **ship in the wheel**, and `config/group_registry.yaml`. Only the source revision and the digest change. |
| #262, #268, #275 | `0b8d6555`, `1f767ce0`, `655e54cb` | Scheduled corpus-projection runs that changed no file (empty commits). |

## Already in 3.4.5 (no change in 3.4.6)

| Commit | Why it is in the range |
|---|---|
| `12725fe5` | `release(3.4.5): admission receipt`. Its parent is the tag, so it sits after it. |
| `7e6568b2` | Merge of #266, the 3.4.5 release pull request. Against `v3.4.5` it adds only the 3.4.5 receipt (`git diff --stat v3.4.5 7e6568b2`: 1 file). |

## Not in this release

- **GRAPH-ON qualification.** The graph-enabled carrier stays unqualified for
  3.4.6, and operator decision MEM11 is pending. #282 changes what the
  projection sends to Graphiti. Whether a live GRAPH-ON carrier is qualified
  for 3.4.6 is not claimed here.
- **Hosted grant derivation (the live #269 fix).** Deriving the hosted
  service's grants, then redeploying, is an operator action outside this
  package. It is not part of this release. #288 only witnesses that the
  package's authorization already does what #269 needs.
- **Protected version carriers.** The `Dockerfile` and `.l9/deployment.yaml`
  carriers wait on operator decision MEM18 (APPROVED pending). See
  `CARRIER_EDITS.md`.
- **ADR-109's follow-up code.** ADR-109 is Proposed. Its follow-up work (the
  continuation consolidation operation) is not in this release.
