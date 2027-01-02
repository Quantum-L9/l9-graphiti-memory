<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/graph-intelligence/QUALIFICATION.md
layer: documentation
owner: memory-control-plane
status: active
version: 2.6.0
updated: 2026-12-01
/L9_META -->

# Graph Intelligence Live Qualification (GI-080)

Decision: ADR-091. Suite: `tests/qualification/test_graphiti_live_qualification.py`.

## Qualified stack

| Component | Version | Real or substituted |
|---|---|---|
| `graphiti-core` | 0.30.2 | real: `add_episode` pipeline, LLM extraction, node/edge resolution, persistence, indices, search, `remove_episode` |
| Neo4j | 5.26.31 Community | real |
| Neo4j GDS | 2.13.13 | real |
| `neo4j` Python driver | 6.3.1 | real |
| LLM | configured; default DeepSeek `deepseek-flash` (`MODEL_NAME`), small `deepseek-flash` (`SMALL_MODEL_NAME`) | real |
| Embedder | `qwen3-embedding-0.6b`, 1024 dims, run by the job itself (ADR-093, amendment 2026-12-24), read from the active projection manifest (`config/projections/facts-v9.yaml` since 3.4.0); endpoint configured (default OpenAI) | real |
| Cross-encoder | `OpenAIRerankerClient`; endpoint and model configured (default OpenAI `gpt-5.6-luna`) | real |
| MCP transport | `GraphitiCoreTransport` (test only) | substituted: calls `graphiti_core` in process using the official tool names, replies and swallowed-failure semantics |

The model stack is configuration, not code (ADR-093, amendment 2026-11-30).
The embedder is always the one the projection manifest pins. There are no
stand-in models.

The production code under test is unmodified: `GraphitiProjection`,
`OutboxWorker`, `MemoryService`, `SQLiteRecordStore`,
`Neo4jGraphIntelligence` and `GraphIntelligenceService`.

## Model port

`tests/qualification/graphiti_harness.py` names no provider, model, endpoint
or credential (`test_model_port_config.py` asserts this). Each of Graphiti's
three model roles is bound from the environment. The workflow fills models,
protocol and effort from repository variables. Credentials and hosts are not
configuration (ADR-093 amendment 2026-12-01): each role's secret is
named statically in the workflow, and its endpoint must be `https` on the exact
host allow-listed for that secret, or the run fails before any credential is
used. Moving a role to another provider is a reviewed workflow edit.

| Role | Repository variables → env | Fixed in the workflow | Default |
|---|---|---|---|
| LLM | `L9_QUAL_LLM_BASE_URL` (host must be `api.deepseek.com`), `L9_QUAL_LLM_PROTOCOL`, `L9_QUAL_MODEL_NAME` → `MODEL_NAME` (deep), `L9_QUAL_SMALL_MODEL_NAME` → `SMALL_MODEL_NAME` (small), optional `L9_QUAL_REASONING_EFFORT`, `L9_QUAL_STRUCTURED_OUTPUT` | `DEEPSEEK_API_KEY`, read from Infisical at run time | `https://api.deepseek.com`, `responses`, `deepseek-flash`, `deepseek-flash`, effort unset |
| Embedder | none; model and dimension from the manifest | address `http://127.0.0.1:8080/v1`, no credential | the container the job starts |
| Reranker | `L9_QUAL_RERANKER_BASE_URL` (host must be `api.openai.com`), `L9_QUAL_RERANKER_MODEL` | secret `OPENAI_API_KEY` | `https://api.openai.com/v1`, `gpt-5.6-luna` |

`L9_QUAL_LLM_PROTOCOL` picks the graphiti-core 0.30.2 client class. The
choice is data, not a provider branch:

| Protocol | Client | Behavior (read from the 0.30.2 source) |
|---|---|---|
| `responses` | `OpenAIClient` | `POST /responses` via `responses.parse` (JSON Schema structured output). It sends the small model on small prompts. It sends `reasoning.effort` only when the model id starts `gpt-5`, `o1` or `o3`. |
| `chat_completions` | `OpenAIGenericClient` | `POST /chat/completions` with `response_format` of `L9_QUAL_STRUCTURED_OUTPUT` (`json_schema` or `json_object`, required). It sends every prompt to `MODEL_NAME`. |

Example: a Chat-Completions-only provider (for example Mistral's
OpenAI-compatible API) is a workflow edit (the LLM role's secret name and host
allow-list), then the variables `L9_QUAL_LLM_BASE_URL`,
`L9_QUAL_LLM_PROTOCOL=chat_completions`, `L9_QUAL_STRUCTURED_OUTPUT` and the
two model ids.

Every value is explicit. The run's model-stack receipt records all of them
except credential values: the job summary and the
`graph-qualification-model-stack` artifact, written before the tests run.
`L9_QUAL_REASONING_EFFORT` is recorded as requested. graphiti-core 0.30.2
forwards it only on `responses`, and only for model ids starting `gpt-5`,
`o1` or `o3`. It is refused on `chat_completions`, whose client cannot send
it. A missing value fails the run, and nothing
falls back. A credential is a vault name. Its value is bound in-process
(`graphiti_harness.KEY_PROVIDER`), or read from the role's carrier
`L9_QUAL_<ROLE>_API_KEY` (CI puts the role's secret into it), or
from the variable the name itself names. It is never logged and never written
to a file.

### The LLM key

The run reads `DEEPSEEK_API_KEY` from Infisical when it needs it
(`tools/ci/run_with_vault_secret.py`), so renewing the key there is enough. No copy
in GitHub is involved. The job logs in with GitHub's own identity token as the
machine identity `l9-graphiti-memory-nightly`, set up once in Infisical:

| Setting | Value |
|---|---|
| Method | OIDC Auth; discovery URL and issuer `https://token.actions.githubusercontent.com` |
| Subject | `repo:Quantum-L9/l9-graphiti-memory:ref:refs/heads/main` |
| Audience | `https://github.com/Quantum-L9` |
| Token lifetime | 900 seconds |
| Access | project `l9-graphite-memory`; a role that may only describe and read the value of `DEEPSEEK_API_KEY`, environment `prod`, path `/` |

Its id goes into `L9_QUAL_INFISICAL_IDENTITY_ID` in the workflow. The id is not a
secret. While it is empty the run fails and says so. A login refused with HTTP 401 or
403 means the subject does not match: only runs on `main` are trusted.

### DeepSeek API facts the defaults rest on

Read from https://api-docs.deepseek.com on 2026-11-30:

| Fact | Source |
|---|---|
| Model ids: `deepseek-flash` (DeepSeek-V4.1-Flash-1017) and `deepseek-v4-pro` (DeepSeek-V4-Pro-0813). Legacy `deepseek-v4-flash` maps to Flash. | Models & Pricing (`/quick_start/pricing`) |
| OpenAI-format base URL: `https://api.deepseek.com`. The Anthropic format is at `/anthropic`. | Quick start (`/`) |
| Both models support thinking and non-thinking modes. Thinking is the default, at effort `high`. | Models & Pricing, Thinking Mode (`/guides/thinking_mode`) |
| Endpoints: `POST /chat/completions` and `POST /responses` (OpenAI Responses format, stateless; `text.format` takes `text`, `json_object` or `json_schema`; `reasoning.effort` takes `none`, `low`, `high` or `max`). | `/api/create-chat-completion`, `/api/create-response` |
| Chat Completions `response_format` takes only `text` or `json_object` (no `json_schema`). JSON mode requires "json" in the prompt. | `/api/create-chat-completion`, JSON Output (`/guides/json_mode`) |
| Chat Completions thinking control: `thinking: {type: enabled/disabled}` (extra body) or `reasoning_effort` (`none` disables thinking). Thinking mode ignores `temperature`, `presence_penalty` and `frequency_penalty`. | `/api/create-chat-completion`, `/guides/thinking_mode` |
| `logprobs` (bool) and `top_logprobs` (0 to 20) are request parameters. Neither page states whether they work in thinking mode. | `/api/create-chat-completion` |
| No embeddings API is documented. | Quick start, Models & Pricing |

The `responses` protocol is the default because it is the only one through
which graphiti-core 0.30.2 uses both roles: the deep model on full prompts and
the small model on small ones. On `chat_completions`, `OpenAIGenericClient`
never uses the small model. Because `OpenAIClient` sends no effort to a
`deepseek-*` id, both DeepSeek models run in their documented default
(thinking, `high`).

### Reranker role

`OpenAIRerankerClient.rank` calls `chat.completions.create` with
`max_tokens=1`, `logprobs=True`, `top_logprobs=2` and a fixed `logit_bias` of
OpenAI tokenizer ids. It sends no thinking or reasoning-effort field. On a
DeepSeek model whose default is thinking, a one-token budget is not shown to
yield a `True`/`False` content token with log-probabilities, and DeepSeek's
docs do not state logprobs support in thinking mode. The reranker therefore
stays on the previously settled endpoint and model until that is proven. It is
one variable change (`L9_QUAL_RERANKER_*`), not a code change.

## What passed (15 tests)

| Test | Proves |
|---|---|
| `test_projection_ingests_named_episodes_with_provider_uuids` | canonical write → outbox → real Graphiti episodes named `memory:<record_id>` in the tenant's GraphScopeKey group, with provider uuids and name locators; no tenant id in content |
| `test_graphiti_rejects_a_caller_supplied_episode_uuid` | the upstream defect ADR-091 routes around |
| `test_graphiti_extraction_builds_scoped_entities_and_edges` | real extraction keeps every entity and edge in one group; two tenants sharing a namespace get separate graphs; neither tenant's text leaks into the other's |
| `test_backend_health_qualifies_the_real_graphiti_schema` | schema, analytics and scope-conformance checks accept a real Graphiti database |
| `test_record_anchor_resolves_through_the_episode_name_and_binds_support` | record anchors resolve through `MENTIONS`; support rehydrates to the tenant's own records |
| `test_another_tenant_cannot_reach_the_graph_through_a_shared_namespace` | tenant B cannot reach tenant A's graph through A's record id; B's graph binds only B's record |
| `test_path_and_neighborhood_over_the_real_graph` | a bounded path Falcon → Ledger exists within 3 hops; depth-1 neighborhood reaches Payments |
| `test_gds_analytics_over_the_real_graph` (×3) | PageRank, Louvain and FastRP complete with canonical support and leave no `l9gi_` catalog graph |
| `test_fact_search_maps_episodes_back_to_canonical_records` | fact search maps episodes back to canonical records, per tenant |
| `test_entity_node_search_binds_canonical_support_on_real_graphiti` | `graph.search` entity hits bind to the tenant's records (ADR-093) |
| `test_supersession_and_verified_erasure_remove_real_episodes` | supersession withdraws, and verified erasure removes, the real episode; no edge still cites it |
| `test_graphiti_process_restart_recovers_and_keeps_the_projection` | a new Graphiti process keeps the projection and keeps projecting |
| `test_the_qualified_model_stack_is_the_configured_one` | receipt of the model stack, endpoints and protocol the run used |

Real extraction is not deterministic, so assertions are properties (scoping,
provenance, support, lifecycle), never exact graphs. The suite ran green three
consecutive times on Neo4j 5.26.31 + GDS 2.13.13.

CI runs it nightly and on dispatch (`.github/workflows/graph-qualification.yml`)
and fails on a skip. That hosted run excludes only the G34-D module
(`test_graphiti_mcp_http_live.py`, below): it needs the deployed server on C1's
private `l9-runtime` network, which a hosted runner cannot reach, so it runs on
C1 and its receipt is release evidence. The exclusion is not a waiver. The deterministic live suites, including Neo4j outage and
restart, run in the nightly lane of `ci.yml` (job `graph-live`): nightly when
`main` changed, and on dispatch (ADR-093 amendment 2026-11-20).

Local command (`graphiti-core` is the test-only `qualification` dependency
group, pinned and locked in `uv.lock`):

```bash
uv sync --frozen --no-install-project --no-build --extra dev --group qualification
PYTHONPATH=src:. L9_MEMORY_TEST_NEO4J_URI=bolt://127.0.0.1:7687 \
  L9_MEMORY_TEST_NEO4J_PASSWORD=... <the L9_QUAL_* / MODEL_NAME variables above> \
  .venv/bin/python -m pytest tests/qualification
```

Without `graphiti_core` or `L9_MEMORY_TEST_NEO4J_URI` the live suite skips
locally; CI fails on that skip. `test_model_port_config.py` needs no network
and no Neo4j: it builds the clients from two unrelated provider
configurations with the same code.

## G34-D live HTTP server qualification

`tests/qualification/test_graphiti_mcp_http_live.py` closes the gap between
the in-process suite above and the deployed seam. It runs `HttpMcpTransport`
against the actual pinned Graphiti MCP server over Streamable HTTP and proves:
the MCP handshake identity (`serverInfo.name` is the pinned
`Graphiti Agent Memory`; `serverInfo.version` is the MCP SDK version, `1.27.2`
in the pinned `mcp_server/uv.lock`, because the server constructs FastMCP
without a version — the handshake does **not** report graphiti-core); the
required tool surface; a canonical write delivered through the outbox and
**confirmed** in `get_episodes` (a queued acknowledgement alone is not
ingestion); tenant-group isolation, where a tenant with no episode in the
namespace must return an empty fact list; bounded fact search in the owning
group, where every returned fact must carry the requested `group_id`, non-empty
endpoints and episode support drawn from that group's confirmed episodes; and a
**positive** retrieval check (`test_graph_retrieval_returns_evidence_linked_facts`)
that refuses an empty result and requires at least one returned fact to cite the
provider episode named `memory:<record_id>` that carries the canonical record
under test — the scoped checks above accept an empty list because extraction is
not deterministic, this one fails rather than skips. The reusable
`assert_evidence_linked` helper has its own regression tests in
`tests/unit/test_g34d_fact_assertions.py`. The suite also proves tool errors
surfacing as errors; and, when `L9_QUAL_NEO4J_*` is set, that the embeddings
the server stores for a freshly confirmed episode (`name_embedding`,
`fact_embedding`) are all 1024-dimensional and any VECTOR index present is
1024/cosine, matching the manifest's `qwen3-embedding-0.6b` contract.
graphiti-core 0.30.2 on Neo4j creates no VECTOR index; it ranks with
`vector.similarity.cosine` over those stored properties.

The graphiti-core identity (`0.30.2`) is proven separately, because no MCP tool
exposes it: record the server image digest and the content of
`/app/mcp/.graphiti-core-version` (written by the pinned Dockerfile) in the
qualification receipt, next to the handshake identity above.

Run it on C1 against the Manus-provisioned server and the fresh substrate:

```bash
L9_QUAL_GRAPHITI_MCP_URL=http://l9-graphiti-mcp:8000 \
L9_QUAL_GRAPHITI_MCP_TOKEN=... \
L9_QUAL_MCP_SDK_VERSION=1.27.2 \
L9_QUAL_NEO4J_URI=neo4j://... L9_QUAL_NEO4J_USER=... L9_QUAL_NEO4J_PASSWORD=... \
PYTHONPATH=src pytest tests/qualification/test_graphiti_mcp_http_live.py -q
```

Process restart and hard provider failure need control of the server process
and its egress, so they are executed as a C1 procedure rather than inside the
test: stop the server, confirm the client reports it unavailable and the
circuit opens (no silent success); restart it, confirm a new session is
established, the previously confirmed episode is still listed, and a new
write is delivered; then break the provider path and confirm the episode is
not falsely confirmed. Record the run's receipt with the release evidence.
The substrate is synthetic and fresh: the suite writes only unique
namespace-scoped records and retires each one, so it never touches legacy
graph data.

The suite uses a SQLite canonical store and drives `OutboxWorker.run_once()`
itself, for determinism. That is provider-integration coverage, not proof of
the production composition. The C1 acceptance must additionally exercise the
real carrier: a canonical write in PostgreSQL, the compiled manifest, the
supervised continuous worker in the release container, a confirmed Graphiti
episode, and governed graph retrieval, followed by the restart, failure,
isolation, lifecycle and GDS checks. A receipt from that composition, not
this suite alone, is the G34-04/G34-08 evidence.

## What this does not qualify

- **Extraction quality at scale.** The fixture corpus is a few short
  episodes; entity resolution and deduplication over a production corpus are
  not measured.
- **The official MCP server process in this environment.** Its tool bodies
  were read and the in-process harness reproduces their replies; the actual
  HTTP server is exercised by the G34-D suite above once the substrate
  handoff arrives. `test_graphiti_http_projection_loop.py` covers the wire
  dialect.
- **Enterprise RBAC.** The least-privilege reader grants in `NEO4J_BINDING.md`
  need Enterprise edition; the local server is Community.
- **Scale.** Fixture graphs are small. `gds_max_nodes`, the traversal budgets
  and `episode_lookup_limit` are tuned during cutover
  ([CUTOVER_RUNBOOK.md](CUTOVER_RUNBOOK.md)), against the real graph.

## Schema fingerprint

The qualification database reported
`134a8b34789d32e7c6b75fe0cd6329b945fabaa830cab1f52bb6be23172df03e`. The
fingerprint covers database-wide labels, relationship types and the relied-on
property keys, so it depends on everything stored in that database. Record
your own production value in `graph_expected_schema_fingerprint` rather than
reusing this one.
