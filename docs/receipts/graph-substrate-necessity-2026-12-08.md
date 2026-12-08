<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/graph-substrate-necessity-2026-12-08.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-08
/L9_META -->

# Graph substrate credential necessity (MEM-I2)

Campaign `memory-12-07-26`, lane MEM-I2 (`docs/campaigns/memory-12-07-26/lanes/MEM-I2.md`). Issues: memory#256, Cursor-Governance#1411. Operator decision MEM2 governs.

Source examined: `main` at `655e54cb1c4dbc906b007d1a77ff7a04f3e2391e` (2026-12-07). This receipt reads code and documents and changes nothing. It names secrets only by reference. It records no secret value.

## Question

Does the hosted Memory service need `L9_MEMORY_GRAPH_NEO4J_PASSWORD` under the target architecture? In that architecture the one agent-facing Memory is the hosted PostgreSQL-backed service on C1. Graphiti or Neo4j may take part only as a separately justified, qualified derived implementation.

## Evidence (cited)

### Deployment profile

- `.l9/deployment.yaml:53-68` pins `L9_MEMORY_STORE_BACKEND: postgres`, `L9_MEMORY_PROJECTION_BACKEND: none`, `L9_MEMORY_PROJECTION_RUNTIME: manifest`, `L9_MEMORY_PROJECTION_MANIFEST: /etc/l9-memory/projections/facts-v9.yaml`, `L9_MEMORY_GRAPH_BACKEND: neo4j`, `L9_MEMORY_GRAPH_NEO4J_URI`, `L9_MEMORY_GRAPH_NEO4J_DATABASE`, `L9_MEMORY_GRAPH_NEO4J_USER: neo4j`, `GRAPHITI_MCP_URL` and `L9_MEMORY_ACTIVE_BACKEND: none`. **Verified.** It pins no password and no `L9_MEMORY_GRAPH_REQUIRED`.
- `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/PROFILE_DELTA_3.4.0_GRAPH_ON.md:35-37` puts the password in the rendered `runtime.env` from Infisical, never in the profile. `:47-58` keeps `L9_MEMORY_GRAPH_REQUIRED` unset (`false`), so that a Neo4j outage cannot take canonical PostgreSQL memory offline.

### Where the password is read, and what requires it

- `src/l9_graphite_memory/config/loader.py:56` maps `L9_MEMORY_GRAPH_NEO4J_PASSWORD` to `graph_neo4j_password`. **Verified.**
- `src/l9_graphite_memory/config/models.py:131-136`: `graph_intelligence_backend` defaults to `none`, `graph_intelligence_required` defaults to `False`, and `graph_neo4j_password` is optional (`None`).
- **Correction to the brief.** Neither validation site requires the password. `config/models.py:285-292` and `adapters/factory.py:117-120` require only `graph_neo4j_uri` when the backend is `neo4j`. `adapters/factory.py:104-141` passes the password through unchanged, and nothing else in `src/` reads it.
- `src/l9_graphite_memory/adapters/neo4j_graph_intelligence.py:317-333`: when a user is set and the password is absent, the driver is built with `auth=(user, "")`. The driver opens connections lazily (`:335-338`).

### Live public probes (unauthenticated, 2026-12-08T00:47Z)

- `GET https://memory.quantumaipartners.com/healthz`: `package_version` `3.4.5`, store `postgres` healthy, projection `facts` enabled and healthy, `degraded_reasons: []`, no graph section. **Verified.** The absence of a graph section is by design: `public_health` has no graph field (`src/l9_graphite_memory/public_probe.py:84-97`).
- `GET https://memory.quantumaipartners.com/readyz`: `projection_runtime: manifest`, `graph: {enabled: true, healthy: true, required: false, ready: true}`, `readiness.status: complete`. **New fact, not in the brief.** The graph block appears only on `/readyz` (`public_probe.py:106-125`). `healthy: true` requires the schema probe queries in `health()` to succeed (`neo4j_graph_intelligence.py:424-487`). So the running carrier already authenticates to its Neo4j substrate. The public probe cannot show how: either a working credential is in the rendered runtime or the server does not enforce authentication. That mechanism is **UNKNOWN**.

### Substrate and credential history

- memory#256, comment of 2026-12-02T21:42:40Z: Neo4j Community `5.26.31` with GDS `2.13.13`, container `l9-memory-graph-neo4j` on `l9-runtime`, database `neo4j`, empty state, and secret names in Infisical project `cursor-governance`, `prod`, `/`. Community has no role-based access control, so the Graphiti writer and the Memory graph reader share username `neo4j` and the same password reference. **Verified.**
- `docs/graph-intelligence/NEO4J_BINDING.md:68-71`: on Community edition "the deployment must still use a credential distinct from Graphiti's". The handoff above shares one credential. The two conflict.
- Cursor-Governance#1411 (2026-12-03): auto mode denied copying `L9_MEMORY_GRAPH_NEO4J_PASSWORD` from `cursor-governance/prod` to the project l9-deploy renders `runtime.env` from, during memory#260. The workaround was routed to the operator. **Verified.**
- `docs/receipts/l9-memory-release-3.4.5.md:56`: l9-deploy run 47231333997 deployed 3.4.5 on 2026-12-04T00:09Z, "deployed but not service-admitted". This line is CI evidence, not an observation.

## Behaviour without the credential

This covers `L9_MEMORY_GRAPH_BACKEND=neo4j` with the URI and user set, no password, `graph_intelligence_required=false`, and a server that enforces authentication.

| Stage | Behaviour | Citation |
| --- | --- | --- |
| Settings | Validate. Only the URI is required. | `config/models.py:285-292` |
| Composition at startup | `build_graph_intelligence` constructs `Neo4jGraphIntelligence`. No connection opens. Startup succeeds. | `adapters/factory.py:115-138`; `runtime.py:378-385` |
| First probe | The driver authenticates as `(neo4j, "")`. The server rejects it, and the probe catches the error as a reported state. | `neo4j_graph_intelligence.py:319`, `:424-436` |
| Graph health | `enabled=true`, `reachable=false`, `healthy=false`, `error_class=AuthError`, no capabilities. | `neo4j_graph_intelligence.py:427-436` |
| Readiness | The graph family is not ready-gating while `required=false`: it reports `ready=true` with reason `graph is unhealthy`. Overall status becomes `PARTIAL`, and `/readyz` still answers 200 because canonical gates. With `required=true`, readiness fails and `/readyz` answers 503. | `runtime.py:214-240`, `:264-270`, `:316-342`; `server.py:865-878` |
| Probe placement | Graph and store probes run in worker threads, so an unhealthy graph cannot stall requests. Before 3.4.5 it did stall them (F-004). | `runtime.py:159`, `:215`; `docs/receipts/l9-memory-release-3.4.5.md:37` |
| Structural and analytic graph tools | Refused with a `FAILED` receipt, failure class `capability_unavailable`, because the backend serves no capability. | `graph/service.py:581-590`, `:615-617`; `graph/ports.py:173-182` |
| `graph.search` / `graph.semantic_search` | Graphiti candidates are still retrieved through the projection. Binding them to canonical support needs `NEIGHBORHOOD`, so the hits are marked unsupported with `graph_backend_unavailable`. | `graph/service.py:922-947` |
| Canonical memory (write, search, hydrate, the lifecycle) | Unaffected. It does not use the graph port. | ADR-086 `docs/adr/ADR-086-graph-intelligence-port-and-neo4j-substrate.md:65-70`; ADR-093 `docs/adr/ADR-093-graph-intelligence-v1-closure.md:44-50` (GI-031) |
| Graphiti projection delivery | Unaffected. The `facts-v9` target is `graphiti_mcp` with `required: false`. It reaches Neo4j through the separate Graphiti MCP server's own credential, not through this one. | `config/projections/facts-v9.yaml:17-22`; `.l9/deployment.yaml:67` |

There is no silent fallback to another backend and no crash. The graph surface degrades and says so.

### Locally run demonstration (offline)

Run from the checkout above with `uv sync --frozen --extra dev --extra graph-intelligence` (`neo4j` 6.3.1):

- Existing suites: `tests/unit/test_graph_intelligence_factory.py`, `tests/unit/test_neo4j_graph_intelligence_adapter.py::test_unreachable_backend_is_reported_not_raised`, `tests/unit/test_graph_public_surfaces.py::test_readiness_gates_on_graph_only_when_required` and `tests/unit/test_readiness_offload.py`. Result: **12 passed**.
- A probe script piped to the interpreter, not committed. It built `MemorySettings` with the backend `neo4j`, the URI and the user, and no password. It patched the driver factory to record the `auth` tuple and reject the session with `neo4j.exceptions.AuthError`. It printed:

```text
1 settings validate without a password: True | graph_intelligence_required = False
2 build_graph_intelligence constructs: Neo4jGraphIntelligence
3 driver auth: user='neo4j' password_empty=True
4 health: enabled=True reachable=False healthy=False error_class=AuthError capabilities=()
5 graph family required=false: ready=True reasons=('graph is unhealthy',)
6 graph family required=true:  ready=False reasons=('graph is unhealthy',)
7 real neo4j driver constructs with ('neo4j',''): BoltDriver
```

A real server's reply to the empty password was not exercised. That reply is **NOT RUN**. The rejection is modelled on Neo4j's authentication-enabled default.

## Graph-dependent operations and their classification

Every one of these is reached through the graph-intelligence plane. ADR-087 stamps each receipt `authority_class = advisory_projection` (`docs/adr/ADR-087-graph-intelligence-contracts-and-evidence-binding.md:48`), and provider nodes are never canonical records (`:92-93`).

| Operation (MCP tool) | Needs the Neo4j reader | Class | Citation |
| --- | --- | --- | --- |
| `memory.graph.search` | Binding step only. Candidates come from Graphiti. | Derived: projection retrieval, rehydrated | `mcp_tools.py:263`; `graph/service.py:312-315`, `:922-947` |
| `memory.graph.semantic_search` | Binding step only | Derived: projection retrieval, rehydrated | `mcp_tools.py:264`; `graph/service.py:312-315` |
| `memory.graph.traverse` | Yes (baseline) | Derived: intelligence | `mcp_tools.py:265`; `graph/ports.py:53-57`, `:174` |
| `memory.graph.path` | Yes (baseline) | Derived: intelligence | `mcp_tools.py:266`; `graph/ports.py:175` |
| `memory.graph.neighborhood` | Yes (baseline) | Derived: intelligence | `mcp_tools.py:267`; `graph/ports.py:176` |
| `memory.graph.structural_similarity` | Yes, with GDS | Derived: intelligence | `mcp_tools.py:268`; `graph/ports.py:59-65` |
| `memory.graph.community` | Yes, with GDS | Derived: intelligence | `mcp_tools.py:269`; `graph/ports.py:59-65` |
| `memory.graph.centrality` | Yes, with GDS | Derived: intelligence | `mcp_tools.py:270`; `graph/ports.py:59-65` |
| `memory.graph.link_prediction` | Yes, with GDS. Also feature-gated: "alpha, never written". | Derived: intelligence | `mcp_tools.py:271`; `neo4j_graph_intelligence.py:932-935` |
| `memory.graph.structural_embedding` | Yes, with GDS | Derived: intelligence | `mcp_tools.py:272`; `graph/ports.py:59-65` |
| `memory.graph.capabilities` | Reports reader health only | Derived: observability | `mcp_tools.py:286-290`, `:684` |
| The `/readyz` graph block and family | Reports reader health only | Derived: observability. Not gating while `required=false`. | `public_probe.py:118-125`; `runtime.py:214-240` |

The capability map lists the same eleven surfaces as MCP/SDK only (`src/l9_graphite_memory/contracts/capabilities.py:100-112`). No canonical agent-facing operation uses the graph reader. Those operations are `memory.write_agent`, `memory.write_governed`, `memory.ingest`, `memory.search`, `memory.hydrate`, the lifecycle tools and `memory.health` (`mcp_tools.py:670-684`).

## Qualification status

| Evidence | Status | Citation |
| --- | --- | --- |
| Offline and nightly live graph qualification (GI-080) | Exists for the suite. It is not production proof. | `docs/graph-intelligence/QUALIFICATION.md:14`, `:136-140`; ADR-093 amendment 2026-11-20 (`ADR-093…:270`) |
| G34-D live HTTP suite against the actual Graphiti MCP server and Neo4j/GDS substrate on C1 | Passed 7/7, run 47174054413. The receipts record this; this lane did not observe it. | `docs/receipts/l9-memory-release-3.4.2.md:54`; `…3.4.5.md:45` |
| What G34-D proves | Provider-integration coverage. It uses a SQLite canonical store and drives `OutboxWorker.run_once()` itself. | `docs/graph-intelligence/QUALIFICATION.md:214-221` |
| Production-composition receipt (G34-04/G34-08) for the deployed GRAPH-ON profile: PostgreSQL canonical, compiled manifest, supervised worker, confirmed episode, governed graph retrieval, restart, failure, isolation, lifecycle and GDS checks | **Not found in this repository.** Every 3.4.x receipt disclaims it. RP-004 is OPEN as accepted residual risk. Whether such a receipt exists elsewhere is **UNKNOWN**. | `docs/receipts/l9-memory-release-3.4.0.md:54`, `…3.4.1.md:63`, `…3.4.2.md:65`, `…3.4.3.md:60`, `…3.4.4.md:59`, `…3.4.5.md:57`; `docs/REMAINING_PRODUCTION_PROOF.md:45` |
| Service admission of the deployed 3.4.5 | Not admitted: "deployed but not service-admitted". | `docs/receipts/l9-memory-release-3.4.5.md:56` |
| Credential separation on Community edition | Not met as handed off. The binding doc requires a credential distinct from Graphiti's, and the handoff shares one. | `docs/graph-intelligence/NEO4J_BINDING.md:68-71`; memory#256 comment 2026-12-02 |
| Production schema fingerprint pinned | Not pinned in the profile. `L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT` is absent. | `.l9/deployment.yaml:53-68`; `QUALIFICATION.md` "Schema fingerprint" |

**The deployed GRAPH-ON profile has no qualification receipt.** It is deployed, and its graph block reports healthy, but it is not qualified as a derived implementation under MEM2.

## Verdict

**NECESSARY ONLY IF GRAPH-ON IS QUALIFIED**

The canonical agent-facing Memory needs no Neo4j credential. It neither reads nor requires one, and it keeps working without one (see Behaviour without the credential). The credential serves only the derived graph-intelligence reader. Under MEM2 that reader may take part only once it is separately justified and qualified, and for the deployed profile that qualification has not been shown.

## Options for the Memory owner, with consequences

None of these options copies, prints or provisions a credential. Every change to `.l9/deployment.yaml` is a protected profile change and the Memory owner's decision. Each option below is a choice for that owner.

1. **Hold the credential while GRAPH-ON stays unqualified. Keep the profile as is.**
   - With no reader credential, canonical memory and Graphiti projection delivery are unchanged.
   - The `/readyz` graph block reports `healthy: false`, readiness status becomes `PARTIAL`, and HTTP stays 200.
   - The eleven graph tools refuse or return unsupported hits.
   - The live probe currently shows the graph healthy. The mechanism that authenticates today is UNKNOWN, so this option first needs that mechanism identified. Otherwise "held" describes no actual state.
2. **Return to the graph-off rollback shape (`L9_MEMORY_GRAPH_BACKEND=none`)** that the carrier guard already admits (`PROFILE_DELTA_3.4.0_GRAPH_ON.md:11-19`).
   - The Memory server then has no Neo4j dependency at all, and the reader credential question disappears.
   - The graph tools refuse explicitly through `NullGraphIntelligence` (`adapters/factory.py:114-115`).
   - Whether the projection runtime and `GRAPHITI_MCP_URL` stay on is a separate decision: the Graphiti MCP server keeps its own credential.
   - Requires a protected profile change and a redeploy.
3. **Qualify GRAPH-ON first, then decide the reader credential under the Memory owner's authority.**
   - Produce the G34-04/G34-08 production-composition receipt and close RP-004.
   - Resolve the credential-separation conflict, which needs either Enterprise RBAC or a documented exception to `NEO4J_BINDING.md:68-71`.
   - Pin the production schema fingerprint.
   - Only after that is the reader credential a qualified need, and its provisioning belongs to the Memory owner's secret path, not to a cross-project copy.
   - Consequence: graph intelligence stays advisory-unqualified until the receipt exists.
4. **Mark the graph required (`L9_MEMORY_GRAPH_REQUIRED=true`).** Not compatible with MEM2 or with the profile's own decision (`PROFILE_DELTA…:45-58`). A Neo4j fault would then take canonical memory's readiness down (`runtime.py:316-332`). Listed only to rule it out.
