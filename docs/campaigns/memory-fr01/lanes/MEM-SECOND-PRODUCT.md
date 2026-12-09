Brief-Kind: builder

# CTO ASSIGN MEM-SECOND-PRODUCT — declare l9-graphiti-memory as a compiler product

Campaign MEM-FR01 (Memory CTO session_0144YsS1PeqpLHhHQpgMJLRH). Repository: Quantum-L9/l9-graphiti-memory.
Operator instruction (typed in the master session, 2026-12-09): "give it to the Memory CTO".
Do not use Program Execution / PEC. You implement it yourself.

## GitHub API freeze

The GitHub API quota is exhausted until 21:15:16Z on 2026-12-09. Make no GitHub calls before 21:16Z: no
`gh api`, no push, no add_repo, no clone and no fetch. Work locally until then.

## Defect

Today the repository declares only `product-topology.yaml`. With the Semantic Compiler Engine (SCE)
v0.20.0, `product-build`, `implementation-build` and `repo-contracts` each exit 2 with
UNSATISFIED_PRECONDITION, because `repository-spec.yaml` is missing.

## Required change

1. Read the guide first, read-only: Quantum-L9/l9-semantic-compiler-engine `docs/PRODUCT-REHEARSAL-GUIDE.md`
   and `docs/evidence/sce-sprint/README.md`. Read access to that repository is pre-authorized (add_repo
   without push), but only after 21:16Z.
2. Declare these at the paths and schemas the guide names, using the SCE v0.20.0 release:
   - `repository-spec.yaml`
   - `workflow-spec.yaml`
   - `semantics.lock.yaml`
   - `contracts/compiler-core.yaml`
3. No fabricated values. Every value must be read from the repository: `pyproject.toml`, `Makefile`,
   `.github/workflows/*`, `product-topology.yaml`, `src/`. Anything the declarations cannot settle is
   written as `unknown`, in whatever form the guide prescribes for it, never as a guess.
4. Pin semantics to the admitted Quantum-L9/.github v3.48.0 only (lock 575ed15e). No candidate or unadmitted
   revisions. Read .github only through git
   (`https://github.com/Quantum-L9/.github`, ref v3.48.0), because REST and add_repo refuse it.
5. Run SCE v0.20.0 locally, against your branch, with `product-build`, `repo-contracts` and
   `implementation-build`. Done means:
   - `product-build` and `repo-contracts` no longer exit with UNSATISFIED_PRECONDITION;
   - `implementation-build` is still expected to refuse until .github#305 (the python-dependency-package
     binding) is admitted. Quote that refusal and do not try to fix it.

   Any other non-zero exit is a finding to fix within these paths, or to report verbatim.
6. `docs/campaigns/memory-fr01/MEM-SECOND-PRODUCT/REPORT.md` must contain:
   - the exact compiler commands;
   - the SCE version and commit;
   - each output quoted verbatim, with its exit code;
   - the list of `unknown` values, each with the reason it could not be settled.
7. First commit: this brief's text verbatim, as the spec at
   `docs/campaigns/memory-fr01/lanes/MEM-SECOND-PRODUCT.md`.

## WRITE PATHS
- `docs/campaigns/memory-fr01/lanes/MEM-SECOND-PRODUCT.md`
- `docs/campaigns/memory-fr01/MEM-SECOND-PRODUCT/REPORT.md`
- `repository-spec.yaml`
- `workflow-spec.yaml`
- `semantics.lock.yaml`
- `contracts/compiler-core.yaml`

Touch nothing else. The guide may require another file, such as a schema-registered path or a validator
fixture. If so, report `CTO-QUESTION:` with the guide line that requires it and wait for the answer, which
comes in the same turn. Do not add the file on your own.

## SPEC
- `docs/campaigns/memory-fr01/lanes/MEM-SECOND-PRODUCT.md`
- The four declarations exist and validate under SCE v0.20.0.
- No fabricated values: every concrete value traces to a repository file or to .github v3.48.0, and
  everything else is `unknown`.
- `product-build` and `repo-contracts` exit without UNSATISFIED_PRECONDITION. Their output is quoted in
  REPORT.md and in the PR body.
- No existing file changes. All existing tests and CI stay green.

## PUBLISH
- After 21:16Z, branch from freshly fetched origin/main. Never rebase.
- Make scoped commits with explicit pathspecs.
- Run `python3 ops/autonomy/l4_local.py begin --contract-id MEM-SECOND-PRODUCT`, then `authorize-release`.
- Then run `PR_REMEDIATE=0 make pr` as a separate call, from the governance Makefile (`l9 pr` /
  `make -C "$GOV" pr WS="$PWD"`).
- Put the quoted `product-build` and `repo-contracts` outputs in the PR body, using `.l9/pr/pr-intent.json`.
- Report `CTO-STATUS: published <pr> <head>`.
- Drive CI green, fix-first: any red check is yours to fix.
- Then report `CTO-STATUS: ready-to-merge <pr> <head>`.

Report every gate refusal verbatim.

## SCOPE AMENDMENT (CTO ANSWER 2026-12-09T21:28Z)
Both B8 CTO-QUESTIONs are answered YES. The WRITE PATHS gain:
- `authority/**`: exactly the 8 catalog files that SCE v0.20.0 `product-lock` writes at .github v3.48.0
  (575ed15e), byte-exact and unedited.
- `tools/assurance/check_recursive_alignment.py`: add only `repository-spec.yaml`, `workflow-spec.yaml`,
  `semantics.lock.yaml`, `contracts` and `authority` to `ALLOWED_TOP_LEVEL`, beside `product-topology.yaml`.
  No other change to that file.
`product-topology.yaml` stays unchanged. Its missing `provenance.current_revision` stays recorded as
MSP-REPO-001 (`Unknown`).

## MASTER CONDITIONS (CTO ANSWER, master → Memory CTO, 2026-12-09T21:42Z)
- The `ALLOWED_TOP_LEVEL` extension covers only the five named entries. It is not a wildcard. The
  recursive-alignment check must still reject any other new top-level entry. The auditor verifies this
  with a negative case: an unlisted root entry still raises `forbidden top-level entry`.
- The `authority/` catalogs must be byte-exact copies of admitted .github v3.48.0 at lock 575ed15e. The
  lane spec records, for each file, its .github source path, the .github commit and its sha256. The
  auditor re-hashes every file against .github at that commit. No candidate catalogs.

## authority/ catalog provenance

| repo path | .github source path | .github commit | sha256 |
|---|---|---|---|
| `authority/authority_model.yaml` | `semantics/authority_model.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `9303ee5910f3db2b10abe71bdcb5e360128ee77e7e4bd3ebe9e05dba77018620` |
| `authority/binding_catalog.yaml` | `semantics/binding_catalog.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `6f634102a2acd33fff6f968f505f3f6c7323d7560af4be50c888462ce23ab240` |
| `authority/dependency_archetypes.yaml` | `semantics/dependency_archetypes.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `31d846c51c4f83c87c3ce697e720e73921d108a1946ed81e121f7bfa61e0a8d7` |
| `authority/implementation_ir.schema.yaml` | `semantics/implementation_ir.schema.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `ecd8423b052edbf5496249464d3d1f567b328b1a37c0fceb40af93dfdccb08d6` |
| `authority/product_kinds.yaml` | `semantics/product_kinds.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `294ae7a47b93619bd655619874d962b244e5c027eb6dd31ea508c53d129ace13` |
| `authority/product_topology.schema.yaml` | `semantics/product_topology.schema.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `2f3d9f8b92c33170b67b25d696ffae9a64a7fa7bff6cae8b97f4cc5da310f2ed` |
| `authority/repository_registry.yaml` | `semantics/repository_registry.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `ee2d03e6d4fc80184e5d428888db026fc4b12a013c44950e8752a129cf595afd` |
| `authority/technology_capabilities.yaml` | `semantics/technology_capabilities.yaml` | `575ed15e534530ae9f94af3b50fbdd37a12535dc` | `2c7f8c3f7f98bc48fe782cc72a62d676541f2abfe9c38ba55a8eb948edff3ed6` |
