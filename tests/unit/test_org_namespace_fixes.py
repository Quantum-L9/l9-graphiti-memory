"""MEM-ORG-NS-FIXES: three findings on the ADR-111 code (#332), each proven here.

1. ``RemoteMemoryClient.search`` / ``hydrate`` forward ``repository`` and
   ``prefer_repository``; a remote search with them is not a contract mismatch.
2. The org-namespace migration rebinds each correction to its original's copy
   in ``quantum-l9`` and exits nonzero unless the scope completed
   (MEM-CONV-341 F03/F04; the tests at the end of this file).
3. A local ``l9-memory write`` / ``close`` with ``--repository`` stamps it.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory import cli
from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE
from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemoryPrincipal,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.errors import AdmissionError
from l9_graphite_memory.mcp_tools import MCPToolApplication
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import (
    corrected_record_ids,
    pending_corrections,
)
from tests.unit.test_remote_client import ScriptedClient, handshake, result

REPO_ONE = "Quantum-L9/repo-one"
REPO_TWO = "Quantum-L9/repo-two"
MIGRATION_TOOL = Path(__file__).resolve().parents[2] / "tools" / "migrate_org_namespace.py"


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection(), legacy_namespace_loader=tuple)
    service.initialize()
    return service


def _admin() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        maintain_namespaces=("*",),
        is_admin=True,
    )


def _reader() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="reader",
        tenant_id="quantum-l9",
        agent_id="claude-code",
        read_namespaces=(ORG_NAMESPACE,),
        write_namespaces=(),
        promote_namespaces=(),
    )


def _seeded() -> MemoryService:
    service = _service()
    app = MCPToolApplication(service)
    for repository in (REPO_ONE, REPO_TWO):
        app.call(
            _admin(),
            "memory.ingest",
            {
                "namespace": ORG_NAMESPACE,
                "content": "release checklist for the deploy train",
                "repository": repository,
            },
        )
    return service


def _sent(client: ScriptedClient, tool: str) -> dict[str, Any]:
    calls = [
        message["params"]["arguments"]
        for message in client.sent
        if message.get("method") == "tools/call" and message["params"]["name"] == tool
    ]
    assert len(calls) == 1, client.sent
    return dict(calls[0])


# --- 1. the remote client forwards the repository selectors -----------------------


def test_remote_search_forwards_repository_selectors_and_binds_the_v4_receipt() -> None:
    # Seed first: the request's valid_at is fixed when it is built and travels
    # on the wire, so records written after it would be outside its window.
    service = _seeded()
    request = MemorySearchRequest(
        query="release checklist",
        namespaces=(ORG_NAMESPACE,),
        repository=REPO_TWO,
        prefer_repository=REPO_TWO,
    )
    # First pass: capture what the client puts on the wire.
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.search(request)
    sent = _sent(capture, "memory.search")
    assert sent["repository"] == REPO_TWO
    assert sent["prefer_repository"] == REPO_TWO

    # The server answers exactly those arguments; the client accepts the v4
    # receipt instead of reporting a contract mismatch, and the filter held.
    receipt = MCPToolApplication(service).call(_reader(), "memory.search", sent)
    assert receipt.selector_canonicalization == "memory.search-selectors/v4"
    client = ScriptedClient(iter([*handshake(), result(receipt.model_dump(mode="json"))]))
    answered = client.search(request)
    assert answered.hits
    assert {hit.record.provenance.repository for hit in answered.hits} == {REPO_TWO}


def test_remote_hydrate_forwards_repository_selectors_and_the_server_filters() -> None:
    request = HydrationRequest(
        task="release checklist",
        namespaces=(ORG_NAMESPACE,),
        repository=REPO_ONE,
        prefer_repository=REPO_ONE,
    )
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.hydrate(request)
    sent = _sent(capture, "memory.hydrate")
    assert sent["repository"] == REPO_ONE
    assert sent["prefer_repository"] == REPO_ONE

    service = _seeded()
    hydrated = MCPToolApplication(service).call(_reader(), "memory.hydrate", sent)
    served = [record_id for section in hydrated.sections for record_id in section.record_ids]
    assert len(served) == 1
    record = service.get(_reader(), served[0])
    assert record is not None and record.provenance.repository == REPO_ONE


def test_remote_requests_without_repository_selectors_send_none() -> None:
    capture = ScriptedClient(iter([*handshake(), RuntimeError("stop after sending")]))
    with pytest.raises(Exception):  # noqa: B017 -- only the sent arguments matter here
        capture.search(MemorySearchRequest(query="x", namespaces=(ORG_NAMESPACE,)))
    assert not {"repository", "prefer_repository"} & set(_sent(capture, "memory.search"))


# --- 3. local CLI write and close honour --repository -----------------------------


@pytest.fixture
def cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_NAMESPACE", "repo-a")
    monkeypatch.setenv("L9_MEMORY_JSON_LOGS", "0")
    for name in (
        "L9_MEMORY_CONFIG",
        "GRAPHITI_GROUP_ID",
        "CURSOR_CONVERSATION_ID",
        "L9_SESSION_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    code = cli.main(argv)
    return code, json.loads(capsys.readouterr().out)


def _record(capsys: pytest.CaptureFixture[str], record_id: str) -> dict[str, Any]:
    code, record = _run(capsys, ["get", record_id])
    assert code == 0, record
    return record


def test_a_local_write_with_repository_stamps_it(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(
        capsys,
        ["write", "the local write names its repository", "--repository", "Quantum-L9/repo-one"],
    )
    assert code == 0, receipt
    record = _record(capsys, receipt["record_id"])
    assert record["provenance"]["repository"] == REPO_ONE


def test_a_local_close_with_repository_stamps_it(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(
        capsys,
        [
            "close",
            "--summary",
            "local session finished",
            "--repository",
            "https://github.com/Quantum-L9/repo-two.git",
        ],
    )
    assert code == 0, receipt
    record = _record(capsys, receipt["record_id"])
    assert record["provenance"]["repository"] == REPO_TWO


def test_a_local_write_without_repository_is_still_allowed(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, receipt = _run(capsys, ["write", "the operator path may omit the repository"])
    assert code == 0, receipt
    assert _record(capsys, receipt["record_id"])["provenance"]["repository"] is None


def test_a_local_write_with_a_malformed_repository_is_refused(
    cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["write", "body", "--repository", "not-a-repository"])
    captured = capsys.readouterr()
    assert code == 1
    error = json.loads(captured.err)
    assert error["error"] == "L9MemoryError"
    assert "is not owner/name" in error["message"]
    assert captured.out == ""


# --- MEM-CONV-341: the migration keeps corrections working (F03) and reports
# --- in its exit status whether the requested scope completed (F04). F03 is
# --- proven by retrieval: a reader of quantum-l9 alone gets the correction as
# --- current and the corrected copy marked superseded-pending.

LEGACY = "legacy-a"
REPOSITORIES = {LEGACY: "Quantum-L9/legacy-a"}


def _tool() -> Any:
    spec = importlib.util.spec_from_file_location("migrate_org_namespace_conv341", MIGRATION_TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _operator(**overrides: Any) -> MemoryPrincipal:
    values: dict[str, Any] = {
        "principal_id": "operator",
        "tenant_id": "quantum-l9",
        "read_namespaces": (ORG_NAMESPACE, LEGACY),
        "write_namespaces": (),
        "promote_namespaces": (),
        "maintain_namespaces": (ORG_NAMESPACE,),
    }
    values.update(overrides)
    return MemoryPrincipal(**values)


def _org_reader() -> MemoryPrincipal:
    """A reader of the organization namespace only: no legacy alias, no grant."""

    return MemoryPrincipal(
        principal_id="org-reader",
        tenant_id="quantum-l9",
        read_namespaces=(ORG_NAMESPACE,),
        write_namespaces=(),
        promote_namespaces=(),
    )


def _write(service: MemoryService, content: str, corrects: UUID | None = None) -> UUID:
    receipt = service.write(
        _admin(),
        MemoryWriteRequest(
            namespace=LEGACY,
            content=content,
            provenance=Provenance(source="cli", source_id=f"src:{content[:20]}"),
            tags=("deploy-window",) + ((f"corrects:{corrects}",) if corrects else ()),
            references=(corrects,) if corrects else (),
        ),
    )
    assert receipt.status is WriteStatus.ADMITTED, receipt
    assert receipt.record_id is not None
    return receipt.record_id


def _chain(service: MemoryService, length: int) -> list[UUID]:
    """An original and ``length`` corrections, each correcting the previous."""

    ids = [_write(service, "the deploy window is Monday")]
    for step in range(length):
        ids.append(_write(service, f"deploy window correction {step + 1}: Tuesday", ids[-1]))
    return ids


def _records(service: MemoryService, namespace: str) -> list[MemoryRecord]:
    return list(
        service.store.list_records(
            "quantum-l9", namespace, states=(MemoryState.ACTIVE,), limit=None
        )
    )


def _copies(service: MemoryService) -> dict[str, MemoryRecord]:
    return {
        record.metadata["migrated_from"]["record_id"]: record
        for record in _records(service, ORG_NAMESPACE)
    }


def _snapshot(service: MemoryService, namespace: str) -> list[tuple[Any, ...]]:
    return sorted(
        (
            str(record.record_id),
            record.content,
            record.tags,
            record.references,
            record.state,
            record.provenance.model_dump(mode="json"),
        )
        for record in _records(service, namespace)
    )


def _migrate(service: MemoryService, **kwargs: Any) -> Any:
    principal = kwargs.pop("principal", _operator())
    return _tool().migrate(
        service, principal, (LEGACY,), resolve_repository=REPOSITORIES.get, **kwargs
    )


# --- F03: corrections keep working in the organization namespace -----------------


def test_an_org_only_reader_gets_the_correction_not_the_obsolete_record() -> None:
    service = _service()
    original, correction = _chain(service, 1)
    report = _migrate(service, apply=True)
    assert report.complete and report.exit_code == 0
    copies = _copies(service)
    original_copy = copies[str(original)].record_id
    correction_copy = copies[str(correction)].record_id

    receipt = service.search(
        _org_reader(), MemorySearchRequest(query="deploy window", namespaces=(ORG_NAMESPACE,))
    )
    assert receipt.namespaces_authorized == (ORG_NAMESPACE,)
    hits = {hit.record.record_id: hit for hit in receipt.hits}
    # The correction is current and ranks first; the obsolete copy is marked
    # superseded-pending by that correction, so a reader does not take it as current.
    assert receipt.hits[0].record.record_id == correction_copy
    assert pending_corrections(hits[correction_copy].matched_by) == ()
    assert pending_corrections(hits[original_copy].matched_by) == (correction_copy,)

    hydrated = service.hydrate(
        _org_reader(), HydrationRequest(task="deploy window", namespaces=(ORG_NAMESPACE,))
    )
    assert any(
        warning.startswith(f"superseded-pending: record {original_copy}")
        for warning in hydrated.warnings
    )


def test_a_multi_step_chain_is_rebound_step_by_step() -> None:
    service = _service()
    original, first, second = _chain(service, 2)
    _migrate(service, apply=True)
    copies = _copies(service)
    o, c1, c2 = (copies[str(item)].record_id for item in (original, first, second))
    assert corrected_record_ids(copies[str(first)].tags) == (str(o),)
    assert corrected_record_ids(copies[str(second)].tags) == (str(c1),)

    receipt = service.search(
        _org_reader(), MemorySearchRequest(query="deploy window", namespaces=(ORG_NAMESPACE,))
    )
    order = [hit.record.record_id for hit in receipt.hits]
    assert order == [c2, c1, o]
    pending = {hit.record.record_id: pending_corrections(hit.matched_by) for hit in receipt.hits}
    assert pending == {c2: (), c1: (c2,), o: (c1,)}


def test_no_copy_references_a_legacy_record() -> None:
    service = _service()
    _chain(service, 2)
    _migrate(service, apply=True)
    copies = _records(service, ORG_NAMESPACE)
    org_ids = {record.record_id for record in copies}
    legacy_ids = {record.record_id for record in _records(service, LEGACY)}
    for record in copies:
        assert set(record.references) <= org_ids
        assert not set(record.references) & legacy_ids
        assert {UUID(item) for item in corrected_record_ids(record.tags)} <= org_ids
        assert record.namespace == ORG_NAMESPACE


def test_a_copy_keeps_its_source_provenance() -> None:
    service = _service()
    original, correction = _chain(service, 1)
    legacy = {str(record.record_id): record for record in _records(service, LEGACY)}
    _migrate(service, apply=True)
    for source_id, copy in _copies(service).items():
        source = legacy[source_id].provenance
        assert copy.provenance.source == source.source
        assert copy.provenance.source_id == source.source_id
        assert copy.provenance.repository == "Quantum-L9/legacy-a"
    assert _copies(service)[str(correction)].metadata["migrated_from"]["corrects"] == [
        str(original)
    ]


def test_an_idempotent_rerun_adds_no_record_and_no_relation() -> None:
    service = _service()
    _chain(service, 2)
    first = _migrate(service, apply=True)
    before = _snapshot(service, ORG_NAMESPACE)
    again = _migrate(service, apply=True)
    assert _snapshot(service, ORG_NAMESPACE) == before
    assert again.totals["already_migrated"] == 3
    assert again.totals["migrated"] == 0
    assert again.exit_code == first.exit_code == 0


def test_a_partial_run_resumes_to_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    service = _service()
    original, correction = _chain(service, 1)
    real = service.maintain_write
    refused: set[str] = set()

    def refuse_the_original_once(principal: MemoryPrincipal, request: MemoryWriteRequest) -> Any:
        source = request.metadata["migrated_from"]["record_id"]
        if source == str(original) and source not in refused:
            refused.add(source)
            raise AdmissionError("transient refusal for the test")
        return real(principal, request)

    monkeypatch.setattr(service, "maintain_write", refuse_the_original_once)
    partial = _migrate(service, apply=True)
    (item,) = partial.namespaces
    dispositions = {outcome.record_id: outcome.disposition.value for outcome in item.outcomes}
    assert dispositions == {str(original): "refused", str(correction): "unresolved_dependency"}
    assert partial.exit_code == 2 and not partial.complete
    assert _records(service, ORG_NAMESPACE) == []

    resumed = _migrate(service, apply=True)
    assert resumed.exit_code == 0
    assert resumed.totals["migrated"] == 2
    copies = _copies(service)
    assert len(copies) == 2
    assert corrected_record_ids(copies[str(correction)].tags) == (
        str(copies[str(original)].record_id),
    )


def test_a_correction_of_a_record_out_of_scope_is_an_unresolved_dependency() -> None:
    service = _service()
    original, correction = _chain(service, 1)
    service.transition_lifecycle(
        _admin(),
        LEGACY,
        record_ids=(original,),
        new_state=MemoryState.ARCHIVED,
        reason="test: the corrected record is no longer active",
    )
    for apply in (False, True):
        report = _migrate(service, apply=apply)
        (item,) = report.namespaces
        (outcome,) = item.outcomes
        assert outcome.record_id == str(correction)
        assert outcome.disposition.value == "unresolved_dependency"
        assert outcome.detail is not None and str(original) in outcome.detail
        assert report.exit_code == 2
    assert _records(service, ORG_NAMESPACE) == []


def test_a_principal_that_may_not_read_or_maintain_is_refused() -> None:
    service = _service()
    _chain(service, 1)
    unreadable = _migrate(
        service, apply=True, principal=_operator(read_namespaces=(ORG_NAMESPACE,))
    )
    (item,) = unreadable.namespaces
    assert item.records is None and item.reason is not None and "read" in item.reason
    assert unreadable.exit_code == 2

    no_maintain = _migrate(service, apply=True, principal=_operator(maintain_namespaces=()))
    (item,) = no_maintain.namespaces
    assert item.counts()["refused"] == 2
    assert no_maintain.exit_code == 2
    assert _records(service, ORG_NAMESPACE) == []


def test_legacy_records_are_left_unchanged() -> None:
    service = _service()
    _chain(service, 2)
    before = _snapshot(service, LEGACY)
    _migrate(service, apply=True)
    assert _snapshot(service, LEGACY) == before


def test_a_dry_run_writes_nothing_and_plans_the_correction() -> None:
    service = _service()
    _chain(service, 2)
    report = _migrate(service)
    assert not report.applied
    assert report.totals["migrated"] == 3
    assert report.exit_code == 0
    assert _records(service, ORG_NAMESPACE) == []


# --- F04: the exit status says whether the requested scope is complete ------------


def _render(report: Any) -> tuple[int, dict[str, Any], int, str]:
    tool = _tool()
    json_out, text_out = io.StringIO(), io.StringIO()
    json_code = tool.render(report, as_json=True, out=json_out)
    text_code = tool.render(report, as_json=False, out=text_out)
    return json_code, json.loads(json_out.getvalue()), text_code, text_out.getvalue()


def test_a_complete_apply_exits_zero_in_every_form() -> None:
    service = _service()
    _chain(service, 1)
    json_code, payload, text_code, text = _render(_migrate(service, apply=True))
    assert json_code == text_code == payload["exit_code"] == 0
    assert payload["complete"] is True
    assert "COMPLETE" in text and "INCOMPLETE" not in text and "exit: 0" in text


def test_one_refusal_then_successes_is_incomplete_in_every_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service()
    _write(service, "first unrelated fact")
    _write(service, "second unrelated fact")
    _write(service, "third unrelated fact")
    real = service.maintain_write
    calls = {"n": 0}

    def refuse_first(principal: MemoryPrincipal, request: MemoryWriteRequest) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise AdmissionError("refused for the test: " + "x" * 1000)
        return real(principal, request)

    monkeypatch.setattr(service, "maintain_write", refuse_first)
    report = _migrate(service, apply=True)
    assert report.totals["refused"] == 1 and report.totals["migrated"] == 2
    json_code, payload, text_code, text = _render(report)
    assert json_code == text_code == payload["exit_code"] == 2
    assert payload["complete"] is False
    assert "INCOMPLETE" in text and "exit: 2" in text
    (refusal,) = [
        outcome
        for outcome in payload["namespaces"][0]["outcomes"]
        if outcome["disposition"] == "refused"
    ]
    # Secret-safe: the class name and a bounded message, never the record's content.
    assert refusal["detail"].startswith("AdmissionError: ")
    assert len(refusal["detail"]) < 400
    assert "unrelated fact" not in refusal["detail"]


@pytest.mark.parametrize("status", [WriteStatus.QUARANTINED, WriteStatus.REJECTED])
def test_quarantine_and_rejection_are_reported_and_incomplete(
    monkeypatch: pytest.MonkeyPatch, status: WriteStatus
) -> None:
    service = _service()
    _write(service, "a fact the admission will not make active")
    real = service.maintain_write

    def verdict(principal: MemoryPrincipal, request: MemoryWriteRequest) -> Any:
        # Classification is what is under test: the service's own receipt with
        # the verdict an admission policy could return.
        return real(principal, request.model_copy(update={"dry_run": True})).model_copy(
            update={"status": status, "record_id": None}
        )

    monkeypatch.setattr(service, "maintain_write", verdict)
    report = _migrate(service, apply=True)
    assert report.totals[status.value] == 1
    assert report.exit_code == 2
    assert _records(service, ORG_NAMESPACE) == []


def test_a_dry_run_with_an_unresolved_dependency_exits_nonzero() -> None:
    service = _service()
    original, _correction = _chain(service, 1)
    service.transition_lifecycle(
        _admin(),
        LEGACY,
        record_ids=(original,),
        new_state=MemoryState.ARCHIVED,
        reason="test",
    )
    json_code, payload, text_code, text = _render(_migrate(service))
    assert json_code == text_code == 2
    assert payload["totals"]["unresolved_dependency"] == 1
    assert "unresolved_dependency" in text
