# Lane MEM-HANG — the hosted server never hangs an authenticated call

Brief-SHA256: 3a05b172ba941d49c89deb608115a74469fb5e47649dc7d9aa20a7ca6176484b (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-HANG

Brief-Kind: builder

# Lane MEM-HANG (3.4.9 batch item B) — the hosted server never hangs an authenticated call

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY; directive M-DIR-MEM-70).
Repository: Quantum-L9/l9-graphiti-memory, base current origin/main (≥ 84f5251f).
Operator, verbatim: "What else needs a fix before redeploy and rerelease I'm tired of fixing in tiny increments you can do a deep probe and diagnostic now then a bound repair".
Memory is ON (M-DIR-ALL-28): memory_hydrate ["l9-graphiti-memory"] first; memory_search before each design decision ("hang timeout", "authenticated calls timed out 3.4.7"); record reuse; write lessons; at close memory_synthesize_procedures (until 3.4.9 deploys it is refused — record "synthesize: refused (PROMOTE)").

## Incident evidence (Memory CTO, 2026-12-11 ~21:26–21:31Z, hosted 3.4.7)
readyz/healthz 200 in <1s (postgres/graph healthy); unauthenticated POST /mcp → 401 in 0.7s; Auth0 discovery 200 in 0.28s; but EVERY authenticated call hung: connector memory_health timed out at 60s, hook-principal hosted search URLError after 10.5s. Recovered only by the 3.4.8 redeploy. Root cause unknown (no C1 logs). Master deep probe points: server.py:834 await_blocking with no timeout; server.py:260 initialize/tools/list/ping run on the 8-thread tool pool; search has no default Deadline; projection search has no tight timeout (projections transport.py:105, factory.py:278-281); authz/oauth.py:301 JWKS backoff stamps the clock before the fetch; no per-tool duration logging.

## SPEC
Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-HANG.md (this brief verbatim plus Brief-SHA256).

Acceptance criteria:
- A tool call exceeding the server timeout returns a JSON-RPC timeout error within the configured budget instead of hanging.
- initialize, tools/list and ping answer while every tool-pool worker is busy.
- memory.search and memory.hydrate without a caller deadline run under the server default deadline.
- A projection search timeout degrades the search (canonical results still returned, projection strategy reported failed).
- A failed JWKS fetch stamps the backoff clock after the failure.
- Each tool call logs one duration line (tool, principal type, status, ms) with no payload or secret.
- CI green at the live head, mergeable clean.

1. server.py: asyncio.wait_for around await_blocking (default ≈25s, configurable) → JSON-RPC error "tool timed out after Ns" (code consistent with the repo's error mapping); initialize/tools/list/ping on the event loop; default Deadline (≈20s) for search/hydrate when the caller sends none; per-tool duration logging at INFO, no payloads/secrets.
2. projections: search timeout ≈5s (transport.py:105, factory.py:278-281), configurable; timeout degrades, never fails the search.
3. authz/oauth.py JWKS fetch/backoff functions ONLY: stamp the backoff clock after a failed fetch (:301); bounded fetch timeout if absent. Lane MEM-ORG-NS owns the rest of authz.
4. Tests for each criterion; targeted runs; full suite in CI.
5. Lane spec notes the incident evidence and which item addresses which failure mode; root cause UNKNOWN without C1 logs.

## WRITE PATHS
src/l9_graphite_memory/server.py, src/l9_graphite_memory/projections/transport.py, src/l9_graphite_memory/projections/factory.py (paths as found), src/l9_graphite_memory/authz/oauth.py (JWKS fetch/backoff only), tests, lane spec. Config keys: read from env in server.py, or CTO-QUESTION (config/models.py + loader.py belong to MEM-ORG-NS). Never adapters/postgres_store.py (MEM-PG-PREFILTER).

## PUBLISH
Fresh worktree (agent_worktree_start.sh). Scoped commits, l4_local.py begin --contract-id MEM-HANG, authorize-release, then separately `PR_REMEDIATE=1 make pr` (operator ruling "I meant 1 for both"; supersedes the protocol's `PR_REMEDIATE=0 make pr`). subscribe_pr_activity; fix red in the same turn. Report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head> lane-spec docs/campaigns/mem-conv-12-10/lanes/MEM-HANG.md memory: hydrate <receipt>, reuse <n>, writes <n>`. Never merge.
<!-- brief:end -->

## Incident mapping (builder, 2026-12-11)

Root cause: **UNKNOWN**. No C1 logs from the 3.4.7 window exist, so no item
below is proven to be the cause; each removes one unbounded wait that is
consistent with the evidence.

| Failure mode consistent with the evidence | Where | Item |
|---|---|---|
| Unauthenticated `/mcp` answered at once while every authenticated call stalled: authentication reads the issuer's keys on its own 4-worker pool under one lock. A failed key read stamped its 5 s backoff with the time taken *before* a read that can take two 5 s fetches, so the backoff had always expired by the time it was recorded and every queued caller re-read the unreachable issuer in turn (about 10 s each, matching the hook's URLError after 10.5 s). | `authz/oauth.py` `IssuerKeys._key_locked` | 3: `_failed_at` is stamped after the failure; the per-document fetch timeout (5 s) already existed and is unchanged. |
| A slow tool (store or projection) holds the request with no bound; the connector gave up at 60 s. | `server.py` `/mcp` → `await_blocking` | 1: `dispatch_http` wraps the tool pool in `asyncio.wait_for` (`L9_MEMORY_TOOL_TIMEOUT_SECONDS`, default 25 s, below the remote client's 30 s); past it the caller gets JSON-RPC `-32603` with `data.type = ToolTimeoutError` and an outcome-unknown message. The worker thread is not interrupted. |
| `initialize`, `tools/list` and `ping` queued behind 8 busy tool workers, so even the handshake hung. | `server.py` `/mcp` | 1: these three methods answer on the event loop (`EVENT_LOOP_METHODS`). |
| `memory.search` / `memory.hydrate` with no caller deadline ran every store query unbounded. | `server.py` tool dispatch | 1: `call_with_read_deadline` gives hydrate `deadline_ms` (`L9_MEMORY_DEFAULT_READ_DEADLINE_MS`, default 20 000) and activates the same deadline around search, so each store query is bounded by the time left. |
| A slow Graphiti projection held a search for the transport's 30 s default, plus the tool listing and session handshake. | `transport.py` `HttpMcpTransport` | 2: search tools (`search_memory_facts`, `search_facts`, `search_nodes`, `get_episodes`), their tool listing and the handshake they open run under `L9_MEMORY_PROJECTION_SEARCH_TIMEOUT_SECONDS` (default 5 s); the timeout is a `ProjectionError`, which the existing search path reports as a failed strategy while canonical results still answer. |
| No record of which call was slow. | `server.py` | 1: one INFO line `mcp tool call` per call with `tool`, `principal_type`, `status` (`ok`, `tool_error`, `error`, `timeout`) and `duration_ms`; no arguments, results, identities or credentials. |

Decisions recorded by the builder:

- The three settings are read from the environment in `server.py` and
  `transport.py`; `config/models.py` and `loader.py` (MEM-ORG-NS) are untouched.
  `adapters/factory.py` needed no change: the transport reads its own setting.
- The timeout code is `-32603` (the repository's code for a server-side failure
  of the call), so the remote client classifies it as a tool failure. A client
  that should treat it as `OUTCOME_UNKNOWN` for writes is a `remote_client.py`
  change outside this lane.
- Tests: `tests/unit/test_mem_hang_bounds.py`, one or more per criterion.
