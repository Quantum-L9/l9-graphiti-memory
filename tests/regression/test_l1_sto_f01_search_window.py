# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f01_search_window.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""F01: a tag-selected record must survive any number of newer untagged records.

Before the ADR-039 amendment of 2026-11-22 every store cut its recency window (``limit * 20`` in SQLite
and PostgreSQL, ``limit * 10`` in memory) over tenant, namespace, state,
confidence and time only, and the tag selector ran afterwards in the planner.
401 newer untagged records pushed the one tagged record out of the window, and
the search returned nothing without any signal.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
    SearchReceipt,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store

_NOISE = 401  # > 20 * default limit (20): one past what the old window held


def _write(
    service: MemoryService,
    principal: MemoryPrincipal,
    content: str,
    tags: tuple[str, ...] = (),
) -> None:
    service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.EPISODIC,
            content=content,
            tags=tags,
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )


def _service(backend: str, tmp_path: Path) -> MemoryService:
    service = MemoryService(make_store(backend, tmp_path), NullProjection())
    service.initialize()
    return service


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_tagged_record_survives_newer_untagged_noise(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = _service(backend, tmp_path)
    try:
        _write(service, principal, "capsule zebra continuation", ("session_continuation",))

        def request() -> MemorySearchRequest:
            # Built at search time: ``valid_at`` defaults to construction time,
            # and a request built before the noise would exclude the noise by
            # valid time instead of exercising the window.
            return MemorySearchRequest(
                query="zebra", namespaces=("repo-a",), tags=("session_continuation",)
            )

        assert len(service.search(principal, request()).hits) == 1
        for index in range(_NOISE):
            _write(service, principal, f"untagged noise record number {index}")
        searched = request()
        assert all(
            record.temporal.valid_from <= searched.valid_at
            for record in service.store.list_records("tenant-a", "repo-a", limit=None)
        ), "every noise record must be visible at the search coordinate"
        hits = service.search(principal, searched).hits
        assert [hit.record.content for hit in hits] == ["capsule zebra continuation"]
    finally:
        service.store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_store_window_is_one_policy_and_reports_truncation(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    # Imported here so the behavioural test above fails on its assertion, not
    # at collection, against a store without the window port.
    from l9_graphite_memory.ports.record_store import (
        SEARCH_CANDIDATE_WINDOW_FACTOR,
        search_candidate_window,
    )

    service = _service(backend, tmp_path)
    store = service.store
    try:
        limit = 2
        window = search_candidate_window(limit)
        assert window == limit * SEARCH_CANDIDATE_WINDOW_FACTOR == 40
        _write(service, principal, "the one tagged capsule", ("session_continuation",))
        for index in range(window):
            _write(service, principal, f"untagged filler {index}")

        tagged = store.search_record_window(
            "tenant-a",
            MemorySearchRequest(query="x", limit=limit, tags=("session_continuation",)),
            ("repo-a",),
        )
        assert [record.content for record in tagged.records] == ["the one tagged capsule"]
        assert tagged.truncated is False

        # window + 1 records match the untagged predicate: the window is full
        # and the store says so, instead of silently dropping the oldest.
        untagged = store.search_record_window(
            "tenant-a", MemorySearchRequest(query="x", limit=limit), ("repo-a",)
        )
        assert untagged.window == window
        assert len(untagged.records) == window
        assert untagged.truncated is True
        assert "the one tagged capsule" not in {record.content for record in untagged.records}

        # Exactly a full window is not truncation.
        exact = store.search_record_window(
            "tenant-a", MemorySearchRequest(query="x", limit=limit + 1), ("repo-a",)
        )
        assert len(exact.records) == window + 1
        assert exact.truncated is False

        # The list form returns the same candidates.
        listed = store.search_records(
            "tenant-a", MemorySearchRequest(query="x", limit=limit), ("repo-a",)
        )
        assert [r.record_id for r in listed] == [r.record_id for r in untagged.records]
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_tag_selector_requires_every_tag(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = _service(backend, tmp_path)
    store = service.store
    try:
        _write(service, principal, "both tags", ("alpha", "beta"))
        _write(service, principal, "alpha only", ("alpha",))
        found = store.search_record_window(
            "tenant-a", MemorySearchRequest(query="x", tags=("beta", "alpha")), ("repo-a",)
        )
        assert [record.content for record in found.records] == ["both tags"]
    finally:
        store.close()


def test_search_receipt_truncation_defaults_to_not_reported() -> None:
    receipt = SearchReceipt.model_validate(
        {"status": "complete", "query": "q", "namespaces_authorized": (), "result_digest": "d"}
    )
    assert receipt.candidate_window_truncated is None


# --- MEM-WINDOW-LEXICAL (ADR-039 amendment 2026-12-11) -----------------------
#
# The store cut its recency window over the newest ``limit * 20`` candidates
# and only then ranked them lexically, so a lexically exact older record was
# lost behind newer records sharing no query term (seen on hosted 3.4.7, where
# it came back only through projection id hydration). The store now applies a
# lexical pre-filter -- a superset of "lexical relevance above zero" -- before
# the cut.

_MARKER = "Quantum Cobalt Ledger acceptance marker"


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_lexically_exact_old_record_survives_newer_unrelated_noise(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = _service(backend, tmp_path)
    try:
        limit = 2
        _write(service, principal, _MARKER)
        # Newer records sharing no token with the query, more than the window.
        for index in range(limit * 20 + 5):
            _write(service, principal, f"routine hook heartbeat {index}")
        receipt = service.search(
            principal,
            MemorySearchRequest(query=_MARKER, namespaces=("repo-a",), limit=limit),
        )
        assert [hit.record.content for hit in receipt.hits] == [_MARKER]
        hit = receipt.hits[0]
        assert hit.factors.lexical == 1.0
        assert "lexical" in hit.matched_by
        assert "projection" not in hit.matched_by
        assert receipt.candidate_window_truncated is False
    finally:
        service.store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_noise_sharing_a_token_still_reports_truncation(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    from l9_graphite_memory.ports.record_store import search_candidate_window

    service = _service(backend, tmp_path)
    store = service.store
    try:
        limit = 2
        window = search_candidate_window(limit)
        _write(service, principal, _MARKER)
        for index in range(window):
            _write(service, principal, f"heartbeat marker {index}")
        found = store.search_record_window(
            "tenant-a", MemorySearchRequest(query=_MARKER, limit=limit), ("repo-a",)
        )
        assert len(found.records) == window
        assert found.truncated is True
        assert _MARKER not in {record.content for record in found.records}
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_identity_selector_skips_the_lexical_prefilter(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = _service(backend, tmp_path)
    store = service.store
    try:
        _write(service, principal, "tagged record without the query words", ("capsule",))
        found = store.search_record_window(
            "tenant-a",
            MemorySearchRequest(query="zebra crossing", tags=("capsule",)),
            ("repo-a",),
        )
        assert [record.content for record in found.records] == [
            "tagged record without the query words"
        ]
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_lexical_prefilter_matches_mixed_case_content(
    backend: str, tmp_path: Path, principal: MemoryPrincipal
) -> None:
    service = _service(backend, tmp_path)
    store = service.store
    try:
        _write(service, principal, "QUANTUM Cobalt reading")
        _write(service, principal, "unrelated heartbeat")
        found = store.search_record_window(
            "tenant-a", MemorySearchRequest(query="quantum cobalt"), ("repo-a",)
        )
        assert [record.content for record in found.records] == ["QUANTUM Cobalt reading"]
        assert found.truncated is False
    finally:
        store.close()
