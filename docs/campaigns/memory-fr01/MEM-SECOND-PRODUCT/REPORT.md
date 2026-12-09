# MEM-SECOND-PRODUCT — compiler report

Campaign MEM-FR01, lane MEM-SECOND-PRODUCT (brief: [`../lanes/MEM-SECOND-PRODUCT.md`](../lanes/MEM-SECOND-PRODUCT.md)).
Compiler-local evidence only: a compiler run is not a conformance verdict.

## Compiler

- Semantic Compiler Engine **v0.20.0**, Quantum-L9/l9-semantic-compiler-engine tag `v0.20.0` = commit
  `7d14ca7d76afd772b88158fc40eb993a9feb68c3` (`pip show l9-semantic-compiler`: `Version: 0.20.0`).
- Installed from that checkout into a fresh venv: `python -m pip install -e <checkout>`.
- Authority: Quantum-L9/.github v3.48.0, `575ed15e534530ae9f94af3b50fbdd37a12535dc`, read through a git
  checkout (no REST).

## Before this lane

On `main` (`e86307a`) all three stages refused identically, exit 2:

```yaml
diagnostics:
  inputs:
    repository_spec: /home/user/l9-graphiti-memory/repository-spec.yaml
  missing:
  - /home/user/l9-graphiti-memory/repository-spec.yaml
message: 'required declaration inputs are missing: /home/user/l9-graphiti-memory/repository-spec.yaml'
status: refused
typed_failure: l9.semantic-compiler.error/UNSATISFIED_PRECONDITION
```

## Declarations

| File | Source of its values |
|---|---|
| `repository-spec.yaml` | `product-topology.yaml` (identity, boundary, capability refs, purpose), `Makefile`/`Repo.mk` (`make validate`), `.gitignore` (`build/`, `dist/`), the repository tree (roots) |
| `workflow-spec.yaml` | `src/l9_graphite_memory/services/memory_service.py` (`MemoryService.write` → `_admit` → `_admit_once`), `src/l9_graphite_memory/contracts/enums.py` (`WriteStatus`) |
| `semantics.lock.yaml` | output of `l9-semantic-compiler product-lock` against the .github checkout at `575ed15e` |
| `contracts/compiler-core.yaml` | byte copy of SCE v0.20.0 `contracts/compiler-core.yaml` (the same copy the SCE content-to-record specimen carries) |
| `authority/*.yaml` (8 files) | the catalogs `product-lock` materializes beside the lock, byte-exact from Quantum-L9/.github `575ed15e` `semantics/` (git blob shas match) |

`tools/assurance/check_recursive_alignment.py` admits the five new root entries in `ALLOWED_TOP_LEVEL`
(`repository-spec.yaml`, `workflow-spec.yaml`, `semantics.lock.yaml`, `contracts`, `authority`); nothing else in it
changed. No test pins `ALLOWED_TOP_LEVEL`; `tests/regression/test_recursive_alignment.py` and
`tests/regression/test_manifest_retirement.py` pass unchanged (28 passed).

The lock was generated with:

```bash
l9-semantic-compiler product-lock --topology product-topology.yaml --repository-spec repository-spec.yaml \
  --workflow-spec workflow-spec.yaml --authority-root <.github checkout> \
  --authority-revision 575ed15e534530ae9f94af3b50fbdd37a12535dc --output semantics.lock.yaml
```

`product-lock` also materializes the 8 pinned catalogs under `authority/` beside the lock; they are committed
unedited (scope amendment, CTO answer 2026-12-09T21:28Z).

## Runs against this branch

Each command was run from the branch head `45babf6`, with `--source-root` the repository root:

### `product-build` — exit 2

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler product-build --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out2/product-build
```

```yaml
files:
- /tmp/claude-0/s/809858404659/scratchpad/branch-out2/product-build/product-topology.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out2/product-build/repository-spec.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out2/product-build/workflow-spec.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out2/product-build/product-manifest.yaml
resolved: false
unresolved:
- 'repository-spec: {''id'': ''MSP-REPO-001'', ''subject'': ''product_binding.topology.revision_ref'',
  ''status'': ''product-topology.yaml declares provenance.source_revision but no provenance.current_revision,
  so the exact topology binding has no revision to name. Settling it changes product-topology.yaml,
  which this lane may not edit.''}'
- resolved_manifest_gate:admission_authority_resolved
- resolved_manifest_gate:capability_closure_resolved
- resolved_manifest_gate:conformance_profile_artifact_current
- resolved_manifest_gate:conformance_profile_coordinate_bound
- resolved_manifest_gate:dependency_identity_dimensions_resolved
- resolved_manifest_gate:product_topology_exact_binding_current
- resolved_manifest_gate:repository_structure_realized
- resolved_manifest_gate:required_adapters_resolved
- resolved_manifest_gate:required_ports_resolved
- resolved_manifest_gate:self_host_current_root_revisions_resolved
- resolved_manifest_gate:source_product_topology_valid
- resolved_manifest_gate:unresolved_hard_semantic_gaps_empty
- product_kind_exception:effective_obligation:dependency_identity_dimensions_resolved
unresolved_detail:
  repository_structure_realized:
  - unprovenanced_root:contracts/
  - unprovenanced_root:docs/adr/
  - unprovenanced_root:src/
  - unprovenanced_root:tests/
```

### `repo-contracts` — exit 0

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler repo-contracts --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out2/repo-contracts
```

```yaml
files:
- .l9/architecture.yaml
- .l9/ownership.yaml
- .l9/repo-contracts.json
- AGENTS.md
- ARCHITECTURE.md
- CLAUDE.md
- README.md
- llm.txt
product_resolved: false
projection:
  authority_status: not_admitted
  calculus_ref: l9.repository-projection/v1
  outputs: []
  schema: l9.semantic-compiler.repository-projection-plan/v1
  target_bindings: []
rewritten:
- .l9/architecture.yaml
- .l9/ownership.yaml
- .l9/repo-contracts.json
- AGENTS.md
- ARCHITECTURE.md
- CLAUDE.md
- README.md
- llm.txt
status: emitted
unknowns:
- blocks: .l9/repo-contracts.json tooling_profile
  field: distribution.artifact_forms
- blocks: .l9/architecture.yaml metadata.role, identity.role
  field: repository.role
```

### `implementation-build` — exit 2

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler implementation-build --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out2/implementation-build
```

```yaml
diagnostics:
  catalog_revision: 575ed15e534530ae9f94af3b50fbdd37a12535dc
  field: --target-binding
  pending_admission: Quantum-L9/.github#305
  product_kind: dependency
  revision: 575ed15e534530ae9f94af3b50fbdd37a12535dc
message: the pinned binding catalog at revision 575ed15e534530ae9f94af3b50fbdd37a12535dc
  declares no target binding for product kind 'dependency'; its binding is pending
  admission at Quantum-L9/.github#305
status: refused
typed_failure: l9.semantic-compiler.error/UNRESOLVED_REFERENCE
```

## Outcome against the brief

- `product-build`: exit 2 with a typed `resolved: false` / `unresolved` result. It no longer exits with
  UNSATISFIED_PRECONDITION.
- `repo-contracts`: exit 0, `status: emitted`; every projection is `not_admitted`. Its outputs go only to
  `--output-dir`; no repository file was rewritten.
- `implementation-build`: exit 2, the expected refusal: the pinned binding catalog declares no target binding
  for product kind `dependency`, pending admission at Quantum-L9/.github#305. Not fixed here, by design.

## Findings

1. **`authority/` catalogs are required.** The derived lock names `path: authority/<catalog>` for every
   source (SCE v0.20.0 `src/l9_semantic_compiler/product/compiler.py`, `_DERIVED_LOCK_CATALOG_DIR = "authority"`:
   "Where a derived lock's verified catalog bytes are materialized, relative to the lock itself"). Without them
   the catalogs resolve nothing: `product-build` also leaves the kind, archetype, schema and boundary gates
   unresolved, and `implementation-build` refuses with `implementation authority catalogs are not bound at one
   pinned revision` before reaching the #305 check. They were added under the CTO scope amendment.
2. **The topology binding cannot be exact.** `product-topology.yaml` has no `provenance.current_revision`, so
   `product_topology_exact_binding_current` and `self_host_current_root_revisions_resolved` stay unresolved
   (MSP-REPO-001). Settling it edits `product-topology.yaml`, which this lane may not touch.
3. **Unprovenanced roots.** `contracts/`, `docs/adr/`, `src/` and `tests/` are reported `unprovenanced_root`: no
   compiler receipt in the repository attests their files. This is the same result the SCE guide records for
   l9-state (§8), not a declaration error.
4. **Product-kind exception.** With the catalogs present, the topology's
   `kind_exception_ref: l9.product-kind-exception/memory-hosted-service@1` binds, and its remaining effective
   obligation `dependency_identity_dimensions_resolved` is reported unresolved.

## `Unknown` values

| Id | Field | Why it is not settled |
|---|---|---|
| MSP-REPO-001 (material) | `repository-spec.yaml` `product_binding.topology.revision_ref`, `provenance.product_topology_revision` | `product-topology.yaml` declares no `provenance.current_revision`; settling it edits that file, outside this lane |
| MSP-REPO-002 | `repository-spec.yaml` `projection_compilation.outputs` (empty) | no compiler-owned projection of this repository's docs has been authorized |
| MSP-REPO-003 | `repository-spec.yaml` `projection_compilation.staleness.rule` | no repository-local staleness rule exists to read; `fail_closed` kept |
| MSP-WF-001 | `workflow-spec.yaml` `recovery.resumable` | the source defines no resumable admission |
| MSP-WF-002 | `workflow-spec.yaml` `provenance.source_revision`, `source_digest` | read from this branch's working tree; its commit is unknown until merge |
| MSP-WF-003 | workflows other than write admission | only canonical write admission is declared |
