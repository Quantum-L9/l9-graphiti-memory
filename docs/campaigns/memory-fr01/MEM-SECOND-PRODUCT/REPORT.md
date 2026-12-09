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

The lock was generated with:

```bash
l9-semantic-compiler product-lock --topology product-topology.yaml --repository-spec repository-spec.yaml \
  --workflow-spec workflow-spec.yaml --authority-root <.github checkout> \
  --authority-revision 575ed15e534530ae9f94af3b50fbdd37a12535dc --output semantics.lock.yaml
```

`product-lock` also materializes the 8 pinned catalogs under `authority/` beside the lock. `authority/` is
outside this lane's write paths and is **not** committed (open CTO-QUESTION; see "Findings").

## Runs against this branch

Each command was run from the branch head `8f440d7`, with `--source-root` the repository root:

### `product-build` — exit 2

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler product-build --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out/product-build
```

```yaml
files:
- /tmp/claude-0/s/809858404659/scratchpad/branch-out/product-build/product-topology.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out/product-build/repository-spec.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out/product-build/workflow-spec.ir.yaml
- /tmp/claude-0/s/809858404659/scratchpad/branch-out/product-build/product-manifest.yaml
resolved: false
unresolved:
- 'repository-spec: {''id'': ''MSP-REPO-001'', ''subject'': ''product_binding.topology.revision_ref'',
  ''status'': ''product-topology.yaml declares provenance.source_revision but no provenance.current_revision,
  so the exact topology binding has no revision to name. Settling it changes product-topology.yaml,
  which this lane may not edit.''}'
- resolved_manifest_gate:admission_authority_resolved
- resolved_manifest_gate:admission_requirements_resolved
- resolved_manifest_gate:architecture_obligations_resolved
- resolved_manifest_gate:authority_boundaries_valid
- resolved_manifest_gate:capability_closure_resolved
- resolved_manifest_gate:conformance_profile_artifact_current
- resolved_manifest_gate:conformance_profile_coordinate_bound
- resolved_manifest_gate:conformance_requirements_resolved
- resolved_manifest_gate:dependency_identity_dimensions_resolved
- resolved_manifest_gate:product_archetype_resolved
- resolved_manifest_gate:product_kind_exception_absent_or_exactly_bound_and_admitted
- resolved_manifest_gate:product_kind_resolved
- resolved_manifest_gate:product_topology_exact_binding_current
- resolved_manifest_gate:product_topology_schema_valid
- resolved_manifest_gate:repository_structure_realized
- resolved_manifest_gate:required_adapters_resolved
- resolved_manifest_gate:required_ports_resolved
- resolved_manifest_gate:self_host_current_root_revisions_resolved
- resolved_manifest_gate:source_product_topology_valid
- resolved_manifest_gate:unresolved_hard_semantic_gaps_empty
- product_kind_exception:malformed_unadmitted_or_unbound_exception_claim_is_invalid_not_ignored
unresolved_detail:
  repository_structure_realized:
  - unprovenanced_root:contracts/
  - unprovenanced_root:docs/adr/
  - unprovenanced_root:src/
  - unprovenanced_root:tests/
```

### `repo-contracts` — exit 0

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler repo-contracts --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out/repo-contracts
```

```yaml
files:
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
- blocks: .l9/architecture.yaml
  field: product.kind
```

### `implementation-build` — exit 2

```bash
/tmp/claude-0/s/809858404659/scratchpad/sce-venv/bin/l9-semantic-compiler implementation-build --source-root /home/user/l9-graphiti-memory --output-dir /tmp/claude-0/s/809858404659/scratchpad/branch-out/implementation-build
```

```yaml
diagnostics:
  catalogs:
  - binding_catalog.yaml
  - implementation_ir.schema.yaml
  - technology_capabilities.yaml
  lock_revision: 575ed15e534530ae9f94af3b50fbdd37a12535dc
  revision: 575ed15e534530ae9f94af3b50fbdd37a12535dc
message: implementation authority catalogs are not bound at one pinned revision
status: refused
typed_failure: l9.semantic-compiler.error/UNRESOLVED_REFERENCE
```

## Outcome against the brief

- `product-build`: exit 2 with a typed `resolved: false` / `unresolved` result. It no longer exits with
  UNSATISFIED_PRECONDITION.
- `repo-contracts`: exit 0, `status: emitted`; every projection is `not_admitted`. Its outputs go only to
  `--output-dir`; no repository file was rewritten.
- `implementation-build`: exit 2, refused. Without the `authority/` catalogs the refusal is
  `implementation authority catalogs are not bound at one pinned revision`. With the 8 catalogs present (run on a
  disposable copy) it is the expected #305 refusal, quoted verbatim:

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

## Findings

1. **`authority/` catalogs (open CTO-QUESTION).** The derived lock names `path: authority/<catalog>` for every
   source (SCE v0.20.0 `src/l9_semantic_compiler/product/compiler.py`, `_DERIVED_LOCK_CATALOG_DIR = "authority"`:
   "Where a derived lock's verified catalog bytes are materialized, relative to the lock itself"). Without them
   the catalogs resolve nothing, so `product-build` adds the kind, archetype, schema and boundary gates to its
   unresolved list and `implementation-build` refuses before it reaches the #305 binding check.
2. **The topology binding cannot be exact.** `product-topology.yaml` has no `provenance.current_revision`, so
   `product_topology_exact_binding_current` and `self_host_current_root_revisions_resolved` stay unresolved
   (MSP-REPO-001). Settling it edits `product-topology.yaml`, which this lane may not touch.
3. **Unprovenanced roots.** `contracts/`, `docs/adr/`, `src/` and `tests/` are reported `unprovenanced_root`: no
   compiler receipt in the repository attests their files. This is the same result the SCE guide records for
   l9-state (§8), not a declaration error.
4. **Product-kind exception claim.** `product_kind_exception:malformed_unadmitted_or_unbound_exception_claim_is_invalid_not_ignored`
   is reported for the topology's `kind_exception_ref: l9.product-kind-exception/memory-hosted-service@1`. Whether
   it resolves once the catalogs are present was observed only on the disposable copy, where the list instead
   names `product_kind_exception:effective_obligation:dependency_identity_dimensions_resolved`.

## `Unknown` values

| Id | Field | Why it is not settled |
|---|---|---|
| MSP-REPO-001 (material) | `repository-spec.yaml` `product_binding.topology.revision_ref`, `provenance.product_topology_revision` | `product-topology.yaml` declares no `provenance.current_revision`; settling it edits that file, outside this lane |
| MSP-REPO-002 | `repository-spec.yaml` `projection_compilation.outputs` (empty) | no compiler-owned projection of this repository's docs has been authorized |
| MSP-REPO-003 | `repository-spec.yaml` `projection_compilation.staleness.rule` | no repository-local staleness rule exists to read; `fail_closed` kept |
| MSP-WF-001 | `workflow-spec.yaml` `recovery.resumable` | the source defines no resumable admission |
| MSP-WF-002 | `workflow-spec.yaml` `provenance.source_revision`, `source_digest` | read from this branch's working tree; its commit is unknown until merge |
| MSP-WF-003 | workflows other than write admission | only canonical write admission is declared |
