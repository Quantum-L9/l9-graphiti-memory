# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/test_model_port_config.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.5.0
#   updated: 2026-11-30

"""The qualification model stack is a port: provider is configuration (ADR-093).

No network: clients are built, never called. Two unrelated provider
configurations go through the same unmodified code, and the harness source
names no provider, model, endpoint or credential.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("graphiti_core", reason="the model port builds graphiti-core 0.30.2 clients")

from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
from graphiti_core.embedder.openai import OpenAIEmbedder
from graphiti_core.llm_client.openai_client import OpenAIClient
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient

from tests.qualification import graphiti_harness as harness

HARNESS = Path(harness.__file__)

#: A Responses-protocol endpoint with a deep and a small model, and the
#: embedder and reranker on a second endpoint.
RESPONSES_PROVIDER = {
    "L9_QUAL_LLM_BASE_URL": "https://llm-one.example/v1",
    "L9_QUAL_LLM_CREDENTIAL": "PROVIDER_ONE_KEY",
    "L9_QUAL_LLM_PROTOCOL": "responses",
    "MODEL_NAME": "one-deep",
    "SMALL_MODEL_NAME": "one-small",
    "L9_QUAL_EMBEDDER_BASE_URL": "https://embed.example/v1",
    "L9_QUAL_EMBEDDER_CREDENTIAL": "EMBED_KEY",
    "L9_QUAL_RERANKER_BASE_URL": "https://embed.example/v1",
    "L9_QUAL_RERANKER_CREDENTIAL": "EMBED_KEY",
    "L9_QUAL_RERANKER_MODEL": "embed-ranker",
    "PROVIDER_ONE_KEY": "k-one",
    "EMBED_KEY": "k-embed",
}

#: A Chat-Completions-only endpoint (e.g. a Mistral-shaped API), all roles
#: but the embedder on it.
CHAT_PROVIDER = {
    "L9_QUAL_LLM_BASE_URL": "https://llm-two.example/v1",
    "L9_QUAL_LLM_CREDENTIAL": "PROVIDER_TWO_KEY",
    "L9_QUAL_LLM_PROTOCOL": "chat_completions",
    "L9_QUAL_STRUCTURED_OUTPUT": "json_object",
    "MODEL_NAME": "two-large",
    "SMALL_MODEL_NAME": "two-small",
    "L9_QUAL_EMBEDDER_BASE_URL": "https://embed.example/v1",
    "L9_QUAL_EMBEDDER_CREDENTIAL": "EMBED_KEY",
    "L9_QUAL_RERANKER_BASE_URL": "https://llm-two.example/v1",
    "L9_QUAL_RERANKER_CREDENTIAL": "PROVIDER_TWO_KEY",
    "L9_QUAL_RERANKER_MODEL": "two-small",
    "PROVIDER_TWO_KEY": "k-two",
    "EMBED_KEY": "k-embed",
}


def _base(client) -> str:
    return str(client.client.base_url).rstrip("/")


def test_a_responses_provider_is_configuration_only() -> None:
    clients = harness.real_clients(env=RESPONSES_PROVIDER)

    llm = clients["llm_client"]
    assert type(llm) is OpenAIClient
    assert (llm.model, llm.small_model) == ("one-deep", "one-small")
    assert _base(llm) == "https://llm-one.example/v1"
    assert llm.client.api_key == "k-one"
    assert llm.reasoning is None  # unset effort is not sent

    embedder = clients["embedder"]
    assert isinstance(embedder, OpenAIEmbedder)
    assert _base(embedder) == "https://embed.example/v1"
    assert embedder.config.embedding_model == "text-embedding-3-large"
    assert embedder.config.embedding_dim == 3072

    reranker = clients["cross_encoder"]
    assert isinstance(reranker, OpenAIRerankerClient)
    assert reranker.config.model == "embed-ranker"
    assert _base(reranker) == "https://embed.example/v1"
    assert reranker.client.api_key == "k-embed"


def test_a_chat_completions_provider_is_configuration_only() -> None:
    clients = harness.real_clients(env=CHAT_PROVIDER)

    llm = clients["llm_client"]
    assert type(llm) is OpenAIGenericClient
    assert llm.model == "two-large"
    assert llm.structured_output_mode == "json_object"
    assert _base(llm) == "https://llm-two.example/v1"
    assert llm.client.api_key == "k-two"
    assert clients["cross_encoder"].config.model == "two-small"
    assert _base(clients["cross_encoder"]) == "https://llm-two.example/v1"


def test_the_receipt_names_what_was_configured() -> None:
    stack = harness.model_stack(harness.model_config(RESPONSES_PROVIDER))
    assert stack["llm"] == "one-deep" and stack["small_llm"] == "one-small"
    assert stack["llm_endpoint"] == "https://llm-one.example/v1"
    assert stack["llm_credential"] == "PROVIDER_ONE_KEY"
    assert stack["reranker"] == "embed-ranker"
    assert "k-one" not in repr(stack) and "k-embed" not in repr(stack)


def test_an_in_process_key_provider_wins_and_the_role_carrier_is_read() -> None:
    env = {k: v for k, v in RESPONSES_PROVIDER.items() if not k.endswith("_KEY")}
    env["L9_QUAL_LLM_API_KEY"] = "k-carrier"
    env["L9_QUAL_EMBEDDER_API_KEY"] = "k-carrier-embed"
    env["L9_QUAL_RERANKER_API_KEY"] = "k-carrier-embed"
    config = harness.model_config(env)
    assert harness.api_key(config.llm, env) == "k-carrier"
    harness.KEY_PROVIDER = lambda name: f"vault:{name}"
    try:
        assert harness.api_key(config.llm, env) == "vault:PROVIDER_ONE_KEY"
    finally:
        harness.KEY_PROVIDER = None


@pytest.mark.parametrize(
    "missing",
    [
        "L9_QUAL_LLM_BASE_URL",
        "L9_QUAL_LLM_CREDENTIAL",
        "L9_QUAL_LLM_PROTOCOL",
        "MODEL_NAME",
        "SMALL_MODEL_NAME",
        "L9_QUAL_EMBEDDER_BASE_URL",
        "L9_QUAL_EMBEDDER_CREDENTIAL",
        "L9_QUAL_RERANKER_BASE_URL",
        "L9_QUAL_RERANKER_CREDENTIAL",
        "L9_QUAL_RERANKER_MODEL",
    ],
)
def test_an_unconfigured_role_fails_rather_than_defaulting(missing: str) -> None:
    env = dict(RESPONSES_PROVIDER)
    env.pop(missing)
    with pytest.raises(harness.QualificationConfigMissing, match=missing):
        harness.model_config(env)


def test_chat_completions_requires_an_explicit_structured_output_mode() -> None:
    env = dict(CHAT_PROVIDER)
    env.pop("L9_QUAL_STRUCTURED_OUTPUT")
    with pytest.raises(harness.QualificationConfigMissing, match="L9_QUAL_STRUCTURED_OUTPUT"):
        harness.model_config(env)


def test_an_effort_the_protocol_cannot_send_is_refused() -> None:
    env = dict(CHAT_PROVIDER, L9_QUAL_REASONING_EFFORT="low")
    with pytest.raises(harness.QualificationConfigMissing, match="L9_QUAL_REASONING_EFFORT"):
        harness.model_config(env)


def test_a_responses_effort_is_passed_to_the_client() -> None:
    env = dict(RESPONSES_PROVIDER, L9_QUAL_REASONING_EFFORT="low")
    assert harness.real_clients(env=env)["llm_client"].reasoning == "low"
    assert harness.model_stack(harness.model_config(env))["reasoning_effort_requested"] == "low"


def test_an_unknown_protocol_is_refused() -> None:
    env = dict(RESPONSES_PROVIDER, L9_QUAL_LLM_PROTOCOL="grpc")
    with pytest.raises(harness.QualificationConfigMissing, match="grpc"):
        harness.model_config(env)


def test_an_unbound_credential_fails_and_never_falls_back() -> None:
    env = {k: v for k, v in RESPONSES_PROVIDER.items() if k != "PROVIDER_ONE_KEY"}
    with pytest.raises(harness.QualificationCredentialMissing, match="PROVIDER_ONE_KEY"):
        harness.real_clients(env=env)


def test_the_harness_names_no_provider_model_endpoint_or_credential() -> None:
    """Switching provider must never need an edit here: nothing is hard-coded."""

    code = "\n".join(
        line
        for line in HARNESS.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    for forbidden in (
        r"https?://",
        r"\bgpt-",
        r"deepseek",
        r"mistral",
        r"openrouter",
        r"anthropic",
        r"OPENAI_API_KEY",
        r"DEEPSEEK_API_KEY",
        r"api\.openai\.com",
    ):
        assert not re.search(forbidden, code, re.IGNORECASE), forbidden
    assert set(harness.LLM_PROTOCOLS) == {"responses", "chat_completions"}
