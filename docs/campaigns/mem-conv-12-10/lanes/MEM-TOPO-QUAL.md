Brief-Kind: builder

# Lane MEM-TOPO-QUAL — qualify Memory's existing topology publication-plan ingestion against Topology v4.1.0 / Meta v4.6.0

Campaign: mem-conv-12-10 → MEMORY OPERATIONAL ACTIVATION (sub-CTO MEMORY session_01X2K62JGXC5EbPGMKJzDqH8), master P1.
Repositories: Quantum-L9/l9-graphiti-memory (write: evidence/receipt docs and, only if §3 demonstrates it, test
fixtures); Quantum-L9/l9-constellation-topology and Quantum-L9/l9-meta-injector (read-only, pre-authorized).

Operator mandate (binding): ARCHITECTURE FROZEN. NO NEW FEATURES. NO PEC. Qualify what exists; resolve only a
DEMONSTRATED missing seam, through its authoritative owner. Fabricated evidence is a FAIL. ACTIVE AUTONOMY
DIRECTIVE (L9-AUTONOMY-001..003) applies.

## Row 0 — fresh-session CNV-6 probe (do this first, before anything else)

You are a fresh session. Record verbatim: (a) the list of `mcp__*` tool-name prefixes available to you (names only,
e.g. `mcp__<uuid>__memory_hydrate`), and whether any memory tools (`memory_hydrate`, `memory_search`,
`memory_write_agent`, `memory_health`) are present; (b) SessionStart's `health=` line. PASS = L9-Memory connector
tools present. Do not call any of them beyond a single `memory_health` (or capabilities) if present, and record its
effective readable/writable namespace counts versus the configured 62/60 (#269) without printing any secret.

## SPEC

Lane spec file the PR carries: `docs/campaigns/mem-conv-12-10/lanes/MEM-TOPO-QUAL.md` in l9-graphiti-memory (this
brief verbatim plus `Brief-SHA256: <hex>`). Evidence: `docs/campaigns/mem-conv-12-10/evidence/MEM-TOPO-QUAL.md`.

Recon facts (verify each yourself; cite file:line):
- The "TopologyPublicationAdapter" is the module `src/l9_graphite_memory/ingestion/topology_publication.py`
  (`load_verified_bundle`, `load_publication_plan`, `execute_topology_publication`) with
  `ingestion/publication_identity.py`; plan type `l9.topology-publication-plan`, versions `("1.0.0",)`, lowering
  `lowering/v1|v2`, idempotency `v3`. CLI: `l9-memory ingest-topology-plan --plan … --topology-bundle … [--apply]`
  (`cli.py` `cmd_ingest_topology_plan`), preflight by default; RUNBOOK.md:120-131, ADR-078.
- Fixtures pin Topology commits 5f2b5b55 (v1) and 2db4ce6b (v2); no Meta pin; nothing references Topology v4.1.0
  (CG reports it as ec92dc8, pinning Meta d2aa9e6 — verify against the repos' tags).

Steps:
1. Resolve the exact release coordinates of Topology v4.1.0 and Meta v4.6.0 from the producer repos (tag → commit).
2. Obtain a REAL publication plan bundle plus topology packet bundle produced by the Topology v4.1.0 release path
   (its CI artifact, release asset or documented producer command run at that tag in a scratch clone). Record how.
3. Run `l9-memory ingest-topology-plan` in PREFLIGHT against it, then `--apply` into a local SQLite runtime only (never
   the hosted store), then read back. Record command, exit code, receipts verbatim.
4. Verdict per check: plan type/version accepted, integrity (sha256) verified, identity v3, lowering version, apply
   and readback. A rejection is evidence: classify it (producer contract change vs consumer defect), quote the
   producer's contract at the tag, and send a CTO-QUESTION naming file:line; do NOT change ingestion code here.
5. Only if all checks pass: you MAY add the v4.1.0 bundle as a new fixture set beside the existing ones with a
   PROVENANCE.md (tag, commit, command), plus a test reusing the existing e2e test's pattern, so CI keeps proving it.

Acceptance criteria:
- Row 0 recorded; evidence names the producer tag/commit and how the bundle was produced; every check has a verdict
  with output; no hosted write; no ingestion-code change; every check on the PR green.

## WRITE PATHS

- `docs/campaigns/mem-conv-12-10/lanes/MEM-TOPO-QUAL.md`
- `docs/campaigns/mem-conv-12-10/evidence/MEM-TOPO-QUAL.md`
- (only per step 5) `tests/fixtures/topology_publication_v41/**` and one new test file under
  `tests/integration/` following `test_topology_publication_e2e_v2.py`

## PUBLISH

Work in l9-graphiti-memory (add_repo push, clone, register_repo_root). Scoped commits, `l4_local.py begin
--contract-id MEM-TOPO-QUAL`, `authorize-release`, then as a separate call `PR_REMEDIATE=0 make pr`. Subscribe,
drive green, report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head>` and `CTO-STATUS: idle`.
Never merge.

Brief-SHA256: cb5c93bba12c65ffb5713f58fb7e4149e54e96a4d80cb8b2e14140ac8d225dae
