# Lane MEM-ORG-NS — one organization namespace for agent and hook memory

Brief-SHA256: 522b19a0677f8b11a540108bd3e110a0e45688909b22911a42a9e5f5fab09d50 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-ORG-NS

Brief-Kind: builder

# Lane MEM-ORG-NS (3.4.9 batch item A + D) — one organization namespace for agent and hook memory

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY; directive M-DIR-MEM-70).
Repository: Quantum-L9/l9-graphiti-memory (attach with push), base main 07e93608.
Operator rulings (verbatim, typed in the master session 2026-12-11):
- "I feel like namespace should be the org. And get added once. Then repos get treated like you said."
- "What else needs a fix before redeploy and rerelease I'm tired of fixing in tiny increments you can do a deep probe and diagnostic now then a bound repair"
Memory is ON (M-DIR-ALL-28): memory_hydrate ["l9-graphiti-memory"] first; memory_search before each design decision (search: "namespace grant", "ADR-006", "provenance repository", "l9-workspace hook refused"); memory_record_reuse when a record changes/confirms an action; one memory_write_agent per confirmed lesson; memory_synthesize_procedures at close.

## Evidence (Memory CTO, today)
- Hook principal hosted search on 3.4.8 is refused whole: "-32010 principal 'hook-surface:claude-code:client:af0dd8fc884f' is not authorized to read 'l9-workspace'" because CG adds the shared fan-in namespace and the hook grant is ["@l9-repositories"]; memory_service.py:1426-1438 fails the whole request on one unauthorized namespace.
- provenance.repository is null on every agent-lane record (e.g. records 3d760cdd, 95e3fe00, 958ce2a0).
- 418 records exist in the hosted store across per-repo namespaces (l9-graphiti-memory, cursor-governance, l9-constellation-topology, l9-meta-injector, l9-deploy, …).

## SPEC
Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS.md (this brief verbatim plus Brief-SHA256).

Acceptance criteria:
- A write via memory.write_agent without provenance.repository is refused with a clear error; with it, the record lands in namespace quantum-l9 carrying provenance.repository.
- A search or hydrate naming no namespace covers quantum-l9 (plus the legacy per-repo namespaces the caller may read) and accepts a repository filter.
- A request naming one authorized and one unauthorized namespace returns results for the authorized one and lists the refused one in the receipt.
- The hook principal can hydrate and search quantum-l9 with the proposed grant values (test fixture).
- The migration tool's dry-run reports per-namespace counts and writes nothing.
- The PR body carries the exact final L9_MEMORY_OAUTH_GRANTS_JSON and L9_MEMORY_HOOK_PRINCIPALS_JSON values.
- CI green at the live head, mergeable clean.

1. New ADR (next free number, expected ADR-111) "Organization namespace": amends ADR-006 (and any ADR naming per-repo namespaces as the write unit); records the ruling verbatim. Decisions:
   a. One org namespace `quantum-l9` (equal to tenant_id) for agent and hook memory. Repository identity moves to `provenance.repository` (owner/name), REQUIRED on agent-lane (`memory.write_agent`, `write_governed`) and hook writes (`memory.ingest`, `ingest_governed_candidate`, `close`); refused with a clear error when absent. Not required for operator CLI writes.
   b. `provenance.repository` is a search/hydrate FILTER (new optional request field `repository`) and a ranking boost when it equals the caller's stated repository (ranking.py: a bounded additive factor, documented; keep ranking policy versioned).
   c. Default search/hydrate scope = the org namespace when the caller names none.
   d. `l9.constellation/*` stays SEPARATE (Topology publications: high volume, separate ADR-078 provenance chain); the same principals read it via grant patterns.
   e. Multi-namespace requests: FILTER-AND-REPORT (search the authorized subset; receipt lists namespaces_authorized and namespaces_refused); never fail the whole request for one unauthorized namespace (memory_service.py:1426-1438 and the hook envelope path).
   f. Legacy per-repo namespaces: readable through a legacy alias (a search/hydrate on the org namespace also reads the legacy per-repo namespaces the caller may read) until a one-time migration moves them; migration tool under tools/ runs on the operator MAINTAIN path (dry-run default; idempotent; preserves record ids or writes superseding copies with provenance.repository derived from the old namespace via the repository registry; reports counts). Do NOT run it against production.
2. Grants: one entry per principal. Produce the exact final values (in the PR body and the ADR) for:
   - L9_MEMORY_OAUTH_GRANTS_JSON (operator subject google-oauth2|109720409360060239454): read ["quantum-l9", "l9.constellation/*", legacy alias as needed], write ["quantum-l9"], promote per current.
   - L9_MEMORY_HOOK_PRINCIPALS_JSON (l9-memory-hooks entry): operations [write, ingest_candidate, close, hydrate, search], read ["quantum-l9"], write ["quantum-l9"], other keys unchanged.
   Keep `@l9-repositories` working for one release (alias) so the deployed grants do not break before the operator applies the new values.
3. Tests: allow/deny matrix for repository-required writes, org default scope, filter-and-report, legacy alias reads, migration dry-run, hook principal on the org namespace; existing suites green (targeted runs; full suite in CI).
4. Do NOT edit authz/oauth.py's JWKS fetch/backoff functions (owned by lane MEM-HANG). Do NOT edit adapters/postgres_store.py (owned by MEM-PG-PREFILTER) — if a store change is unavoidable, CTO-QUESTION first.

## WRITE PATHS
src/l9_graphite_memory/authz/** (except oauth.py JWKS fetch/backoff), services/memory_service.py, mcp_tools.py, contracts/requests.py, contracts/receipts.py, retrieval/ranking.py, config/models.py, config/loader.py, tools/migrate_org_namespace.py (or similar), docs/adr/ADR-111-*.md + docs/adr/README.md, tests, lane spec docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS.md.

## PUBLISH
Fresh worktree (agent_worktree_start.sh). Scoped commits, l4_local.py begin --contract-id MEM-ORG-NS, authorize-release, then separately `PR_REMEDIATE=1 make pr` (operator ruling M-NOT-ALL-64, verbatim "I meant 1 for both"; it supersedes the protocol's `PR_REMEDIATE=0 make pr` until CG M-DIR-CG-61 updates the protocol). subscribe_pr_activity; fix red in the same turn. Report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head> lane-spec docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS.md memory: hydrate <receipt>, reuse <n>, writes <n>` with the two final grant JSON values. Never merge.
<!-- brief:end -->

## Lane decisions (builder)

- Filter-and-report lives in one place, `authz/org_namespace.py`
  `OrgNamespaceScope`, used by `MemoryService._search` (and so by hydrate).
  The hook envelope path checks operations only and leaves namespaces to the
  service, so this one change covers it.
- Legacy namespaces come from the verified repository corpus projection and
  are each filtered through `NamespacePolicy` READ. The alias never grants a
  namespace the principal may not read. When the projection is unusable, the
  read carries a `legacy_alias_unavailable` warning.
- A default read keeps the previous default (the caller's concrete read
  grants) and adds the org namespace and the readable legacy namespaces. The
  org namespace is reported as refused when the caller cannot read it.
- `repository` is enforced at the MCP door, for the tools the brief names,
  before any argument is read. The service and operator CLI do not require it.
  `CloseRequest` carries an optional `repository` that the MCP door requires.
- `memory.ingest_governed_candidate` already requires `source.repository` in
  its contract (`contracts/generated_data.py`). Stamping it into
  `provenance.repository` is in `services/generated_data.py`, outside the
  write paths (CTO-QUESTION).
- The migration copies under MAINTAIN, through the new
  `MemoryService.maintain_write`, with idempotency key
  `org-migration:<record id>`. It does not supersede, because supersession
  never crosses a namespace (ADR-008).
- `@l9-repositories` is unchanged for one release and does not grant
  `quantum-l9`.
- `tools/assurance/validate_adrs.py` range 1..111: a necessary consequence of
  adding ADR-111.
- The repository filter and ranking boost need `retrieval/planner.py` and
  `version.py`, outside the write paths (CTO-QUESTION).
- CTO ANSWER M-ANS-MEM-79 (narrows item 2): the OAuth subject's grant is read
  `["quantum-l9", "l9.constellation/*"]` plus the legacy alias read
  (`@l9-repositories`) for one release, write `["quantum-l9"]`, promote
  `["quantum-l9"]`. Promote is needed because `memory.synthesize_procedures`
  checks PROMOTE.
- CTO ANSWER (MEM-ORG-NS questions, 2026-12-11), all approved. The write
  paths widen to:
  - `src/l9_graphite_memory/cli.py` and `remote_client.py`: `--repository` on
    remote `write` and `close`. The default is the owner/name of the corpus
    member `_remote_namespace` resolves; the CLI refuses client-side when
    neither resolves. `RemoteMemoryClient.close` already serialises
    `CloseRequest.repository`, because it sends every non-null field, so
    `remote_client.py` is unchanged.
  - `retrieval/planner.py`: the repository filter and the ranking-boost
    wiring only.
  - `version.py`: only `RANKING_POLICY_VERSION`, now `memory-ranking/v3`.
  - `services/generated_data.py`: the one line stamping
    `provenance.repository`.
- Search/hydrate carry two fields. `repository` is a selector.
  `prefer_repository` is the caller's own repository and only adds the
  bounded 0.05 boost. Either field means selector canonicalization v4, which
  is now advertised.
- The migration tool writes through `sys.stdout.write`: the
  recursive-alignment security rule forbids `print`.
- Validation evidence (CTO ANSWER on the MEM-ORG-NS blocker, option b): V-001
  failed on #332 because three fan-in tests reversed by ADR-111 decision e were
  removed without a declaration. V-003 and V-011 failed because ADR-111 and
  `authz/org_namespace.py` each move a pinned count by one (110→111, 153→154).
  The fix touches `tools/assurance/suite_declared_removals.json` and
  `tools/assurance/generate_validation_evidence.py`. Both are outside #332's
  footprint (ADR-0052), so the fix is a child PR stacked on #332, and the CTO
  merges it into #332's branch.
