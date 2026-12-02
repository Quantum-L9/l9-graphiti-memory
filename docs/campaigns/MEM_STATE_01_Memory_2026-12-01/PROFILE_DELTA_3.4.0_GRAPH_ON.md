# Deployment profile delta — v3.4.0 GRAPH-ON (.l9/deployment.yaml)

Status: prepared, not applied. The profile change is protected (CTO is the
approver); its values are complete except for the substrate-sourced fields,
which cannot be guessed and arrive only in the forwarded Cursor handoff
(G34-02). This record is the exact delta the approver is asked to accept, so
the change lands once, at 3.4.0, with no follow-up profile edit.

## Why the profile must change

The committed candidate profile (`status: candidate`, header `version: 3.0.0`)
pins the graph off in four places: `L9_MEMORY_PROJECTION_BACKEND=none`,
`L9_MEMORY_PROJECTION_RUNTIME=legacy`, `L9_MEMORY_GRAPH_BACKEND=none`,
`L9_MEMORY_ACTIVE_BACKEND=none`. A v3.4.0 carrier with that environment boots
the graph-off carrier path, which is exactly what G34-01 forbids as a
graph-enabled success: the carrier guard admits it only as a deliberate
graph-off rollback shape. The environment must therefore select the manifest
runtime and the Neo4j graph backend, while leaving every non-graph pin alone
(`L9_MEMORY_ACTIVE_BACKEND` stays `none`, Zep stays absent).

## Exact environment delta

| Key | Current | v3.4.0 | Source |
| --- | --- | --- | --- |
| `L9_MEMORY_PROJECTION_BACKEND` | `none` | `none` (unchanged) | Manifest mode is mutually exclusive with the scalar backend; the carrier guard requires `none` here. |
| `L9_MEMORY_PROJECTION_RUNTIME` | `legacy` | `manifest` | Compiled manifest selected by the guard. |
| `L9_MEMORY_PROJECTION_MANIFEST` | absent | `/etc/l9-memory/projections/facts-v9.yaml` | Baked image path; `.dockerignore` allow-lists it; the guard requires it readable. |
| `L9_MEMORY_GRAPH_BACKEND` | `none` | `neo4j` | Enables the bounded graph reader. |
| `L9_MEMORY_GRAPH_NEO4J_URI` | absent | **handoff** | Cursor substrate endpoint (e.g. `neo4j://<service>:7687`), reachable on `l9-runtime`. |
| `L9_MEMORY_GRAPH_NEO4J_DATABASE` | absent | **handoff** | Database name from the handoff; the code default is `neo4j`. |
| `L9_MEMORY_GRAPH_NEO4J_USER` | absent | **handoff** | Non-secret writer/reader identity name only. |
| `GRAPHITI_MCP_URL` | absent | **Manus-provisioned** | `http://<graphiti-mcp-service>:8000` on `l9-runtime`; `HttpMcpTransport` appends `/mcp`. |
| `L9_MEMORY_ACTIVE_BACKEND` | `none` | `none` (unchanged) | Active memory remains out of scope. |

Secrets never enter the profile: `L9_MEMORY_GRAPH_NEO4J_PASSWORD` and
`GRAPHITI_MCP_TOKEN` (if the server requires one) stay in the rendered
`runtime.env` from Infisical, exactly as the PostgreSQL DSN does today.

The header becomes `status: candidate` with `version: 3.4.0` (it stays a
candidate until l9-deploy approves the release request); the comment block
that currently says "the only external system this release talks to is its
PostgreSQL store" must be rewritten to name the Neo4j substrate and the
Graphiti MCP server, or it would contradict the environment it documents.

## Deliberate non-changes

`L9_MEMORY_GRAPH_REQUIRED` stays unset (`false`). A Neo4j outage must not take
canonical PostgreSQL memory offline; instead `/readyz` publishes the `graph`
block (`enabled`, `healthy`, `required`, `ready`) whenever the reader exists,
and the release proof must show that block healthy on the live deploy
(G34-08). `readiness.full_capability` is **not** the graph indicator: it is
true only when all five families are selected and healthy (ADR-097), and this
release intentionally leaves active memory and awareness disabled, so it stays
false even when Graphiti and Neo4j work perfectly. Graph acceptance is
evidenced by the `graph` block, outbox lag/dead-letter and worker status, and
successful governed graph operations; `/readyz` HTTP 200 alone establishes
only canonical-store health. The manifest target keeps `required: false` for
the same reason: the app must start before the MCP server is reachable, and
the projection component reports its own state.

## The worker and the l9-deploy schema

l9-deploy schema v2 admits `services` entries only as `external` or `none`, so
the profile cannot declare a second compose service; the compose renderer
emits one `app` service whose command is the runtime command. The continuous
projection worker is therefore supervised **inside the carrier** (merged in
5d3208e): in manifest mode the entrypoint starts `l9-memory-worker --interval
${L9_MEMORY_WORKER_INTERVAL_SECONDS:-5}` beside the server and stops the
container if either exits, so the compose restart policy restarts both. This
is the minimal supported delta; it needs no l9-deploy change and no new
profile service. Graph-off keeps the plain server exec.

## Graphiti MCP server provisioning (Manus-owned)

The Graphiti MCP server (pinned image built from `getzep/graphiti` MCP server
`v0.30.2`, graphiti-core `0.30.2`) is Manus infrastructure on C1: it joins the
external `l9-runtime` network, binds the Neo4j database from the handoff, is
reachable only on that network (no public port), and is configured with the
qualified provider roles (DeepSeek `deepseek-v4-pro`/`deepseek-flash`,
`text-embedding-3-large` 3072 cosine, OpenAI reranker). Its container name and
exact URL are chosen when the substrate handoff names the network alias space;
the profile's `GRAPHITI_MCP_URL` is set from it, never guessed. Its lifecycle
is outside l9-deploy's compose project, so it must be provisioned before the
Memory release request and verified by the same G34-02/G34-04 proofs.

## Application order

1. CTO forwards the Cursor substrate handoff (versions/digests, GDS inventory,
   database identity, network name/alias, secret references, empty-state
   proof).
2. Manus provisions the Graphiti MCP server on `l9-runtime` and records its
   URL.
3. This profile delta is applied in one commit (values above), tests updated,
   PR merged with the full SHA.
4. G34-D live qualification runs against the actual server and substrate;
   release receipt admits the resulting commit; release is dispatched and the
   operator approves the `release` environment; the single C1 deploy follows
   the `production` approval.
