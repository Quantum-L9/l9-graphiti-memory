# Lane MEM-PG-PREFILTER — bound the PostgreSQL store's waits

Brief-SHA256: 6c3c0232657dec2d06f8394bbe4ffc2237822074b7b70a1e8fc72e555fd5c4d9 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-PG-PREFILTER

Brief-Kind: builder

# Lane MEM-PG-PREFILTER (3.4.9 batch item C + Postgres hang items) — Quantum-L9/l9-graphiti-memory, base main 07e93608

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY; directive M-DIR-MEM-70). Operator, verbatim: "What else needs a fix before redeploy and rerelease I'm tired of fixing in tiny increments you can do a deep probe and diagnostic now then a bound repair". Memory is ON (M-DIR-ALL-28): hydrate ["l9-graphiti-memory"] first; memory_search ("lexical pre-filter", "candidate window", "ADR-039"); record reuse; write lessons; synthesize procedures at close.

## Facts
#325 (merged d20f8384) added `_SEARCH_LEXICAL_PREFILTER` in adapters/postgres_store.py: `EXISTS (SELECT 1 FROM unnest(%s::text[]) … strpos(lower(content COLLATE "C"), needle) …)` — unindexed, a full scan of the namespace per search. #325 has no CHANGELOG entry; its ADR-039 amendment (2026-12-11) is still "Proposed". postgres_store.py:383 opens connections with no connect_timeout and no lock_timeout. 3.4.9 consolidates many namespaces into one org namespace (lane MEM-ORG-NS), so the scanned set grows.

## SPEC
Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-PG-PREFILTER.md (this brief verbatim plus Brief-SHA256).

Acceptance criteria:
- The PostgreSQL connection is opened with a connect_timeout and every session sets lock_timeout and a statement_timeout for search reads (values configurable, documented defaults).
- The lexical pre-filter is either served by an index (pg_trgm GIN on lower(content) and lower(assertion_json) with a migration) or bounded by a statement timeout that degrades the search (receipt reports the strategy failure) instead of hanging; choose pg_trgm only if the extension is available on the C1 Postgres image (check .l9/deployment.yaml / l9-deploy profile for the postgres image and whether CREATE EXTENSION pg_trgm is permitted for the app role; if unknown, ship the timeout path and record the index as a follow-up).
- Superset semantics of #325 unchanged; tests on postgres (local PG16 cluster) prove the index/timeout path and that results equal the unindexed path.
- CHANGELOG `## Unreleased` entry for #325 and this lane; ADR-039 2026-12-11 amendment status → Accepted with a note on the index/timeout decision.
- CI green at the live head, mergeable clean.

## WRITE PATHS
src/l9_graphite_memory/adapters/postgres_store.py (owned by this lane; no other lane edits it), its migration(s) under the repo's migrations path, sqlite_store.py only if parity tests need it, docs/adr/ADR-039-retrieval-planning-and-tier-fusion.md, CHANGELOG.md, tests, lane spec. Never server.py/projections (MEM-HANG) or authz/memory_service/mcp_tools/config (MEM-ORG-NS).

## PUBLISH
Fresh worktree (agent_worktree_start.sh). Scoped commits, l4_local.py begin --contract-id MEM-PG-PREFILTER, authorize-release, then separately `PR_REMEDIATE=1 make pr` (operator ruling "I meant 1 for both" supersedes the protocol's `PR_REMEDIATE=0 make pr`). subscribe_pr_activity; fix red in the same turn. Report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head> lane-spec docs/campaigns/mem-conv-12-10/lanes/MEM-PG-PREFILTER.md memory: hydrate <receipt>, reuse <n>, writes <n>`. Never merge.
<!-- brief:end -->
