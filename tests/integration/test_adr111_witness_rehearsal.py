# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/integration/test_adr111_witness_rehearsal.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-15

"""REHEARSAL of the ADR-111 witness (lane ADR111-HARNESS). Not a hosted proof.

Every call in ``tools/assurance/adr111_witness.py``'s plan is made through the
real FastAPI application under uvicorn, on a loopback socket, with OAuth tokens
from the fake issuer. The server's operator configuration is the one ADR-111
intends: two agent principals and one hook principal, each granted
``quantum-l9`` and nothing else. The evidence is filed exactly as the hosted
operator would file it, with ``mode: rehearsal``, and the kit's own
``validate`` must PASS it. The kit must FAIL the same evidence when it is
presented as ``hosted``, and when a step is missing.

The hosted run is the operator's: the same plan, made through real connectors
after the ADR-111 grants are saved and the service is redeployed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi", reason="HTTP transport requires the [server] extra")
pytest.importorskip("uvicorn", reason="HTTP transport requires the [server] extra")
pytest.importorskip("jwt", reason="OAuth validation requires the [server] extra")
httpx2 = pytest.importorskip("httpx2", reason="the HTTP proof needs an HTTP client")

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz import oauth
from l9_graphite_memory.authz.hook_principal import HOOK_PRINCIPALS_ENV
from l9_graphite_memory.authz.oauth import OAUTH_ACTORS_ENV, OAUTH_GRANTS_ENV
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.runtime import MemoryRuntime
from l9_graphite_memory.server import create_http_app
from l9_graphite_memory.services import MemoryService
from tests.integration.remote_mcp_harness import (
    ALLOWED_ORIGIN,
    mcp_headers,
    serve,
    tool,
    tool_payload,
)
from tests.oauth_fakes import CLIENT_ID, ISSUER, FakeIssuer
from tools.assurance import adr111_witness as kit

RUN_ID = "rehearsal-0001"
NONCE = "0123456789abcdef01234567"

PRINCIPAL_1_SUBJECT = "user|adr111-principal-1"
PRINCIPAL_2_SUBJECT = "user|adr111-principal-2"
CLAUDE_CLIENT = CLIENT_ID
CURSOR_CLIENT = "cursor-public-client-for-adr111"
HOOK_CLIENT = "l9-memory-hooks-client-for-adr111"

#: The ADR-111 grant shape: the organization namespace only, for every principal.
GRANTS = {
    PRINCIPAL_1_SUBJECT: {
        "read_namespaces": [kit.ORG_NAMESPACE],
        "write_namespaces": [kit.ORG_NAMESPACE],
    },
    PRINCIPAL_2_SUBJECT: {
        "read_namespaces": [kit.ORG_NAMESPACE],
        "write_namespaces": [kit.ORG_NAMESPACE],
    },
}
ACTORS = {
    PRINCIPAL_1_SUBJECT: {
        CLAUDE_CLIENT: {
            "actor_ref": "l9.actor-registry/global@1#claude-code",
            "surface_ref": "l9.surface-registry/global@1#claude-code-web",
        }
    },
    PRINCIPAL_2_SUBJECT: {
        CURSOR_CLIENT: {
            "actor_ref": "l9.actor-registry/global@1#cursor",
            "surface_ref": "l9.surface-registry/global@1#cursor-ide",
        }
    },
}
HOOK_PRINCIPALS = {
    HOOK_CLIENT: {
        "surface": "claude-code",
        "operations": ["write", "health", "capabilities", "conflicts", "hydrate", "search"],
        "record_classes": ["observation"],
        "max_records": 1,
        "max_bytes": 65536,
        "provenance_required": True,
        "read_namespaces": [kit.ORG_NAMESPACE],
        "write_namespaces": [kit.ORG_NAMESPACE],
    }
}

CALLERS = {
    kit.PRINCIPAL_1: "claude-code",
    kit.PRINCIPAL_2: "cursor",
    kit.HOOK: f"hook:{HOOK_CLIENT}",
}


def _settings() -> MemorySettings:
    return MemorySettings(
        http_auth_required=True,
        http_auth_mode="oauth",
        http_oauth_issuer=ISSUER,
        http_allowed_origins=(ALLOWED_ORIGIN,),
        local_tenant_id="l9",
        local_organization_id=kit.ORG_NAMESPACE,
        local_workspace_id="l9-workspace",
    )


@pytest.fixture
def issuer(monkeypatch: pytest.MonkeyPatch) -> FakeIssuer:
    fake = FakeIssuer()
    monkeypatch.setattr(oauth, "https_get", fake.fetch)
    monkeypatch.setenv(OAUTH_GRANTS_ENV, json.dumps(GRANTS))
    monkeypatch.setenv(OAUTH_ACTORS_ENV, json.dumps(ACTORS))
    monkeypatch.setenv(HOOK_PRINCIPALS_ENV, json.dumps(HOOK_PRINCIPALS))
    return fake


@pytest.fixture
def http(issuer: FakeIssuer) -> Iterator[Any]:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    runtime = MemoryRuntime(settings=_settings(), service=service)
    try:
        with (
            serve(create_http_app(runtime)) as url,
            httpx2.Client(base_url=url, timeout=10) as client,
        ):
            yield client
    finally:
        runtime.close()


def _token(issuer: FakeIssuer, principal: str) -> str:
    if principal == kit.PRINCIPAL_1:
        return issuer.access_token(sub=PRINCIPAL_1_SUBJECT, azp=CLAUDE_CLIENT)
    if principal == kit.PRINCIPAL_2:
        return issuer.access_token(sub=PRINCIPAL_2_SUBJECT, azp=CURSOR_CLIENT)
    return issuer.access_token(
        gty="client-credentials", sub=f"{HOOK_CLIENT}@clients", azp=HOOK_CLIENT
    )


def _call(http: Any, token: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    headers = mcp_headers()
    headers["Authorization"] = f"Bearer {token}"
    response = http.post("/mcp", content=json.dumps(tool(name, arguments)), headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    if "error" in body:
        return {"error": body["error"]}
    return tool_payload(body)


def _rehearse(http: Any, issuer: FakeIssuer, out: Path) -> Path:
    """Make every planned call and file its evidence; return the plan path."""

    plan = kit.build_plan(RUN_ID, NONCE)
    plan_path = out / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True), encoding="utf-8")
    evidence = out / "evidence"
    evidence.mkdir()
    values: dict[str, str] = {}
    for step in plan["steps"]:
        arguments = kit.fill(step["arguments"], values)
        response = _call(http, _token(issuer, step["principal"]), step["tool"], arguments)
        if step["step"] == "a1_principal1_write_org":
            values["record_id"] = str(response.get("record_id"))
        if step["step"] == "w2_principal2_search":
            values["search_receipt_id"] = str(response.get("receipt_id"))
        envelope = {
            "schema": kit.EVIDENCE_SCHEMA,
            "mode": "rehearsal",
            "step": step["step"],
            "principal": step["principal"],
            "tool": step["tool"],
            "caller": CALLERS[step["principal"]],
            "arguments": arguments,
            "response": response,
        }
        (evidence / step["evidence_file"]).write_text(
            json.dumps(envelope, indent=2), encoding="utf-8"
        )
    return plan_path


def _failures(checks: list[kit.Check]) -> dict[str, tuple[str, ...]]:
    return {check.name: check.reasons for check in checks if not check.passed}


def test_the_rehearsal_passes_every_adr111_criterion_and_the_witness(
    http: Any, issuer: FakeIssuer, tmp_path: Path
) -> None:
    plan_path = _rehearse(http, issuer, tmp_path)
    checks, passed = kit.validate(plan_path, tmp_path / "evidence", "rehearsal")
    assert passed, _failures(checks)
    names = {check.name for check in checks}
    assert names == {
        "plan",
        "cross-principal",
        *(step.step_id for step in kit.steps(RUN_ID, NONCE)),
    }


def test_rehearsal_evidence_is_never_a_hosted_proof(
    http: Any, issuer: FakeIssuer, tmp_path: Path
) -> None:
    plan_path = _rehearse(http, issuer, tmp_path)
    checks, passed = kit.validate(plan_path, tmp_path / "evidence", "hosted")
    assert not passed
    failures = _failures(checks)
    assert all(
        any("mode 'rehearsal'" in reason for reason in reasons)
        for name, reasons in failures.items()
        if name not in {"cross-principal"}
    )


def test_a_missing_step_fails_and_never_passes_by_default(
    http: Any, issuer: FakeIssuer, tmp_path: Path
) -> None:
    plan_path = _rehearse(http, issuer, tmp_path)
    (tmp_path / "evidence" / "c1_hook_write_legacy_refused.json").unlink()
    checks, passed = kit.validate(plan_path, tmp_path / "evidence", "rehearsal")
    assert not passed
    assert _failures(checks) == {
        "c1_hook_write_legacy_refused": ("c1_hook_write_legacy_refused.json is missing",)
    }


def test_a_legacy_write_that_was_admitted_fails_the_negative_check(
    http: Any, issuer: FakeIssuer, tmp_path: Path
) -> None:
    plan_path = _rehearse(http, issuer, tmp_path)
    path = tmp_path / "evidence" / "w5_principal1_write_legacy_refused.json"
    envelope = json.loads(path.read_text(encoding="utf-8"))
    envelope["response"] = {
        "status": "admitted",
        "record_id": "0" * 8 + "-0000-0000-0000-" + "0" * 12,
    }
    path.write_text(json.dumps(envelope), encoding="utf-8")
    checks, passed = kit.validate(plan_path, tmp_path / "evidence", "rehearsal")
    assert not passed
    assert set(_failures(checks)) == {"w5_principal1_write_legacy_refused"}


def test_one_principal_playing_both_roles_fails_the_cross_principal_check(
    http: Any, issuer: FakeIssuer, tmp_path: Path
) -> None:
    plan_path = _rehearse(http, issuer, tmp_path)
    for step in kit.build_plan(RUN_ID, NONCE)["steps"]:
        if step["principal"] == kit.PRINCIPAL_2:
            path = tmp_path / "evidence" / step["evidence_file"]
            envelope = json.loads(path.read_text(encoding="utf-8"))
            envelope["caller"] = CALLERS[kit.PRINCIPAL_1]
            path.write_text(json.dumps(envelope), encoding="utf-8")
    checks, passed = kit.validate(plan_path, tmp_path / "evidence", "rehearsal")
    assert not passed
    assert "cross-principal" in _failures(checks)


def test_the_plan_is_deterministic_for_a_run_id_and_nonce() -> None:
    assert kit.build_plan(RUN_ID, NONCE) == kit.build_plan(RUN_ID, NONCE)
    with pytest.raises(ValueError):
        kit.build_plan("Not A Run Id", NONCE)
