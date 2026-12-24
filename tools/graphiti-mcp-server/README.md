<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: tools/graphiti-mcp-server/README.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.1
updated: 2026-12-03
/L9_META -->

# Graphiti MCP server for C1 (`l9-graphiti-mcp`)

The GRAPH-ON profile (`.l9/deployment.yaml`) sends projections to
`http://l9-graphiti-mcp:8000` on C1's private `l9-runtime` network. This
directory defines that server: the official `getzep/graphiti` `mcp_server` at
tag `v0.30.2` (commit `eaa4128681bc53487138a4bbc22d58336ebe70d2`) with
graphiti-core `0.30.2` and `mcp` `1.27.2`, plus one reviewed patch.

## Why a patch (CTO decision, 2026-12-03)

The unmodified server cannot serve the qualified model stack recorded by the
graph-qualification receipt (`docs/graph-intelligence/QUALIFICATION.md`), and
cannot be called from another container:

| | Upstream v0.30.2 | Patch |
|---|---|---|
| B1 LLM | Any non-OpenAI URL (DeepSeek) gets the Chat Completions client; the small model is forced equal to the deep model (`src/services/factories.py`) | `llm.protocol: responses` selects `OpenAIClient`, as the qualified harness does; `llm.small_model` is honoured (`deepseek-flash`) |
| B2 reranker | No reranker setting; the reranker is built from the LLM provider (DeepSeek key and URL, model `gpt-4.1-nano`) | An explicit `reranker:` block (`gpt-5.6-luna` on api.openai.com); without it the upstream path is unchanged |
| B3 HTTP | `FastMCP` is built with its default `127.0.0.1` host, which enables DNS-rebinding protection for loopback only, so `Host: l9-graphiti-mcp:8000` gets HTTP 421 | Loopback plus the hosts in `MCP_ALLOWED_HOSTS`; protection stays on and any other host is still 421 |

The patch also pins `mcp==1.27.2` so the image's relock cannot drift the
handshake identity. The latest upstream server (`mcp-v1.1.5`) moved to
graphiti-core 0.32 and `mcp` 2 and still has B1 and B2, so it is not a
compatible successor.

Behaviour verified before publication with graphiti-core 0.30.2 and mcp
1.27.2: `OpenAIClient` with `deepseek-v4-pro` / `deepseek-flash` on
`https://api.deepseek.com`; `OpenAIRerankerClient` with `gpt-5.6-luna`; MCP
`initialize` with `Host: l9-graphiti-mcp:8000` answers 200 and a foreign Host
answers 421; `config.yaml` loads through the server's own settings.

## Security boundary

The server has no authentication (upstream design). Its destructive tools
(`clear_graph`, `delete_*`) are reachable by anything on `l9-runtime`, so the
boundary is network isolation: no published port, only trusted containers on
that network. `GRAPHITI_MCP_TOKEN` is not enforced by this server and is left
unset.

Neo4j Community has no role-based access control, so Graphiti (writer) and
Memory (reader) share the substrate's single identity. Memory's read boundary
is application-level only: a fixed set of reviewed read queries and read-mode
sessions. It does not stop a holder of the password from writing.

## Files

- `l9-graphiti-mcp-v0.30.2.patch`: the patch, stored without trailing whitespace so
  the repository's whitespace hooks leave it intact (`git apply` treats an empty
  line as empty context; the applied tree is identical). Its sha256 is pinned in
  `build.sh`.
- `build.sh`: verifies the upstream commit and the patch hash, builds
  `docker/Dockerfile.standalone` with graphiti-core 0.30.2, and checks the
  image's graphiti-core and mcp versions.
- `config.yaml`: the server configuration; secrets only as `${VAR}`.
- Build: `c1-graph-ops.yml` `build-graphiti-mcp`. A GitHub-hosted job prepares and
  verifies the patched build context; C1 builds it with docker. Nothing is pushed
  to a registry: Core's container-release is the only OCI publisher here.
- Not on C1 since the server was rebuilt on 2026-12-23: this repository has no
  runner there any more (RUNBOOK.md, "The graph after the rebuild"). It was run by
  `.github/workflows/c1-graph-ops.yml` (`provision-graphiti-mcp`,
  `verify-graphiti-mcp`, `g34d-live`, restart controls).
