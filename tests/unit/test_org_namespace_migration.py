"""MEM-CONV-341: the org-namespace migration keeps corrections working (F03)
and reports, in its exit status, whether the requested scope completed (F04).

F03 is proven by retrieval, not by counts: a reader of ``quantum-l9`` alone
must get the correction as current and see the corrected record marked
superseded-pending, exactly as a reader of the legacy namespace does.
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
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import (
    corrected_record_ids,
    pending_corrections,
)

TOOL = Path(__file__).resolve().parents[2] / "tools" / "migrate_org_namespace.py"
LEGACY = "legacy-a"
REPOSITORIES = {LEGACY: "Quantum-L9/legacy-a"}


def _tool() -> Any:
    spec = importlib.util.spec_from_file_location("migrate_org_namespace_conv341", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _admin() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="seed",
        tenant_id="quantum-l9",
        read_namespaces=("*",),
        write_namespaces=("*",),
        maintain_namespaces=("*",),
        is_admin=True,
    )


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


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection(), legacy_namespace_loader=tuple)
    service.initialize()
    return service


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
