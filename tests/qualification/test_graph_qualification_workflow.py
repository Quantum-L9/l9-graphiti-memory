# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/qualification/test_graph_qualification_workflow.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.1.0
#   updated: 2026-12-30

"""The qualification workflow cannot route a credential by configuration.

ADR-093 amendment 2026-12-01 (auditor finding F1 on #192). Repository
variables choose models and protocol, never credentials or hosts:

- each role's secret is named statically, and nothing indexes
  ``secrets[...]`` by an expression;
- the LLM role's key is read from Infisical in that step, never from an Actions
  secret, which goes stale when the key is renewed (amendment 2026-12-30);
- credentials are present only in the step that runs qualification;
- each role's endpoint must be https on an exact host allow-listed for the
  secret that role carries, or the run fails before any credential is used.

The endpoint check is executed here, from the workflow's own text, against
both the defaults and every refused shape.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "graph-qualification.yml"
MANIFEST = ROOT / "config" / "projections" / "facts-v9.yaml"

#: Role that holds a credential -> (endpoint variable, credential-name variable, key carrier, secret).
ROLES = {
    "llm": (
        "L9_QUAL_LLM_BASE_URL",
        "L9_QUAL_LLM_CREDENTIAL",
        "L9_QUAL_LLM_API_KEY",
        "DEEPSEEK_API_KEY",
    ),
    "reranker": (
        "L9_QUAL_RERANKER_BASE_URL",
        "L9_QUAL_RERANKER_CREDENTIAL",
        "L9_QUAL_RERANKER_API_KEY",
        "OPENAI_API_KEY",
    ),
}
SECRET_REFERENCE = re.compile(r"\$\{\{\s*secrets\b(?P<rest>[^}]*)\}\}")
DEFAULT_IN_EXPRESSION = re.compile(r"\|\|\s*'(?P<default>[^']*)'\s*\}\}")


@pytest.fixture(scope="module")
def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def job(text: str) -> dict[str, Any]:
    return yaml.safe_load(text)["jobs"]["qualification"]


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [step for step in job["steps"] if step.get("name") == name]
    assert len(matches) == 1, f"exactly one step named {name!r}"
    return matches[0]


def _check_script(job: dict[str, Any]) -> str:
    run = _step(job, "Check model endpoints")["run"]
    body = re.search(r"<<'PY'\n(?P<body>.*)\nPY", run, re.DOTALL)
    assert body, "the endpoint check is an inline Python program"
    return body.group("body")


def _run_check(job: dict[str, Any], endpoints: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("L9_QUAL_")}
    env.update(endpoints)
    return subprocess.run(
        [sys.executable, "-c", _check_script(job)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _default_endpoints(job: dict[str, Any]) -> dict[str, str]:
    defaults = {}
    for endpoint_var, *_ in ROLES.values():
        match = DEFAULT_IN_EXPRESSION.search(job["env"][endpoint_var])
        assert match, f"{endpoint_var} declares a default"
        defaults[endpoint_var] = match.group("default")
    return defaults


# --- credentials are named statically ------------------------------------------


def test_no_secret_is_selected_by_an_expression(text: str) -> None:
    assert "secrets[" not in text
    for reference in SECRET_REFERENCE.finditer(text):
        assert re.fullmatch(r"\.[A-Z][A-Z0-9_]*\s*", reference.group("rest")), reference.group(0)


def test_each_role_carries_its_static_secret_only_in_the_qualification_step(
    job: dict[str, Any],
) -> None:
    step_env = _step(job, "Run real-model qualification")["env"]
    for role, (_endpoint, credential_var, carrier, secret) in ROLES.items():
        if role == "llm":
            assert carrier not in step_env
        else:
            assert step_env[carrier] == f"${{{{ secrets.{secret} }}}}"
        # The receipt's credential name is the same literal, not a variable.
        assert job["env"][credential_var] == secret
        assert carrier not in job["env"]
    for step in job["steps"]:
        if step.get("name") == "Run real-model qualification":
            continue
        assert "secrets." not in yaml.safe_dump(step), step.get("name")
    assert "secrets." not in yaml.safe_dump(job["env"])


def test_the_llm_key_is_read_from_infisical_by_the_job_itself(
    text: str, job: dict[str, Any]
) -> None:
    run = _step(job, "Run real-model qualification")["run"]
    command = " ".join(run.replace("\\\n", " ").split())
    assert (
        "python3 tools/ci/run_with_vault_secret.py --secret DEEPSEEK_API_KEY"
        " --into L9_QUAL_LLM_API_KEY --project l9-graphite-memory-4b-bv --environment prod"
        " -- .venv/bin/python -m pytest"
    ) in command
    assert "secrets.DEEPSEEK_API_KEY" not in text
    # Only this job may ask GitHub for an identity token, and it may ask for nothing else.
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    assert yaml.safe_load(text)["permissions"] == {"contents": "read"}
    # Literal text, so no repository variable can name another identity.
    assert "${{" not in job["env"]["L9_QUAL_INFISICAL_IDENTITY_ID"]


def test_the_embedder_runs_in_the_job_and_holds_no_credential(job: dict[str, Any]) -> None:
    """ADR-093 amendment 2026-12-24: the model of the manifest, served by the job itself."""

    assert job["env"]["L9_QUAL_EMBEDDER_BASE_URL"] == "http://127.0.0.1:8080/v1"
    assert job["env"]["L9_QUAL_EMBEDDER_CREDENTIAL"] == "NONE"
    assert _step(job, "Run real-model qualification")["env"]["L9_QUAL_EMBEDDER_API_KEY"] == "none"
    service = job["services"]["embeddings"]
    assert re.fullmatch(r"ghcr\.io/ggml-org/llama\.cpp@sha256:[0-9a-f]{64}", service["image"])
    assert service["ports"] == ["127.0.0.1:8080:8080"]
    served = service["env"]["LLAMA_ARG_MODEL_URL"]
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["spec"]["embedding"]
    model, revision = manifest["model"].split("@")
    assert f"/resolve/{revision}/" in served
    assert model in served.lower()


def test_the_endpoint_check_runs_before_any_credential(job: dict[str, Any]) -> None:
    names = [step.get("name") for step in job["steps"]]
    assert names.index("Check model endpoints") < names.index("Run real-model qualification")
    assert "env" not in _step(job, "Check model endpoints")


# --- endpoints are allow-listed per role and fail closed ------------------------


def test_the_default_endpoints_pass(job: dict[str, Any]) -> None:
    completed = _run_check(job, _default_endpoints(job))
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("L9_QUAL_LLM_BASE_URL", "http://api.deepseek.com"),
        ("L9_QUAL_LLM_BASE_URL", "https://api.deepseek.com.attacker.invalid"),
        ("L9_QUAL_LLM_BASE_URL", "https://deepseek.attacker.invalid"),
        ("L9_QUAL_LLM_BASE_URL", "https://api.openai.com/v1"),
        ("L9_QUAL_LLM_BASE_URL", "https://api.deepseek.com:8443"),
        ("L9_QUAL_LLM_BASE_URL", "https://user@api.deepseek.com"),
        ("L9_QUAL_LLM_BASE_URL", "https://api.deepseek.com/?next=elsewhere"),
        ("L9_QUAL_LLM_BASE_URL", ""),
        ("L9_QUAL_RERANKER_BASE_URL", "https://openai.attacker.invalid/v1"),
        ("L9_QUAL_RERANKER_BASE_URL", "https://api.deepseek.com"),
        ("L9_QUAL_RERANKER_BASE_URL", "not a url"),
    ],
)
def test_an_endpoint_off_its_role_allow_list_fails_closed(
    job: dict[str, Any], variable: str, value: str
) -> None:
    endpoints = _default_endpoints(job)
    endpoints[variable] = value
    completed = _run_check(job, endpoints)
    assert completed.returncode != 0
    assert variable in completed.stderr
    assert "model endpoint check failed" in completed.stderr


def test_a_missing_endpoint_fails_closed(job: dict[str, Any]) -> None:
    endpoints = _default_endpoints(job)
    del endpoints["L9_QUAL_RERANKER_BASE_URL"]
    completed = _run_check(job, endpoints)
    assert completed.returncode != 0
    assert "L9_QUAL_RERANKER_BASE_URL" in completed.stderr
