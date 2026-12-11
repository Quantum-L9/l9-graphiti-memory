"""MEM-I9 F1: a truncated candidate window is never reported as proven-empty.

A search whose candidate window was full (``candidate_window_truncated``) and
found no match inside it has not proven that no match exists: one may lie
beyond the window. Such a receipt is PARTIAL with the reason in the existing
``stores_failed`` field, never an empty COMPLETE that a consumer reads as
"no memory" (L9-UNKNOWN-001). A complete window with no match is still COMPLETE.
"""

from __future__ import annotations

from typing import Any

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    HydrationRequest,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.retrieval.planner import TRUNCATED_WINDOW_STORE_KEY
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store

NAMESPACE = "repo-a"
PRINCIPAL = MemoryPrincipal(
    principal_id="tenant-a-agent",
    tenant_id="tenant-a",
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
    promote_namespaces=(NAMESPACE,),
)
#: The canonical store's recency window is ``limit * 20`` records. With a limit
#: of 1 the window holds 20, so 21 newer records push an older match out of it.
LIMIT = 1
NOISE = 21


@pytest.fixture(params=STORE_BACKENDS)
def service(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield MemoryService(store, NullProjection())
    store.close()


def _write(service: MemoryService, content: str, assertion: MemoryAssertion | None = None) -> None:
    receipt = service.write(
        PRINCIPAL,
        MemoryWriteRequest(
            namespace=NAMESPACE,
            memory_class=MemoryClass.OBSERVATION,
            content=content,
            assertion=assertion,
            provenance=Provenance(source="mem-i9", source_id="case", extraction_method="mem-i9/v1"),
            evidence=(
                EvidenceRef(
                    kind=EvidenceKind.OBSERVATION,
                    description="observed in the MEM-I9 witness suite",
                    source_id="case",
                ),
            ),
        ),
    )
    assert receipt.status in {WriteStatus.ADMITTED, WriteStatus.SUPERSEDED}, receipt


def _bury_the_match(service: MemoryService) -> None:
    """Bury the match behind a full window of zero-relevance candidates.

    Since the lexical pre-filter (ADR-039 amendment 2026-12-11) the store's
    window holds only records holding a query term as a substring, so noise
    sharing no text with the query no longer buries an older match. The noise
    here passes the pre-filter ("zebra" inside the assertion's "zebras") and
    still scores no relevance: "zebras" is a different token, and the phrase
    bonus reads content only.
    """

    _write(service, "the zebra crossing is closed for repairs")
    for index in range(NOISE):
        _write(
            service,
            f"unrelated routine status line {index}",
            MemoryAssertion(subject="zebras", predicate="graze", object=f"field {index}"),
        )


def _search(service: MemoryService, **kwargs: Any):
    return service.search(
        PRINCIPAL,
        MemorySearchRequest(query="zebra", namespaces=(NAMESPACE,), limit=LIMIT, **kwargs),
    )


def test_truncated_window_with_no_hit_is_partial_not_empty_complete(service) -> None:
    _bury_the_match(service)
    receipt = _search(service)
    assert receipt.candidate_window_truncated is True
    assert receipt.hits == ()
    assert receipt.status is OperationStatus.PARTIAL
    assert TRUNCATED_WINDOW_STORE_KEY in receipt.stores_failed
    assert "truncated" in receipt.stores_failed[TRUNCATED_WINDOW_STORE_KEY]


def test_complete_window_with_no_hit_stays_complete(service) -> None:
    for index in range(3):
        _write(service, f"unrelated routine status line {index}")
    receipt = _search(service)
    assert receipt.candidate_window_truncated is False
    assert receipt.hits == ()
    assert receipt.status is OperationStatus.COMPLETE
    assert TRUNCATED_WINDOW_STORE_KEY not in receipt.stores_failed


def test_truncated_window_with_a_hit_is_not_downgraded(service) -> None:
    """The fix targets an empty answer only; served hits keep their status."""

    _write(service, "the zebra crossing is closed for repairs")
    for index in range(NOISE):
        _write(service, f"zebra routine status line {index}")
    receipt = _search(service)
    assert receipt.candidate_window_truncated is True
    assert receipt.hits
    assert receipt.status is OperationStatus.COMPLETE
    assert TRUNCATED_WINDOW_STORE_KEY not in receipt.stores_failed


def test_hydrate_over_a_truncated_window_with_no_hit_is_partial(service) -> None:
    _bury_the_match(service)
    result = service.hydrate(
        PRINCIPAL,
        HydrationRequest(task="zebra", namespaces=(NAMESPACE,), max_records=LIMIT),
    )
    assert result.status is OperationStatus.PARTIAL
    assert not any(section.record_ids for section in result.sections)
    assert any("candidate window truncated" in warning for warning in result.warnings)


def test_hydrate_over_a_complete_window_with_no_hit_stays_complete(service) -> None:
    for index in range(3):
        _write(service, f"unrelated routine status line {index}")
    result = service.hydrate(
        PRINCIPAL,
        HydrationRequest(task="zebra", namespaces=(NAMESPACE,), max_records=LIMIT),
    )
    assert result.status is OperationStatus.COMPLETE
    assert not any("candidate window truncated" in warning for warning in result.warnings)


# --- F2: "not reported" is distinguishable from "not truncated" -------------


def test_every_planner_receipt_stamps_an_explicit_boolean(service) -> None:
    for index in range(3):
        _write(service, f"unrelated routine status line {index}")
    complete = _search(service)
    _bury_the_match(service)
    partial = _search(service)
    assert complete.status is OperationStatus.COMPLETE
    assert partial.status is OperationStatus.PARTIAL
    for receipt in (complete, partial):
        assert type(receipt.candidate_window_truncated) is bool
        # The wire form carries the explicit value, never null.
        dumped = receipt.model_dump(mode="json")
        assert type(dumped["candidate_window_truncated"]) is bool


def test_a_failed_store_read_stamps_no_window_claim(service, monkeypatch) -> None:
    """A FAILED read observed nothing about the window, so the receipt makes no claim (MEM-Q32)."""

    def _boom(*_a: object, **_k: object) -> object:
        raise RuntimeError("store down")

    monkeypatch.setattr(service.store, "search_record_window", _boom)
    receipt = _search(service)
    assert receipt.status is OperationStatus.FAILED
    assert receipt.candidate_window_truncated is None
    assert receipt.model_dump(mode="json")["candidate_window_truncated"] is None


def test_an_unstamped_receipt_reads_as_not_reported() -> None:
    from l9_graphite_memory.contracts import SearchReceipt

    unstamped = SearchReceipt.model_validate(
        {"status": "complete", "query": "q", "namespaces_authorized": (), "result_digest": "d"}
    )
    assert unstamped.candidate_window_truncated is None
    # An old receipt that did carry False still reads as False.
    stamped = SearchReceipt.model_validate(
        {
            "status": "complete",
            "query": "q",
            "namespaces_authorized": (),
            "result_digest": "d",
            "candidate_window_truncated": False,
        }
    )
    assert stamped.candidate_window_truncated is False
