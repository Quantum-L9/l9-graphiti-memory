# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/graphiti_harness.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.5.0
#   updated: 2026-11-30

"""Harness for qualifying the stack against real Graphiti v0.30.2 (GI-080, ADR-093).

Everything is real: ``graphiti_core`` 0.30.2 — its ``add_episode`` pipeline,
LLM entity and relation extraction, node/edge resolution, embeddings,
reranking, persistence Cypher, indices, search and ``remove_episode`` —
writing into a real Neo4j 5.26 (+ GDS 2.13).

Model stack: a port, configured, never coded (ADR-093, amendment 2026-11-30).
Graphiti consumes three model roles, and each is bound only from the
environment (CI: repository variables), so changing provider is a variable
change, never a code change:

- ``llm``: endpoint ``L9_QUAL_LLM_BASE_URL``, credential name
  ``L9_QUAL_LLM_CREDENTIAL``, wire protocol ``L9_QUAL_LLM_PROTOCOL``, deep
  model ``MODEL_NAME``, small model ``SMALL_MODEL_NAME`` and optional
  ``L9_QUAL_REASONING_EFFORT`` (unset or empty: not sent; refused on
  ``chat_completions``, whose client cannot send it).
- ``embedder``: endpoint ``L9_QUAL_EMBEDDER_BASE_URL`` and credential name
  ``L9_QUAL_EMBEDDER_CREDENTIAL``; model and dimension are the ones this
  repository's projection manifest pins (``config/projections/facts-v8.yaml``),
  not a second copy of them.
- ``reranker``: endpoint ``L9_QUAL_RERANKER_BASE_URL``, credential name
  ``L9_QUAL_RERANKER_CREDENTIAL`` and model ``L9_QUAL_RERANKER_MODEL``.
  ``OpenAIRerankerClient`` ranks with chat-completion log-probabilities from a
  one-token answer, so it is its own role and may sit on another endpoint.

The wire protocol picks the graphiti-core client class, as data:
``responses`` is ``OpenAIClient`` (Responses API; uses the small model for
small prompts), ``chat_completions`` is ``OpenAIGenericClient`` (Chat
Completions; ``L9_QUAL_STRUCTURED_OUTPUT`` chooses ``json_schema`` or
``json_object``; graphiti-core 0.30.2 sends every prompt to the deep model).
No provider is named in this module and nothing has a default: a missing
value fails the run, and nothing falls back. Credentials are vault names in
Infisical. The value is bound in-process through ``KEY_PROVIDER``, or read
from the role's carrier ``L9_QUAL_<ROLE>_API_KEY`` (CI maps the named Actions
secret into it), or from the variable the name itself names. It is never
logged or persisted.

Real extraction is not deterministic, so the qualification asserts
properties (scoping, provenance, support, lifecycle), never exact graphs.

``GraphitiCoreTransport`` is test-only: it adapts ``graphiti_core.Graphiti``
to the ``MemoryTransport`` shape the production ``GraphitiProjection`` already
drives, exposing the official MCP tool names with the official server's
semantics — including that ``add_memory`` reports "queued" and swallows an
ingestion failure (ADR-091). It is a transport, not a model stand-in.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

import yaml
from graphiti_core import Graphiti
from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig
from graphiti_core.llm_client.config import LLMConfig
from graphiti_core.llm_client.openai_client import OpenAIClient
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
from graphiti_core.nodes import EpisodeType

MANIFEST = Path(__file__).resolve().parents[2] / "config" / "projections" / "facts-v8.yaml"

#: Wire protocol -> graphiti-core LLM client class. Keys name an API shape,
#: never a provider.
LLM_PROTOCOLS: dict[str, type[OpenAIClient | OpenAIGenericClient]] = {
    "responses": OpenAIClient,
    "chat_completions": OpenAIGenericClient,
}
STRUCTURED_OUTPUT_MODES = ("json_schema", "json_object")

#: In-process credential source for local runs: called with the vault name,
#: binds it without exporting it. CI leaves it unset and imports the env var.
KEY_PROVIDER: Callable[[str], str | None] | None = None


class QualificationCredentialMissing(RuntimeError):
    """Real qualification cannot run without the model credential."""


class QualificationConfigMissing(RuntimeError):
    """A model role is not configured; qualification never assumes one."""


def _env(name: str, env: Mapping[str, str]) -> str:
    return (env.get(name) or "").strip()


def _required(name: str, env: Mapping[str, str]) -> str:
    value = _env(name, env)
    if not value:
        raise QualificationConfigMissing(
            f"{name} is not set: every model role is configuration (repository "
            "variables in CI); qualification has no built-in model, endpoint or credential."
        )
    return value


@dataclass(frozen=True)
class Endpoint:
    """One OpenAI-compatible endpoint a role is served from."""

    role: str
    base_url: str
    credential: str


@dataclass(frozen=True)
class ModelConfig:
    """The three model roles of one qualification run, read from configuration."""

    llm: Endpoint
    protocol: str
    model: str
    small_model: str
    reasoning_effort: str | None
    structured_output: str | None
    embedder: Endpoint
    embedding_model: str
    embedding_dim: int
    reranker: Endpoint
    reranker_model: str


def _endpoint(role: str, env: Mapping[str, str]) -> Endpoint:
    prefix = f"L9_QUAL_{role.upper()}"
    return Endpoint(
        role=role,
        base_url=_required(f"{prefix}_BASE_URL", env),
        credential=_required(f"{prefix}_CREDENTIAL", env),
    )


def model_config(env: Mapping[str, str] | None = None) -> ModelConfig:
    """Resolve every role from ``env`` (default: the process environment)."""

    env = os.environ if env is None else env
    protocol = _required("L9_QUAL_LLM_PROTOCOL", env)
    if protocol not in LLM_PROTOCOLS:
        raise QualificationConfigMissing(
            f"L9_QUAL_LLM_PROTOCOL={protocol!r} is not one of {sorted(LLM_PROTOCOLS)}"
        )
    structured = _env("L9_QUAL_STRUCTURED_OUTPUT", env) or None
    if protocol == "chat_completions":
        structured = structured or _required("L9_QUAL_STRUCTURED_OUTPUT", env)
        if structured not in STRUCTURED_OUTPUT_MODES:
            raise QualificationConfigMissing(
                f"L9_QUAL_STRUCTURED_OUTPUT={structured!r} is not one of {STRUCTURED_OUTPUT_MODES}"
            )
    effort = _env("L9_QUAL_REASONING_EFFORT", env) or None
    if effort is not None and protocol != "responses":
        # graphiti-core 0.30.2's OpenAIGenericClient sends no effort field, so
        # accepting one would record a reasoning tier that never ran.
        raise QualificationConfigMissing(
            f"L9_QUAL_REASONING_EFFORT is set but L9_QUAL_LLM_PROTOCOL={protocol!r} cannot "
            "send it; unset it or use the responses protocol"
        )
    embedding_model, dimensions = manifest_embedding()
    return ModelConfig(
        llm=_endpoint("llm", env),
        protocol=protocol,
        model=_required("MODEL_NAME", env),
        small_model=_required("SMALL_MODEL_NAME", env),
        reasoning_effort=effort,
        structured_output=structured if protocol == "chat_completions" else None,
        embedder=_endpoint("embedder", env),
        embedding_model=embedding_model,
        embedding_dim=dimensions,
        reranker=_endpoint("reranker", env),
        reranker_model=_required("L9_QUAL_RERANKER_MODEL", env),
    )


def api_key(endpoint: Endpoint, env: Mapping[str, str] | None = None) -> str:
    """The credential value for ``endpoint``; never logged, never persisted."""

    env = os.environ if env is None else env
    value = (
        (KEY_PROVIDER(endpoint.credential) if KEY_PROVIDER is not None else None)
        or _env(f"L9_QUAL_{endpoint.role.upper()}_API_KEY", env)
        or _env(endpoint.credential, env)
    )
    if not value.strip():
        raise QualificationCredentialMissing(
            f"{endpoint.credential} is not bound for the {endpoint.role} role: bind it from "
            "Infisical (capability_bind) or import it from the CI secret. Qualification "
            "never falls back to a stand-in model."
        )
    return value.strip()


def manifest_embedding() -> tuple[str, int]:
    """(model, dimensions) of the provider-managed embedding the manifest pins."""

    embedding = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["spec"]["embedding"]
    model = str(embedding["model"]).split("@", 1)[0]
    return model, int(embedding["dimensions"])


def model_stack(config: ModelConfig | None = None) -> dict[str, Any]:
    """The model identities and endpoints a run used, for the qualification receipt."""

    config = config or model_config()
    return {
        "protocol": config.protocol,
        "llm_endpoint": config.llm.base_url,
        "llm_credential": config.llm.credential,
        "llm": config.model,
        "small_llm": config.small_model,
        # Requested, not proven sent: graphiti-core 0.30.2's OpenAIClient forwards
        # an effort only to model ids starting gpt-5, o1 or o3.
        "reasoning_effort_requested": config.reasoning_effort,
        "structured_output": config.structured_output,
        "embedder_endpoint": config.embedder.base_url,
        "embedder_credential": config.embedder.credential,
        "embedder": config.embedding_model,
        "embedding_dim": config.embedding_dim,
        "reranker_endpoint": config.reranker.base_url,
        "reranker_credential": config.reranker.credential,
        "reranker": config.reranker_model,
    }


def llm_client(config: ModelConfig, key: str) -> OpenAIClient | OpenAIGenericClient:
    llm_config = LLMConfig(
        api_key=key,
        model=config.model,
        small_model=config.small_model,
        base_url=config.llm.base_url,
    )
    client_class = LLM_PROTOCOLS[config.protocol]
    if client_class is OpenAIClient:
        return OpenAIClient(config=llm_config, reasoning=config.reasoning_effort)
    return OpenAIGenericClient(
        config=llm_config,
        structured_output_mode=cast(Any, config.structured_output),
    )


def real_clients(
    config: ModelConfig | None = None, env: Mapping[str, str] | None = None
) -> dict[str, Any]:
    config = config or model_config(env)
    return {
        "llm_client": llm_client(config, api_key(config.llm, env)),
        "embedder": OpenAIEmbedder(
            config=OpenAIEmbedderConfig(
                api_key=api_key(config.embedder, env),
                embedding_model=config.embedding_model,
                embedding_dim=config.embedding_dim,
                base_url=config.embedder.base_url,
            )
        ),
        "cross_encoder": OpenAIRerankerClient(
            config=LLMConfig(
                api_key=api_key(config.reranker, env),
                model=config.reranker_model,
                base_url=config.reranker.base_url,
            )
        ),
    }


class GraphitiCoreTransport:
    """Test-only ``MemoryTransport`` over ``graphiti_core`` (official tool names)."""

    name = "graphiti-core-qualification"

    def __init__(self, uri: str, user: str | None, password: str | None) -> None:
        self.loop = asyncio.new_event_loop()
        # add_memory calls whose background ingestion failed, as the official
        # MCP server logs and drops them after replying "queued".
        self.dropped: list[tuple[str, str]] = []
        self.graphiti = Graphiti(uri, user, password, **real_clients())
        self.run(self.graphiti.build_indices_and_constraints())

    def run(self, coroutine: Any) -> Any:
        return self.loop.run_until_complete(coroutine)

    def health(self) -> dict[str, Any]:
        return {"healthy": True, "graphiti": "0.30.2"}

    def list_tools(self) -> list[str]:
        return [
            "add_memory",
            "get_episodes",
            "search_memory_facts",
            "search_nodes",
            "delete_episode",
        ]

    def write(self, body: str, group_id: str, kind: str = "observation", **kwargs: Any) -> Any:
        name = str(kwargs.get("name") or "memory")
        try:
            self.run(
                self.graphiti.add_episode(
                    name=name,
                    episode_body=body,
                    source_description=str(kwargs.get("source_description") or "l9"),
                    reference_time=datetime.now(timezone.utc),
                    source=EpisodeType.json,
                    group_id=group_id,
                    uuid=kwargs.get("uuid"),
                )
            )
        except Exception as exc:  # noqa: BLE001 - mirrors the MCP queue worker
            self.dropped.append((name, type(exc).__name__))
        # The official add_memory reply names the episode and nothing else.
        return {"message": f"Episode '{name}' queued for processing in group '{group_id}'"}

    def search(self, query: str, group_id: str, limit: int = 10) -> list[dict[str, Any]]:
        raise AssertionError("GraphitiProjection uses strategy-specific tools")

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = arguments or {}
        if name == "delete_episode":
            self.run(self.graphiti.remove_episode(str(arguments["uuid"])))
            return {"message": "deleted"}
        group_ids = list(arguments.get("group_ids") or [])
        if name == "get_episodes":
            from graphiti_core.nodes import EpisodicNode

            episodes = self.run(
                EpisodicNode.get_by_group_ids(
                    self.graphiti.driver, group_ids, limit=int(arguments.get("max_episodes", 10))
                )
            )
            return {
                "episodes": [
                    {"uuid": e.uuid, "name": e.name, "group_id": e.group_id} for e in episodes
                ]
            }
        query = str(arguments.get("query", ""))
        if name == "search_memory_facts":
            edges = self.run(
                self.graphiti.search(
                    query, group_ids=group_ids, num_results=int(arguments.get("max_facts", 10))
                )
            )
            return {
                "facts": [
                    {
                        "uuid": e.uuid,
                        "fact": e.fact,
                        "episodes": list(e.episodes),
                        "group_id": e.group_id,
                    }
                    for e in edges
                ]
            }
        if name == "search_nodes":
            from graphiti_core.search.search_config_recipes import NODE_HYBRID_SEARCH_RRF

            results = self.run(
                self.graphiti.search_(query, config=NODE_HYBRID_SEARCH_RRF, group_ids=group_ids)
            )
            return {
                "nodes": [
                    {"uuid": n.uuid, "name": n.name, "summary": n.summary, "group_id": n.group_id}
                    for n in results.nodes
                ]
            }
        raise KeyError(name)

    def close(self) -> None:
        self.run(self.graphiti.close())
        self.loop.close()
