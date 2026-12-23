# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/integration/test_adr111_witness_rehearsal.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.10
#   updated: 2026-12-23

"""REHEARSAL of the ADR-111 witness (lane ADR111-HARNESS). Not a hosted proof.

Every call in ``tools/assurance/adr111_witness.py``'s plan is made through the
real FastAPI application under uvicorn, on a loopback socket, with OAuth tokens
from the fake issuer. The grants are read out of ADR-111 itself, so the
rehearsal cannot drift from them: the hook principal has exactly the binding
ADR-111 records, and both agent principals have the read and write namespaces
of its OAuth entry, without its promote grant, which no planned call needs.
The evidence is filed exactly as the hosted operator would file it, with
``mode: rehearsal``, and the kit's own ``validate`` must PASS it.

The rest proves that the kit can fail. ``test_a_deployment_that_breaks_a_claim``
runs the plan against deployments and callers that break an ADR-111 claim.
``test_every_criterion_fails_on_its_own`` alters one thing in the good evidence
at a time and names the step and the reason that must fail.

The hosted run is the operator's: the same plan, made through real connectors
after the ADR-111 grants are saved and the service is redeployed.
"""

from __future__ import annotations

import contextlib
import copy
import json
import re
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
from l9_graphite_memory.contracts import OperationStatus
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

ADR_111 = Path(__file__).parents[2] / "docs/adr/ADR-111-organization-namespace.md"


def _adr_111_value(variable: str) -> dict[str, Any]:
    """The one entry ADR-111 § Grants records for ``variable``, whoever it is keyed by."""

    _, grants = ADR_111.read_text(encoding="utf-8").split("\n### Grants\n")
    block = re.search(rf"^`{variable}`.*?^```json\n(.*?)^```", grants, re.DOTALL | re.MULTILINE)
    assert block, f"ADR-111 records no value for {variable}"
    (entry,) = json.loads(block.group(1)).values()
    return dict(entry)


ADR_111_AGENT_GRANT = _adr_111_value(OAUTH_GRANTS_ENV)
ADR_111_HOOK_BINDING = _adr_111_value(HOOK_PRINCIPALS_ENV)

AGENT_GRANT = {
    key: value for key, value in ADR_111_AGENT_GRANT.items() if key != "promote_namespaces"
}
GRANTS = {PRINCIPAL_1_SUBJECT: AGENT_GRANT, PRINCIPAL_2_SUBJECT: AGENT_GRANT}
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

CALLERS = {
    kit.PRINCIPAL_1: "claude-code",
    kit.PRINCIPAL_2: "cursor",
    kit.HOOK: f"hook:{HOOK_CLIENT}",
}

A1 = "a1_principal1_write_org"
A2 = "a2_principal1_search_org"
W1 = "w1_principal2_get"
W2 = "w2_principal2_search"
W3 = "w3_principal2_use"
W4 = "w4_principal1_replay"
W5 = "w5_principal1_write_legacy_refused"
B1 = "b1_principal1_health"
B2 = "b2_principal1_capabilities"
B3 = "b3_principal1_conflicts"
B4 = "b4_hook_hydrate_org"
B5 = "b5_hook_search_org"
C1 = "c1_hook_write_legacy_refused"
CROSS = "cross-principal"
HOOK_STEPS = {B4, B5, C1}
#: The steps that need the record id only ``a1`` can give.
NEED_RECORD = {A2, W1, W2, W3, W4, B4, B5}

Evidence = dict[str, dict[str, Any]]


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


@contextlib.contextmanager
def _deployment(
    grants: dict[str, Any], hook_binding: dict[str, Any]
) -> Iterator[tuple[Any, FakeIssuer]]:
    """The real HTTP application under these operator values, on a loopback socket."""

    issuer = FakeIssuer()
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    runtime = MemoryRuntime(settings=_settings(), service=service)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(oauth, "https_get", issuer.fetch)
        patch.setenv(OAUTH_GRANTS_ENV, json.dumps(grants))
        patch.setenv(OAUTH_ACTORS_ENV, json.dumps(ACTORS))
        patch.setenv(HOOK_PRINCIPALS_ENV, json.dumps({HOOK_CLIENT: hook_binding}))
        try:
            with (
                serve(create_http_app(runtime)) as url,
                httpx2.Client(base_url=url, timeout=10) as client,
            ):
                yield client, issuer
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


def _rehearse(
    *,
    grants: dict[str, Any] | None = None,
    hook_binding: dict[str, Any] | None = None,
    hook_called_as: str = kit.HOOK,
    hook_filed_as: str = CALLERS[kit.HOOK],
) -> Evidence:
    """Make every planned call and return its evidence, as the filer would file it.

    ``hook_called_as`` presents another principal's token on the hook steps, and
    ``hook_filed_as`` is what the filer writes down as their caller.
    """

    evidence: Evidence = {}
    values: dict[str, str] = {}
    with _deployment(grants or GRANTS, hook_binding or ADR_111_HOOK_BINDING) as (http, issuer):
        for step in kit.build_plan(RUN_ID, NONCE)["steps"]:
            hook = step["principal"] == kit.HOOK
            arguments = kit.fill(step["arguments"], values)
            token = _token(issuer, hook_called_as if hook else step["principal"])
            response = _call(http, token, step["tool"], arguments)
            if step["step"] == A1:
                values["record_id"] = str(response.get("record_id"))
            if step["step"] == W2:
                values["search_receipt_id"] = str(response.get("receipt_id"))
            evidence[step["step"]] = {
                "schema": kit.EVIDENCE_SCHEMA,
                "mode": "rehearsal",
                "run_id": RUN_ID,
                "step": step["step"],
                "principal": step["principal"],
                "tool": step["tool"],
                "caller": hook_filed_as if hook else CALLERS[step["principal"]],
                "arguments": arguments,
                "response": response,
            }
    return evidence


def _file(evidence: Evidence, out: Path, plan: dict[str, Any] | None = None) -> tuple[Path, Path]:
    """Write the plan and one file per step; return both paths."""

    plan_path, directory = out / "plan.json", out / "evidence"
    directory.mkdir()
    plan_path.write_text(json.dumps(plan or kit.build_plan(RUN_ID, NONCE)), encoding="utf-8")
    for step_id, envelope in evidence.items():
        (directory / f"{step_id}.json").write_text(json.dumps(envelope), encoding="utf-8")
    return plan_path, directory


def _validate(evidence: Evidence, out: Path, mode: str = "rehearsal") -> dict[str, kit.Check]:
    checks, passed = kit.validate(*_file(evidence, out), mode)
    assert passed == all(check.passed for check in checks)
    assert all(check.passed == (not check.reasons) for check in checks)
    return {check.name: check for check in checks}


def _failed(checks: dict[str, kit.Check]) -> set[str]:
    return {name for name, check in checks.items() if not check.passed}


@pytest.fixture(scope="module")
def rehearsed() -> Evidence:
    """The good evidence, from one run. Read-only: a test alters a deep copy."""

    return _rehearse()


def test_the_rehearsal_passes_every_adr111_criterion_and_the_witness(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    checks = _validate(rehearsed, tmp_path)
    assert {name: check.reasons for name, check in checks.items() if not check.passed} == {}
    assert set(checks) == {"plan", CROSS, *(s.step_id for s in kit.steps(RUN_ID, NONCE))}
    for step_id in (W5, C1):
        (note,) = checks[step_id].notes
        assert "namespace did not match any write grant" in note
        assert f"granted={kit.ORG_NAMESPACE})" in note


def test_the_output_names_every_step_whose_caller_the_server_did_not_name(
    rehearsed: Evidence, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan, directory = _file(rehearsed, tmp_path)
    arguments = ["validate", "--plan", str(plan), "--evidence", str(directory), "--mode"]
    assert kit.main([*arguments, "rehearsal"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "PASS ADR-111 witness (rehearsal)"
    notes = (
        (W1, kit.NO_CALLER),
        (W3, kit.NO_CALLER),
        (B1, kit.NO_CALLER_NO_RUN),
        (B2, kit.NO_CALLER_NO_RUN),
        (B3, kit.NO_CALLER_NO_RUN),
        (B4, kit.NO_HOOK),
        (B5, kit.NO_HOOK),
    )
    attested = ", ".join(step_id for step_id, _ in notes)
    assert lines[-2] == f"caller attested, not proven, for: {attested}"
    for step_id, note in notes:
        assert lines[lines.index(f"PASS {step_id}") + 1] == f"  ~ {note}"

    assert kit.main([*arguments, "hosted"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "FAIL ADR-111 witness (hosted)"
    assert (
        lines[lines.index(f"FAIL {A1}") + 1] == "  - evidence mode 'rehearsal', expected 'hosted'"
    )


def test_no_evidence_at_all_fails_and_claims_no_attestation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan, directory = _file({}, tmp_path)
    assert (
        kit.main(
            ["validate", "--plan", str(plan), "--evidence", str(directory), "--mode", "rehearsal"]
        )
        == 1
    )
    output = capsys.readouterr().out
    assert output.endswith("FAIL ADR-111 witness (rehearsal)\n")
    assert "attested" not in output


def test_rehearsal_evidence_is_never_a_hosted_proof(rehearsed: Evidence, tmp_path: Path) -> None:
    checks = _validate(rehearsed, tmp_path, "hosted")
    assert _failed(checks) == set(rehearsed)
    assert all(
        checks[step_id].reasons == ("evidence mode 'rehearsal', expected 'hosted'",)
        for step_id in rehearsed
    )
    with pytest.raises(ValueError, match="mode must be one of"):
        kit.validate(tmp_path / "plan.json", tmp_path / "evidence", "production")


@pytest.mark.parametrize("step_id", [step.step_id for step in kit.steps(RUN_ID, NONCE)])
def test_a_missing_step_fails_and_never_passes_by_default(
    step_id: str, rehearsed: Evidence, tmp_path: Path
) -> None:
    checks = _validate({k: v for k, v in rehearsed.items() if k != step_id}, tmp_path)
    assert checks[step_id].reasons == (f"{step_id}.json is missing",)


# --- deployments and callers that break a claim -------------------------------

LEGACY_GRANT = [kit.ORG_NAMESPACE, kit.LEGACY_NAMESPACE]


@pytest.mark.parametrize(
    ("rehearsal", "failed", "step_id", "reason"),
    [
        pytest.param(
            {"hook_binding": {**ADR_111_HOOK_BINDING, "write_namespaces": LEGACY_GRANT}},
            {C1},
            C1,
            "status 'admitted', expected 'rejected'",
            id="the hook still holds a legacy write grant",
        ),
        pytest.param(
            {"hook_binding": {**ADR_111_HOOK_BINDING, "write_namespaces": ["@l9-repositories"]}},
            {C1},
            C1,
            "authorization allowed True, expected False",
            id="the hook still holds the pre-ADR-111 write grant",
        ),
        pytest.param(
            {
                "hook_binding": {
                    **ADR_111_HOOK_BINDING,
                    "record_classes": ["meta"],
                    "write_namespaces": LEGACY_GRANT,
                }
            },
            {C1},
            C1,
            "does not allow record class 'semantic'",
            id="the hook is refused for its record class",
        ),
        pytest.param(
            {"hook_binding": {**ADR_111_HOOK_BINDING, "operations": ["hydrate", "search"]}},
            {C1},
            C1,
            "is not bound to call memory.ingest",
            id="the hook is refused for an unbound operation",
        ),
        pytest.param(
            {
                "grants": {
                    **GRANTS,
                    PRINCIPAL_1_SUBJECT: {**AGENT_GRANT, "write_namespaces": LEGACY_GRANT},
                }
            },
            {W5},
            W5,
            "status 'admitted', expected 'rejected'",
            id="principal 1 still holds a legacy write grant",
        ),
        pytest.param(
            {"hook_called_as": kit.PRINCIPAL_1, "hook_filed_as": CALLERS[kit.PRINCIPAL_1]},
            HOOK_STEPS,
            B4,
            "is not a hook:<client>",
            id="principal 1 makes the hook's calls and the evidence says so",
        ),
        pytest.param(
            {"hook_called_as": kit.PRINCIPAL_1},
            HOOK_STEPS,
            B5,
            "the server served agent 'claude-code', expected None",
            id="principal 1 makes the hook's calls and they are filed as the hook's",
        ),
        pytest.param(
            {"hook_called_as": kit.PRINCIPAL_1},
            HOOK_STEPS,
            C1,
            "the server judged an agent, not hook",
            id="principal 1 makes the hook's write and it is filed as the hook's",
        ),
    ],
)
def test_a_deployment_that_breaks_a_claim(
    rehearsal: dict[str, Any], failed: set[str], step_id: str, reason: str, tmp_path: Path
) -> None:
    checks = _validate(_rehearse(**rehearsal), tmp_path)
    assert _failed(checks) == failed
    assert reason in " | ".join(checks[step_id].reasons)


# --- one altered thing at a time ----------------------------------------------

ABSENT = object()
OTHER_ID = "00000000-0000-0000-0000-000000000000"


def _altered(evidence: Evidence, step_id: str, path: str, value: Any) -> Evidence:
    """A copy of the evidence with one dotted ``path`` of one step set, or removed."""

    altered = copy.deepcopy(evidence)
    target: Any = altered[step_id]
    *parents, last = [int(part) if part.isdigit() else part for part in path.split(".")]
    for part in parents:
        target = target[part]
    if value is ABSENT:
        del target[last]
    else:
        target[last] = value
    return altered


#: step, altered path, value, the reason that step must give, and the other
#: checks the same alteration breaks because they depend on it.
CASES: list[tuple[str, str, Any, str, set[str]]] = [
    # The envelope of every step.
    (B2, "schema", "l9.other/v1", "evidence schema 'l9.other/v1'", set()),
    (B2, "mode", "hosted", "evidence mode 'hosted'", set()),
    (B2, "run_id", "rehearsal-0000", "evidence run_id 'rehearsal-0000'", set()),
    (B2, "run_id", ABSENT, "evidence run_id None", set()),
    (B2, "step", B1, f"evidence step {B1!r}", set()),
    (B2, "principal", kit.HOOK, "evidence principal 'hook'", set()),
    (B2, "tool", "memory.health", "evidence tool 'memory.health'", set()),
    (B2, "response", ABSENT, "no response object", set()),
    (B2, "response", [], "no response object", set()),
    # The filed caller.
    (B2, "caller", ABSENT, "does not name the authenticated caller", set()),
    (B2, "caller", "", "does not name the authenticated caller", set()),
    (B2, "caller", 5, "does not name the authenticated caller", set()),
    (B2, "caller", "manus", "principal-1's caller 'manus', expected 'claude-code'", set()),
    (B2, "caller", "hook:other", "caller 'hook:other' is not an agent", set()),
    (B2, "caller", "cursor", "caller 'cursor' is also principal-2's caller", set()),
    (C1, "caller", "manus", "caller 'manus' is not a hook:<client>", set()),
    # The filed arguments.
    (A1, "arguments.namespace", kit.LEGACY_NAMESPACE, "not the planned arguments", set()),
    (A2, "arguments.query", "another query", "not the planned arguments", set()),
    (W1, "arguments.record_id", OTHER_ID, "not the planned arguments", set()),
    (W1, "arguments.record_id", "{record_id}", "not the planned arguments", set()),
    (W3, "arguments.event.retrieval_ref", OTHER_ID, "not the planned arguments", set()),
    (B1, "arguments", ABSENT, "not the planned arguments", set()),
    (B3, "arguments", {}, "not the planned arguments", set()),
    (C1, "arguments.memory_class", "observation", "not the planned arguments", set()),
    # An error is never an answer.
    (B2, "response.isError", True, "failed with an MCP error result", set()),
    (B3, "response.error", {"code": -32000}, "failed with an error: {'code': -32000}", set()),
    (
        C1,
        "response",
        {"error": {"message": "no", "data": {"type": "AuthorizationError"}}},
        "failed with AuthorizationError: no",
        set(),
    ),
    (
        A2,
        "response",
        {"error": {"message": "principal 'user|x' is not authorized to read 'quantum-l9'"}},
        "an error: principal <redacted> is not authorized to read 'quantum-l9'",
        set(),
    ),
    (
        A2,
        "response",
        {"isError": True, "content": [{"text": "principal 'user|x' said \"no\""}]},
        "an MCP error result: [{'text': 'principal <redacted> said",
        set(),
    ),
    # The caller the server names.
    (W4, "response.authorization.principal_id", ABSENT, "does not name the principal", set()),
    (W4, "response.authorization.principal_id", "", "does not name the principal", set()),
    (W4, "response.authorization.principal_id", 5, "does not name the principal", set()),
    (W5, "response.authorization.principal_id", "user|other", "judged another principal", set()),
    (W5, "response.authorization.principal_id", "hook-surface:x", "judged a hook", set()),
    (C1, "response.authorization.principal_id", "user|other", "judged an agent", set()),
    (A2, "response.reader_agent_id", "cursor", "served agent 'cursor'", set()),
    (W2, "response.reader_agent_id", None, "served agent None, expected 'cursor'", set()),
    (B4, "response.reader_agent_id", "claude-code", "served agent 'claude-code'", set()),
    (B5, "response.reader_agent_id", ABSENT, "does not say which agent", set()),
    # a1: the admitted write.
    (A1, "response.status", "quarantined", "status 'quarantined', expected 'admitted'", set()),
    (A1, "response.namespace", "l9-other", "namespace 'l9-other'", set()),
    (A1, "response.idempotency_key", "another", "idempotency key 'another'", set()),
    (A1, "response.authorization.action", "maintain", "authorization action 'maintain'", set()),
    (A1, "response.authorization.namespace", "l9-other", "authorization namespace", set()),
    (A1, "response.authorization.allowed", False, "authorization allowed False", set()),
    (A1, "response.authorization.allowed", 1, "authorization allowed 1", set()),
    (A1, "response.record_id", None, "no record id", NEED_RECORD | {CROSS}),
    (A1, "response.record_id", "not-a-uuid", "no record id", NEED_RECORD | {CROSS}),
    # a2, w2, b5: the record is found by a search for this run's nonce.
    (A2, "response.query", "another query", "query 'another query'", set()),
    (A2, "response.hits", [], "not among the hits", set()),
    (A2, "response.hits", None, "not among the hits", set()),
    (A2, "response.hits", [{}], "not among the hits", set()),
    (B5, "response.hits.0.record.record_id", OTHER_ID, "not among the hits", set()),
    (B5, "response.namespaces_authorized", [], "not among the authorized namespaces", set()),
    (B5, "response.namespaces_authorized", None, "not among the authorized namespaces", set()),
    (W2, "response.hits", [], "not among the hits", set()),
    (W2, "response.receipt_id", None, "no search receipt id", {W3}),
    (W2, "response.receipt_id", "not-a-uuid", "no search receipt id", {W3}),
    # w1: principal 2 retrieves principal 1's record.
    (W1, "response.found", False, "found False, expected True", set()),
    (W1, "response.record", None, "record id None", {CROSS}),
    (W1, "response.record.record_id", OTHER_ID, f"record id {OTHER_ID!r}", set()),
    (W1, "response.record.namespace", "l9-other", "record namespace 'l9-other'", set()),
    (W1, "response.record.content", "another record", "does not carry the run nonce", set()),
    (W1, "response.record.provenance.repository", None, "provenance.repository None", set()),
    (W1, "response.record.provenance.source_agent_id", None, "no writing agent", {CROSS}),
    # w3: principal 2 records its use.
    (W3, "response.status", "quarantined", "not recorded: status 'quarantined'", set()),
    (W3, "response.record_id", OTHER_ID, f"used record's id {OTHER_ID!r}", set()),
    (W3, "response.event_id", "another", "use event's id 'another'", set()),
    (W3, "response.write_receipt_id", None, "no write receipt", set()),
    # w4: the replay.
    (W4, "response.status", "admitted", "status 'admitted', expected 'duplicate'", set()),
    (W4, "response.authorization.allowed", False, "authorization allowed False", set()),
    (W4, "response.record_id", OTHER_ID, "did not answer the written record's id", set()),
    # w5, c1: refused for the namespace, and nothing stored.
    (W5, "response.status", "quarantined", "status 'quarantined', expected 'rejected'", set()),
    (W5, "response.record_id", OTHER_ID, f"record id {OTHER_ID!r}, expected None", set()),
    (C1, "response.authorization.allowed", True, "authorization allowed True", set()),
    (C1, "response.authorization.action", "read", "authorization action 'read'", set()),
    (C1, "response.authorization.namespace", "l9-other", "authorization namespace", set()),
    (C1, "response.authorization", ABSENT, "authorization allowed None", set()),
    (C1, "response.namespace", "l9-other", "namespace 'l9-other'", set()),
    (C1, "response.idempotency_key", "another", "idempotency key 'another'", set()),
    # b1, b2, b3: the operations answer.
    (B1, "response.status", "failed", "health status 'failed'", set()),
    (B1, "response.status", "degraded", "health status 'degraded'", set()),
    (B1, "response.package_version", "", "names no package version", set()),
    (B2, "response", {"content": [], "isError": True}, "an MCP error result", set()),
    (B2, "response.package", ABSENT, "capabilities names no package", set()),
    (B2, "response.package_version", None, "capabilities names no package_version", set()),
    (B2, "response.package_version", "", "capabilities names no package_version", set()),
    (B3, "response.conflicts", None, "no conflict list", set()),
    (B3, "response.status", "failed", "status 'failed', expected 'complete'", set()),
    (B3, "response.namespace", "l9-other", "namespace 'l9-other'", set()),
    # b4: the record is served, not only named as dropped.
    (B4, "response.task", "another task", "task 'another task'", set()),
    (B4, "response.namespaces_authorized", [], "not among the hydrated namespaces", set()),
    (B4, "response.namespaces_authorized", None, "not among the hydrated namespaces", set()),
    (B4, "response.sections", None, "not in the hydrated context", set()),
    (B4, "response.sections.0.record_ids", [], "not in the hydrated context", set()),
    (B4, "response.sections.0.record_ids", None, "not in the hydrated context", set()),
]


@pytest.mark.parametrize(
    ("step_id", "path", "value", "reason", "also"),
    [
        pytest.param(*case, id=f"{case[0][:2]}-{case[1]}-{'absent' if case[2] is ABSENT else i}")
        for i, case in enumerate(CASES)
    ],
)
def test_every_criterion_fails_on_its_own(
    step_id: str,
    path: str,
    value: Any,
    reason: str,
    also: set[str],
    rehearsed: Evidence,
    tmp_path: Path,
) -> None:
    checks = _validate(_altered(rehearsed, step_id, path, value), tmp_path)
    assert reason in " | ".join(checks[step_id].reasons)
    assert _failed(checks) == {step_id, *also}


def test_a_record_only_named_as_dropped_was_not_hydrated(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    record_id = rehearsed[A1]["response"]["record_id"]
    section = "response.sections.0"
    altered = _altered(rehearsed, B4, f"{section}.record_ids", [])
    altered = _altered(altered, B4, f"{section}.dropped_record_ids", [record_id])
    assert _failed(_validate(altered, tmp_path)) == {B4}


@pytest.mark.parametrize(
    ("step_id", "path", "value"),
    [
        # The use was already recorded under this run's own event id.
        (W3, "response.status", "duplicate"),
        # An MCP client that files the flag of a call that worked.
        (B2, "response.isError", False),
    ],
)
def test_another_good_answer_still_passes(
    step_id: str, path: str, value: Any, rehearsed: Evidence, tmp_path: Path
) -> None:
    assert _failed(_validate(_altered(rehearsed, step_id, path, value), tmp_path)) == set()


def test_a_partial_health_report_is_an_answer_and_the_output_says_so(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    """``partial`` is what the server reports when a projection is unhealthy."""

    (tmp_path / "good").mkdir()
    assert _validate(rehearsed, tmp_path / "good")[B1].notes == (kit.NO_CALLER_NO_RUN,)
    altered = _altered(rehearsed, B1, "response.status", OperationStatus.PARTIAL.value)
    altered = _altered(altered, B1, "response.degraded_reasons", ["projection is unhealthy"])
    checks = _validate(altered, tmp_path)
    assert _failed(checks) == set()
    assert "health answered 'partial': ['projection is unhealthy']" in checks[B1].notes
    assert set(kit.HEALTH_ANSWERS) <= {status.value for status in OperationStatus}


def test_a_replayed_answer_with_no_record_never_matches_a_write_with_no_record(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    altered = rehearsed
    for step_id, path in (
        (A1, "response.record_id"),
        (W4, "response.record_id"),
        (B5, "response.hits.0.record.record_id"),
        (B4, "response.sections.0.record_ids.0"),
    ):
        altered = _altered(altered, step_id, path, None)
    assert {A1, W4, B4, B5} <= _failed(_validate(altered, tmp_path))


def test_an_unreadable_evidence_file_fails_its_step(rehearsed: Evidence, tmp_path: Path) -> None:
    plan, directory = _file(rehearsed, tmp_path)
    (directory / f"{B1}.json").write_text("{", encoding="utf-8")
    (directory / f"{B2}.json").write_text("[]", encoding="utf-8")
    checks, passed = kit.validate(plan, directory, "rehearsal")
    reasons = {check.name: check.reasons for check in checks if not check.passed}
    assert not passed
    assert set(reasons) == {B1, B2}
    assert "is not JSON" in reasons[B1][0]
    assert "is not an object" in reasons[B2][0]


# --- the cross-principal check -------------------------------------------------


def test_one_principal_playing_both_roles_fails_the_cross_principal_check(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    altered = rehearsed
    for step_id in (W1, W2, W3):
        altered = _altered(altered, step_id, "caller", CALLERS[kit.PRINCIPAL_1])
    checks = _validate(altered, tmp_path)
    assert _failed(checks) == {W1, W2, W3, CROSS}
    assert checks[CROSS].reasons == ("principal 1 and principal 2 are not two callers",)


def test_a_record_written_by_another_agent_fails_the_cross_principal_check(
    rehearsed: Evidence, tmp_path: Path
) -> None:
    path = "response.record.provenance.source_agent_id"
    checks = _validate(_altered(rehearsed, W1, path, "claude"), tmp_path)
    assert _failed(checks) == {CROSS}
    assert checks[CROSS].reasons == (
        "the record names writer 'claude', not principal 1 'claude-code'",
    )


@pytest.mark.parametrize("principal", [kit.PRINCIPAL_1, kit.PRINCIPAL_2, kit.HOOK])
def test_a_principal_with_no_evidence_fails_the_cross_principal_check(
    principal: str, rehearsed: Evidence, tmp_path: Path
) -> None:
    others = {k: v for k, v in rehearsed.items() if v["principal"] != principal}
    checks = _validate(others, tmp_path)
    assert {*rehearsed} - {*others} < _failed(checks)
    assert f"no evidence names {principal}'s caller" in checks[CROSS].reasons


# --- the plan ------------------------------------------------------------------


def test_the_plan_is_deterministic_for_a_run_id_and_nonce() -> None:
    assert kit.build_plan(RUN_ID, NONCE) == kit.build_plan(RUN_ID, NONCE)
    assert kit.build_plan(RUN_ID)["nonce"] != kit.build_plan(RUN_ID)["nonce"]
    with pytest.raises(ValueError, match="run id"):
        kit.build_plan("Not A Run Id", NONCE)
    for nonce in ("", "short", NONCE.upper()):
        with pytest.raises(ValueError, match="nonce"):
            kit.build_plan(RUN_ID, nonce)


def test_the_plan_asks_the_hook_only_for_what_adr111_binds() -> None:
    asked = {
        step.tool: step.arguments for step in kit.steps(RUN_ID, NONCE) if step.principal == kit.HOOK
    }
    assert set(asked) == {"memory.hydrate", "memory.search", "memory.ingest"}
    assert {"hydrate", "search", "write"} <= set(ADR_111_HOOK_BINDING["operations"])
    assert asked["memory.ingest"]["memory_class"] in ADR_111_HOOK_BINDING["record_classes"]
    assert ADR_111_HOOK_BINDING["write_namespaces"] == [kit.ORG_NAMESPACE]


@pytest.mark.parametrize(
    ("key", "value", "reason"),
    [
        ("schema", "l9.other/v1", "the plan's schema is not the kit's"),
        ("run_id", "rehearsal-0002", "the plan's steps is not the kit's"),
        ("run_id", "Not A Run Id", "run id 'Not A Run Id'"),
        ("nonce", None, "nonce 'None'"),
        ("legacy_namespace", "l9-other", "the plan's legacy_namespace is not the kit's"),
        ("steps", [], "the plan's steps is not the kit's"),
        ("extra", "x", "the plan's extra is not the kit's"),
    ],
)
def test_an_altered_plan_fails_before_any_step_is_judged(
    key: str, value: Any, reason: str, rehearsed: Evidence, tmp_path: Path
) -> None:
    plan = {**kit.build_plan(RUN_ID, NONCE), key: value}
    checks, passed = kit.validate(*_file(rehearsed, tmp_path, plan), "rehearsal")
    assert not passed
    assert [check.name for check in checks] == ["plan"]
    assert reason in " | ".join(checks[0].reasons)


def test_a_missing_plan_fails(tmp_path: Path) -> None:
    checks, passed = kit.validate(tmp_path / "plan.json", tmp_path, "rehearsal")
    assert not passed
    assert checks == [kit.Check("plan", False, ("plan.json is missing",))]


def test_the_plan_command_never_replaces_a_plan(tmp_path: Path) -> None:
    arguments = ["plan", "--run-id", RUN_ID, "--out-dir", str(tmp_path)]
    assert kit.main(arguments) == 0
    first = (tmp_path / "plan.json").read_bytes()
    assert kit.main(arguments) == 2
    assert (tmp_path / "plan.json").read_bytes() == first
