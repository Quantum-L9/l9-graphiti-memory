## LANE MEM-I2 — graph substrate credential necessity (memory#256, CG#1411)

Question the operator asked (MEM2): is `L9_MEMORY_GRAPH_NEO4J_PASSWORD` actually necessary for the hosted Memory service under the target architecture? That architecture has one agent-facing Memory: the hosted PostgreSQL-backed service on C1. Graphiti or Neo4j may participate only as a separately justified, qualified derived implementation.

Facts the CTO already established. Re-verify each one; do not trust it:
- `.l9/deployment.yaml:53-68` pins `L9_MEMORY_STORE_BACKEND: postgres`, `L9_MEMORY_PROJECTION_BACKEND: none`, `L9_MEMORY_GRAPH_BACKEND: neo4j`, `L9_MEMORY_GRAPH_NEO4J_URI/DATABASE/USER`, and `GRAPHITI_MCP_URL`. It pins no password.
- The password is read at `src/l9_graphite_memory/config/loader.py:53-56` and required as described in `adapters/factory.py:~119` and `config/models.py:~290`.
- Live `https://memory.quantumaipartners.com/healthz` (public, unauthenticated) reports `package_version` 3.4.5 with no graph section and no degraded reasons.
- Issue #256's comment of 2026-12-02 records the substrate handoff (container `l9-memory-graph-neo4j`, Infisical names, empty state).
- CG#1411 records an auto-mode denial of copying `L9_MEMORY_GRAPH_NEO4J_PASSWORD` from Infisical project cursor-governance to the project l9-deploy renders runtime.env from.

Work. This is read-and-reason plus one receipt document. No runtime change.
1. From code at main: determine what the server does at startup and per request when `L9_MEMORY_GRAPH_BACKEND=neo4j` and the password is absent. Does it fail, degrade, disable graph operations, or fall back? Cite file:line, and run the relevant unit tests locally (offline) to show it.
2. List every operation that depends on the graph backend (graph ops in `mcp_tools.py`, `graph/contracts.py`, `contracts/capabilities.py`). Classify each one: canonical agent-facing memory, or derived projection or intelligence.
3. Find the qualification evidence for the Neo4j graph-intelligence path (ADR-093 amendment, G34-D, `docs/graph-intelligence/`, `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/PROFILE_DELTA_3.4.0_GRAPH_ON.md`, release receipts 3.4.x). State whether a qualification receipt exists for the deployed profile. Say UNKNOWN where evidence is absent.
4. Write the receipt `docs/receipts/graph-substrate-necessity-2026-12-08.md` with sections: Question, Evidence (cited), Behaviour without the credential, Qualification status, Verdict (one of NECESSARY / NOT NECESSARY / NECESSARY ONLY IF GRAPH-ON IS QUALIFIED), Options for the Memory owner with consequences. Make no recommendation to copy, print or provision any credential.
5. Also commit the lane spec (the text of this lane section, verbatim) at `docs/campaigns/memory-12-07-26/lanes/MEM-I2.md`.
