# MEM-TOPO-QUAL evidence: Memory topology-plan ingestion vs Topology v4.1.0 / Meta v4.6.0

Campaign mem-conv-12-10, lane MEM-TOPO-QUAL. Spec: [`../lanes/MEM-TOPO-QUAL.md`](../lanes/MEM-TOPO-QUAL.md)
(Brief-SHA256 is over the brief body, without the trailing `Brief-SHA256` line).

**Verdict: REJECTED.** Memory at `origin/main` `383efa4b` refuses a real Topology v4.1.0
publication plan at the plan-envelope gate. The cause is a producer contract change,
`l9.topology-publication-plan` 1.0.0 → 1.1.0, which adds `scope_observations`. It is not a
consumer defect. Memory fails closed, and the producer documents that this is what a strict
1.0.0 validator does. In a diagnostic run past that gate, every downstream check passes
(integrity, binding, identity v3, lowering/v2, Gate conformance, apply, replay, readback).
The one missing seam is declared consumer support for plan 1.1.0. Changing ingestion code is
outside this lane, so it goes to the CTO as a CTO-QUESTION.

During qualification no ingestion code was changed, and nothing was written to the hosted
store: every apply went to a temporary local SQLite store behind `NullProjection`. Step 5 (new
fixture set and test) was not done at that stage, because its precondition "all checks pass" did
not hold.

**Superseded by §7 (CTO ASSIGN MEM-TOPO-QUAL-FIX, MCV-A5).** The fix is in this same PR. With it,
the sanctioned CLI admits the real v4.1.0 plan: preflight, apply, replay and readback all pass.
§1-§6 record the pre-fix qualification as it stood.

## Row 0: fresh-session CNV-6 probe

Session `session_01X2K62LAAWGNagEgEGwN9Ja` (Claude Code web), 2026-12-11.

(a) `mcp__*` tool-name prefixes available to this session (names only):

- `mcp__1a59c906-04da-521d-bda7-7f71b9f9e01c__*`: Claude Docs (`batch`, `guide`, `update`, `create`, `delete`, `export`, `query`, `read`)
- `mcp__69aa048e-0094-4183-94e1-110fbcfe1f9a__*`: Supabase
- `mcp__claude-code-remote__*`
- `mcp__context7__*` (`resolve-library-id`, `query-docs`); the session notice also listed `plugin:context7:context7` as requiring authentication
- `plugin:desktop-commander:desktop-commander`: configured, failed to connect (CONNECT_TIMEOUT)

Memory tools present: **none**. No `memory_hydrate`, `memory_search`, `memory_write_agent` or
`memory_health` tool exists under any prefix, so no `memory_health` call was possible and the
effective readable/writable namespace counts versus the configured 62/60 (#269) are **UNKNOWN**.

(b) SessionStart `health=` line, verbatim:

```text
health=UNBOUND (package version 3.4.5 does not match expected 3.4.7 in /root/.cursor-governance/.venv/bin/python)
```

**Row 0: FAIL.** The L9-Memory connector tools are absent from this fresh session.

## 1. Release coordinates (tag → commit)

| Producer | Tag | Commit | How resolved |
|---|---|---|---|
| Quantum-L9/l9-constellation-topology | `v4.1.0` | `ec92dc81cbbf38dfebbbb06b71940b080126d35c` | `git rev-parse v4.1.0^{commit}` in a full clone; release `475894152` published 2026-12-09T22:14:18Z |
| Quantum-L9/l9-meta-injector | `v4.6.0` | `d2aa9e6db97c27a63b0884ebb3a9633c803e3dbf` | `git rev-parse v4.6.0^{commit}` |

Topology v4.1.0 pins Meta `d2aa9e6db97c27a63b0884ebb3a9633c803e3dbf` as "the released Meta
v4.6.0 tag commit" (`.github/workflows/compile.yml:29-32`, `.github/workflows/l9-pr-validate.yml:159`
at `v4.1.0`). This matches the CG report.

Release wheel `l9_constellation_topology-4.1.0-py3-none-any.whl` (asset `857498029`) has
sha256 `ef51fb5441fabc629d63bebb90cd31c57b7886ee2846f4691d8266a0c70586db`. `sha256sum -c`
against the release `SHA256SUMS` asset prints `OK`.

## 2. How the bundles were produced

No committed sample plan exists, and the release path's compile workflow (`compile.yml`) has
no runs (`GET actions/workflows/compile.yml/runs` returned none), so no CI artifact exists. The
bundles were instead generated in a scratch directory by running the producer commands that
`compile.yml` documents (lines 135-185), with two differences:

- the Topology steps ran the **v4.1.0 release wheel** in a fresh venv, not `uv run` on a source checkout;
- `--repo-root` was a clone checked out at the tag `ec92dc81`.

**Bundle R (release path: Meta v4.6.0 → Topology v4.1.0).**

```bash
# Meta producer, exact tag commit (compile.yml:135-153)
git -C meta checkout d2aa9e6db97c27a63b0884ebb3a9633c803e3dbf
(cd meta && npm ci --ignore-scripts && npm run build)            # exit 0, l9-meta-injector@4.6.0
node meta/scripts/repository-model-cli.js "$PWD/source" \
  --name Quantum-L9/l9-constellation-topology \
  --revision git:ec92dc81cbbf38dfebbbb06b71940b080126d35c \
  --out rel/repository-model                                    # exit 0
# -> l9.repository-model 1.2.0, producer l9-meta-injector.repository-model 4.6.0,
#    packet:6cd2473af1e6ac35a694804d554239fe01a31c42856868b102eb04f9028ac15a (708 artifacts, 779 evidence)

# Topology v4.1.0 wheel (compile.yml:168-185, then plan-publication)
l9-topology compile-packet --repo-root <topology@v4.1.0> --input-bundle rel/repository-model --out rel/topology-bundle  # exit 0
l9-topology validate-packet --repo-root <topology@v4.1.0> --input-bundle rel/topology-bundle                          # exit 0, status passed
l9-topology verify-determinism --repo-root <topology@v4.1.0> --input-bundle rel/repository-model                      # exit 0, semantic_hash_equal true
l9-topology plan-publication --repo-root <topology@v4.1.0> --input-bundle rel/topology-bundle --out rel/plan-bundle   # exit 0
```

The observed source was Topology's own repository at `v4.1.0`. Outputs:

- topology packet `packet:8ea507900de4229ece54fa547aa462ed56c00e173a9c03f1a0fbbf316e4023d4`;
- plan `publication-plan:c6cad9f3931b330d7d517b1efe9c46a26be46bafaa66282317ed6a0d855fe430`, policy hash `sha256:1d8dbe879bced9958081cd175ec9d58927e1d80f44ba90ef3801a8eb1b164062`;
- counts: eligible 1524, held 228, rejected 0, skipped 4576.

**Bundle F (Topology v4.1.0 wheel on the producer's checked-in fixtures).** This used the same
three repository-model packets as Memory's v2 fixture
(`tests/fixtures/repository_model_packets/{l9-gate-sdk,l9-mcp-server,l9-assertion-sample}` at
`v4.1.0`), so the comparison with the existing fixture is like for like. It also carries a
cross-repository edge. Two of those inputs are legacy-scanner packets, not Meta output (their
own PROVENANCE.md says so), so bundle F is **not** release-path qualification. Outputs: topology
packet `packet:e7d547e4…2d12`, plan
`publication-plan:055682d3205288a4a4346d366a4270cfb043a96982a80038b65177ec7cbfba2f`, eligible 58,
held 3, skipped 42.

Both plans state `plan_version: "1.1.0"`, producer `l9-constellation-topology/publication`
`4.1.0`, lowering `lowering/v2`, idempotency `l9-topology-publication/v3`, and an **empty**
`scope_observations`.

## 3. Sanctioned path: `l9-memory ingest-topology-plan` preflight

Consumer: l9-graphiti-memory `origin/main` `383efa4b1b60c08f5349e18ad81eba78a7e5c01c`,
`uv sync` venv.

```bash
l9-memory ingest-topology-plan --plan rel/plan-bundle --topology-bundle rel/topology-bundle
```

Exit **1**, stdout empty, stderr verbatim:

```json
{
  "error": "TopologyPlanError",
  "message": "publication plan is invalid: 1 validation error for TopologyPublicationPlanModel\nscope_observations\n  Extra inputs are not permitted [type=extra_forbidden, input_value=[], input_type=list]\n    For further information visit https://errors.pydantic.dev/2.13/v/extra_forbidden"
}
```

Bundle F gives the identical exit code and stderr. `--apply` was **not run** on the sanctioned
path, because the CLI refuses the plan in `load_publication_plan` (`cli.py:1238-1239`) before
any runtime exists.

Two gates stand in sequence:

1. `TopologyPublicationPlanModel` is `extra="forbid"` (`topology_publication.py:115`), so `scope_observations` fails validation (`topology_publication.py:333-336`). This is the observed rejection.
2. Behind it, `SUPPORTED_PLAN_VERSIONS = ("1.0.0",)` (`topology_publication.py:77`) would reject `"1.1.0"` at `topology_publication.py:339-343`. The CTO's MCV-D11 hypothesis predicted this gate; in fact the first gate fires before it.

## 4. Verdict per check

The checks beyond the gate were observed with
`.venv/bin/python -I diagnose.py <bundle dir>`, a scratch script outside the repository. It
calls Memory's own functions, never writes either bundle, and is labelled DIAGNOSTIC where it
goes past the sanctioned gate. For the diagnostic, the real plan is held **in memory only**
without `scope_observations`. That field is empty in both plans, so no content is lost, and
nothing the plan states is reinterpreted. The diagnostic rows are evidence about the remaining
seam. **They are not a qualification pass**: the sanctioned path rejects.

| Check | Bundle R (release path) | Bundle F (fixtures) |
|---|---|---|
| Plan type `l9.topology-publication-plan` accepted | PASS | PASS |
| Plan version accepted | **FAIL**: `1.1.0` not in `("1.0.0",)`; envelope refused at `scope_observations` (extra_forbidden) | **FAIL**: same |
| Integrity: plan bundle (sha256 re-verified, `load_verified_bundle`) | PASS, 2 files | PASS, 2 files |
| Integrity: topology bundle | PASS, 22 files | PASS, 22 files |
| Every candidate validates against Memory's `TopologyCandidateModel`, unmodified | PASS, 1752/1752 | PASS, 61/61 |
| Lowering contract | `lowering/v2` only, which is in `SUPPORTED_LOWERING_CONTRACTS` (`publication_identity.py:81`): PASS | PASS |
| Idempotency algorithm | `l9-topology-publication/v3` only, which is in `SUPPORTED_IDEMPOTENCY_ALGORITHMS` (`publication_identity.py:70`): PASS | PASS |
| DIAGNOSTIC: binding + identity v3 recompute + Gate conformance (`validate_publication_inputs`) | PASS | PASS |
| DIAGNOSTIC: preflight | PASS: attempted 1524, admitted 1524, failed 0, store records 0 | PASS: 58 / 58 / 0 / 0 |
| DIAGNOSTIC: apply (local SQLite) | PASS: admitted 1524, failed 0, store records 1524 | PASS: 58 admitted, 58 records |
| DIAGNOSTIC: replay | PASS: admitted 0, duplicate 1524, records 1524 | PASS: duplicate 58 |
| DIAGNOSTIC: readback (idempotency key, packet id, semantic hash, candidate id per record) | PASS: 1524 read back, 0 mismatches | PASS: 58, 0 mismatches |
| DIAGNOSTIC: cross-repository relation read back (`repository-reference:` endpoint) | none in plan (one repository observed) | PASS: 1 read back |

Receipts from the diagnostic (bundle R, `candidate_results` omitted):

- preflight: `{"mode":"preflight","eligible_count":1524,"held_count":228,"skipped_count":4576,"attempted_count":1524,"admitted_count":1524,"failed_count":0,"quarantined_count":0,"memory_rejected_count":0,"duplicate_count":0,"schema_id":"l9.topology-publication-batch-receipt/v1"}`
- apply: the same counts with `"mode":"apply"`, store records 1524.
- replay: `"admitted_count":0,"duplicate_count":1524`.

**Cross-repository edges** (338a5d2b, 308c514e): bundle F carries a `SUPERSEDES` edge whose
source is `repository-reference:Quantum-L9/l9-assertion-successor`
(`endpoint_kind: declared-repository-reference`). It is lowered, admitted and read back intact.
This happened in the diagnostic only.

## 5. Classification and producer contract at the tag

**Producer contract change, not a consumer defect.**
`src/l9_constellation_topology/publication/contracts.py` at `v4.1.0`:

- `:24-28`: "1.1.0 adds `scope_observations` (ADR-0041). `EligibilityStatus` is unchanged and `memory_intent` stays `MemoryIngestIntent` for candidates, so an ingest-only consumer keeps working; a strict 1.0.0 validator rejects a 1.1.0 plan and fails closed." `PUBLICATION_PLAN_VERSION = "1.1.0"`.
- `:45`: `LOWERING_CONTRACT_VERSION = "lowering/v2"` (unchanged from Memory's v2 fixture).
- `:288-306`: new `ScopeObservedFact` (`candidate_id`, `idempotency_key`, `disposition: ScopeDisposition`) and `ScopeObservation` (`operation: "l9.scope-observation"`, `scope_id`, `coverage: ScopeCoverage`, `coverage_policy`, `tree_hash`, `exclusions`, `truncations`, `observed`, `operation_key`).
- `:375`: `plan_version: str = PUBLICATION_PLAN_VERSION`.
- `:407`: `scope_observations: tuple[ScopeObservation, ...] = ()`.

Diff of the plan contract between Memory's v2 fixture revision `2db4ce6b` and `v4.1.0`, covering
`publication/contracts.py` and `schemas/topology-publication-plan.schema.json`:

| Change | Detail |
|---|---|
| Added | the version bump `1.0.0` → `1.1.0` (schema default, `schema.json:1483`) and `scope_observations` (`schema.json:1505`) with the `ScopeObservation` / `ScopeObservedFact` definitions |
| Removed | nothing |
| Changed | nothing else (candidate, lowering, eligibility and memory-intent models are byte-unchanged) |

`2db4ce6b` is not an ancestor of `v4.1.0` (`git merge-base --is-ancestor` is false); the diff is
tree to tree. ADR-0041 at `v4.1.0` reads "Status: Accepted on merge by the repository owner"
(`docs/adr/0041-scope-aware-currentness-and-retirement.md:3`).

Memory's parser handles every 1.1.0 field except `scope_observations`. It has no model for that
field, and the extra-forbid envelope refuses it.

Whether any current release path emits a **non-empty** `scope_observations` is **UNKNOWN**: both
plans generated here carry an empty one. A non-empty observation carries scope
currentness/retirement statements (ADR-0041). A consumer that merely tolerated the field would
silently drop them, which L9-UNKNOWN-001 / L9-DEGRADE-001 forbid.

## 6. MCV-D12 classification: (a), (b), (c)

**(a) Plan-envelope rejection: confirmed, and it is the only blocker.** The exact message is in
§3. The sanctioned gate refuses the plan on `scope_observations` (extra_forbidden,
`topology_publication.py:115`, `:333-336`). Behind that, the version gate
(`topology_publication.py:77`, `:339-343`) would refuse `"1.1.0"` with
`unsupported plan version: 1.1.0; supported: 1.0.0`. That second message is read from the
source; this run never reached it.

**(b) Evidence-locator shape: changed by the producer; Memory does not read it, so it does not
break the parser.**

- Producer, `src/l9_constellation_topology/publication/lowering.py` at `v4.1.0`:
  - `:352-385` (`_source_locators`) builds one bounded list of `{source_revision, source_path}` pairs in evidence-id order, plus a dropped count;
  - `:419` and `:424` emit these into intent metadata as `source_locators` and `truncated_source_locator_count`.
- The intent metadata keys differ between the two plans:

  | Plan | Locator-related metadata keys |
  |---|---|
  | Memory v2 fixture (`2db4ce6b`), first candidate | `source_paths`, `source_revisions` |
  | Bundle R (v4.1.0), first candidate | `source_locators`, `truncated_source_locator_count` |

- Consumer: no `.py` under `src/` names `source_paths`, `source_revisions`, `source_locators` or `truncated_source_locator*`.
  - The only intent-metadata key the ingestion path reads is `lowering_contract_version` (`publication_identity.py:302`).
  - The candidate identity view (`publication_identity.py:393-405`) uses no metadata at all.
  - The local-evidence identity reads the topology packet's evidence `source_ref.source_path` or `uri` (`publication_identity.py:385-388`). That is the same field the producer keys on (`lowering.py:308`, `stable_source_locator=record.source_ref.source_path or record.source_ref.uri`), and it is unchanged.
  - The locator metadata reaches the stored record as opaque metadata.
- Empirically, identity recompute passed for 1752/1752 (bundle R) and 61/61 (bundle F) candidates, in the §4 diagnostic.

**(c) Unknown `scope_observations` and the new skip reasons.**

- `scope_observations` is refused, not ignored: the plan model is `extra="forbid"` (§3). This is the observed blocker.
- Skip reasons are free strings in Memory: `TopologySkippedCandidateModel.reason: str` (`topology_publication.py:170-173`).
  - Skipped candidates never reach `MemoryService` (`topology_publication.py:18`); they are only counted (`:615`).
  - Every skip in all three plans validated in the diagnostic model (§4, B1).
- Skip reasons observed:

  | Plan | `policy.entity_kind_not_selected` | `policy.edge_type_not_selected` | `policy.claim_predicate_not_selected` | `relation.work_target_not_exactly_resolved` |
  |---|---|---|---|---|
  | v2 fixture | 16 | 24 | – | – |
  | Bundle F | 16 | 24 | 2 | – |
  | Bundle R | 708 | 1416 | 2209 | 243 |

- `policy.declaration_only_claim_not_opted_in` (`eligibility.py:60`, `SKIP_DECLARATION_ONLY_CLAIM`) did not occur in either generated plan, so it is not empirically exercised. The model accepts any non-empty string, so it would validate and be counted like the others.
- Cross-repository edges arrive as ordinary relationship candidates: one was admitted and read back (§4, bundle F).

**Classification: (a) only.** The single consumer seam is the plan-envelope gate (version list
plus the forbid-extra `scope_observations`). Neither (b) nor (c) needs a consumer change.

## 7. Fix (CTO ASSIGN MEM-TOPO-QUAL-FIX, MCV-A5)

The change touches only `src/l9_graphite_memory/ingestion/topology_publication.py` and adds
tests. Integrity (`load_verified_bundle`), identity v3 (`publication_identity.py`) and the
execution path are byte-unchanged.

1. `SUPPORTED_PLAN_VERSIONS = ("1.0.0", "1.1.0")`. Any other version is refused, as before, with `unsupported plan version: <v>; supported: 1.0.0, 1.1.0`.
2. `scope_observations: tuple[TopologyScopeObservationModel, ...] | None = None` on `TopologyPublicationPlanModel`.
   - `TopologyScopeObservationModel` and `TopologyScopeObservedFactModel` mirror the producer's `ScopeObservation` / `ScopeObservedFact` at `v4.1.0` (`contracts.py:288-306`). They type the `coverage` (`reconciliation/scope.py:45`) and `disposition` (`scope.py:48`) literals and keep `extra="forbid"`.
   - `None` means the plan omits the field. That is how a 1.0.0 plan stays distinguishable from one carrying a field 1.0.0 does not define.
3. `_validate_scope_observations`, called first in `_validate_plan_structure`. It therefore runs in `load_publication_plan` and again in `validate_publication_inputs`, the first step of both execution modes.
   - Field present under a version that does not define it: refused with `plan version 1.0.0 does not define scope_observations; …`.
   - Non-empty: refused with `scope_observations_unconsumed: Memory does not consume scope observations (plan carries N)`, raised through the module's existing `TopologyPlanError`. No receipt field was added.
   - Empty or absent under 1.1.0: the plan ingests exactly as a 1.0.0 plan does.

Nothing consumes scope observations; nothing silently discards them.

### Regression witnesses

| Witness | Test | Result |
|---|---|---|
| (a) existing 1.0.0 fixtures unchanged | `tests/integration/test_topology_publication_e2e.py`, `…_e2e_v2.py`, `tests/unit/topology_publication/*` (pre-existing) | pass |
| (b) real v4.1.0 plans: preflight, SQLite apply, readback, idempotent second apply, paired locators stored | `tests/integration/test_topology_publication_e2e_v41.py` on `tests/fixtures/topology_publication_v41/{release-path,producer-fixtures}` | 7 pass |
| (c) 1.1.0 plan with one synthetic non-empty observation refused with the typed reason, at parse and in both execution modes, zero records written | `tests/unit/topology_publication/test_scope_observations.py` | pass |
| (d) 1.0.0 plan carrying `scope_observations` (empty and non-empty) refused | same | pass |
| (e) unknown versions `1.2.0`, `2.0.0`, `0.9.0` refused | same | pass |
| malformed observation (extra field, unknown coverage, unknown disposition, wrong operation) fails parsing | same | pass |

Fixture provenance: `tests/fixtures/topology_publication_v41/PROVENANCE.md`.
- `release-path/` is Meta v4.6.0 (`d2aa9e6`) observing its own sample repository, then the Topology v4.1.0 (`ec92dc81`) release wheel. It is the small counterpart of bundle R, which at 27 MB is too large to commit.
- `producer-fixtures/` is bundle F, which carries relationships and the cross-repository edge.

**Local runs.**

- `.venv/bin/pytest -q tests/unit/topology_publication tests/integration/test_topology_publication_e2e.py tests/integration/test_topology_publication_e2e_v2.py tests/integration/test_topology_publication_e2e_v41.py tests/unit/test_cli_parser.py`: `124 passed`.
- `ruff format --check`, `ruff check` and `mypy` on the changed module: clean.
- Full suite: NOT RUN locally (gate); CI covers it.

**Independent witness.** The base commit `383efa4b` was checked out in a separate clone with its
own venv, and the new tests were copied in unchanged. `test_topology_publication_e2e_v41.py`
gives `7 failed`, every one with
`scope_observations Extra inputs are not permitted [type=extra_forbidden, input_value=[], input_type=list]`.
`test_scope_observations.py` fails to collect (`ImportError: cannot import name
'SCOPE_OBSERVATIONS_UNCONSUMED'`). The witnesses therefore fail without the fix and pass with it.

**Sanctioned CLI on the real 1752-candidate plan (bundle R), after the fix.** The config binds a
scratch-only local SQLite store (`data_dir` in scratch, `projection_backend: none`), and
`l9-memory stats` shows the store empty beforehand.

```bash
l9-memory --config memory.yaml ingest-topology-plan --plan rel/plan-bundle --topology-bundle rel/topology-bundle --group-id l9.constellation/unscoped            # exit 0
l9-memory --config memory.yaml ingest-topology-plan --plan rel/plan-bundle --topology-bundle rel/topology-bundle --group-id l9.constellation/unscoped --apply    # exit 0
l9-memory --config memory.yaml ingest-topology-plan … --apply   # replay, exit 0
```

| Run | Exit | eligible | attempted | admitted | duplicate | failed | held | skipped |
|---|---|---|---|---|---|---|---|---|
| preflight | 0 | 1524 | 1524 | 1524 | 0 | 0 | 228 | 4576 |
| apply | 0 | 1524 | 1524 | 1524 | 0 | 0 | 228 | 4576 |
| replay | 0 | 1524 | 1524 | 0 | 1524 | 0 | 228 | 4576 |

- `l9-memory stats` after the runs: `records 1524`, `receipts 3048`, `by_state {active: 1524}`.
- `l9-memory get 487df43c-c915-4778-94a6-a70b24c4946a` read back:
  - idempotency key `l9-topology-publication/v3:e77eba970fd71d2885ff4fb697ecd19673205d504170244c7c28f7d1ec17d56a`;
  - `topology_packet_id packet:8ea50790…23d4`;
  - `source_locators [{"source_path":"DEVELOPMENT.md","source_revision":"git:ec92dc81…"}]`;
  - `truncated_source_locator_count 0`.

**Not changed, flagged:** `docs/TOPOLOGY_PUBLICATION_ADMISSION.md:25` still names the flow's
input as plan `1.0.0`. That file is outside this lane's write paths and is raised to the CTO.

## Limitations

- Bundle R observes one repository. The release path was exercised end to end through Meta v4.6.0, but only for that repository.
- The Topology steps ran the release wheel, not `uv run --frozen` on a source checkout as `compile.yml` does. The wheel is the released artifact of the same tag.
- Full test suite: NOT RUN locally. The targeted topology suites above ran; CI runs the full catalog.
