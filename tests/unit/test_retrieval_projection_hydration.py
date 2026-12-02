# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_retrieval_projection_hydration.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-09-04

"""Projection hits outside the canonical recency window are hydrated, not lost.

Finding F-12 (2026-09-04 audit): graph and semantic strategies could only
re-score records the store's most-recent window already returned, so the
strategy that exists to find an older relevant record could never surface one.
The projection contributes identity; the record served is always canonical and
passes the same filters the store applied.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from l9_graphite_memory.adapters import InMemoryRecordStore
from l9_graphite_memory.contracts import (
    MemoryClass,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
    RetirementMode,
)
from l9_graphite_memory.ports import ProjectionHit
from l9_graphite_memory.ports.record_store import SearchCandidateWindow
from l9_graphite_memory.services import MemoryService


class PinnedProjection:
    """Returns one graph hit for a chosen record, regardless of the query."""

    name = "pinned"
    capabilities: tuple[str, ...] = ("graph-search",)
    retirement_mode = RetirementMode.WITHDRAW

    def __init__(self) -> None:
        self.record_id: UUID | None = None

    def health(self):
        return {"healthy": True}

    def project(self, record):
        return {"locator": str(record.record_id)}

    def retire(self, record_id, namespace, *, locator=None, reason=""):
        return {"retired": True, "erased": False}

    def erase(self, record_id, namespace, *, locator=None):
        return {"erased": True}

    def search_strategy(self, strategy, query, namespaces, *, limit, tenant_id):
        if self.record_id is None:
            return []
        return [ProjectionHit(record_id=self.record_id, score=0.9, excerpt="graph")]

    def search(self, query, namespaces, *, limit, tenant_id):
        return self.search_strategy(
            "graph-search", query, namespaces, limit=limit, tenant_id=tenant_id
        )


def _window_moved_past(*_args, **_kwargs) -> SearchCandidateWindow:
    """The store's recency window no longer holds the record (it moved past it)."""

    return SearchCandidateWindow(records=(), window=20, truncated=True)


def _maintainer(principal):
    """The caller with MAINTAIN on its namespace: superseding retires records (ADR-007)."""

    return principal.model_copy(update={"maintain_namespaces": ("repo-a",)})


def _service():
    store = InMemoryRecordStore()
    projection = PinnedProjection()
    service = MemoryService(store, projection)
    service.initialize()
    return store, projection, service


def _write(service, principal, content, **kwargs):
    return service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a", content=content, provenance=Provenance(source="t"), **kwargs
        ),
    )


def test_projection_hit_outside_the_store_window_is_hydrated(principal, monkeypatch) -> None:
    store, projection, service = _service()
    old = _write(service, principal, "who is the owner of the billing service")
    projection.record_id = old.record_id
    # Simulate the recency window having moved past the record.
    monkeypatch.setattr(store, "search_record_window", _window_moved_past)

    receipt = service.search(
        principal, MemorySearchRequest(query="who is the owner", namespaces=("repo-a",))
    )

    assert [hit.record.record_id for hit in receipt.hits] == [old.record_id]
    assert receipt.hits[0].record.content == "who is the owner of the billing service"
    assert "projection" in receipt.hits[0].matched_by


def test_hydrated_hit_still_obeys_lifecycle_and_temporal_filters(principal, monkeypatch) -> None:
    store, projection, service = _service()
    old = _write(service, principal, "who is the owner of the billing service")
    _write(service, _maintainer(principal), "who is the new owner", supersedes=(old.record_id,))
    assert store.get_record(old.record_id).state is MemoryState.SUPERSEDED
    projection.record_id = old.record_id
    monkeypatch.setattr(store, "search_record_window", _window_moved_past)

    current = service.search(
        principal, MemorySearchRequest(query="who is the owner", namespaces=("repo-a",))
    )
    assert current.hits == ()

    historical = service.search(
        principal,
        MemorySearchRequest(
            query="who is the owner", namespaces=("repo-a",), include_superseded=True
        ),
    )
    assert [hit.record.record_id for hit in historical.hits] == [old.record_id]

    before_it_was_recorded = service.search(
        principal,
        MemorySearchRequest(
            query="who is the owner",
            namespaces=("repo-a",),
            include_superseded=True,
            recorded_before=datetime.now(timezone.utc) - timedelta(days=1),
        ),
    )
    assert before_it_was_recorded.hits == ()


def test_hydration_never_crosses_the_authorized_namespace(principal, monkeypatch) -> None:
    store, projection, service = _service()
    other = principal.model_copy(
        update={"read_namespaces": ("repo-b",), "write_namespaces": ("repo-b",)}
    )
    foreign = service.write(
        other,
        MemoryWriteRequest(
            namespace="repo-b",
            memory_class=MemoryClass.SEMANTIC,
            content="who is the owner of repo-b",
            provenance=Provenance(source="t"),
        ),
    )
    projection.record_id = foreign.record_id
    monkeypatch.setattr(store, "search_record_window", _window_moved_past)

    receipt = service.search(
        principal, MemorySearchRequest(query="who is the owner", namespaces=("repo-a",))
    )
    assert receipt.hits == ()


# ---------------------------------------------------------------------------
# M-C1: the projection-hit path applies every read selector
# ---------------------------------------------------------------------------


def _authored(service, principal, content, *, agent: str, key: str):
    return service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            content=content,
            provenance=Provenance(source="t", source_agent_id=agent),
            idempotency_key=key,
        ),
    )


def test_projection_hit_is_hydrated_only_under_every_matching_selector(
    principal, monkeypatch
) -> None:
    """A graph hit outside the store window is admitted under exactly the M-C1
    selectors the store would have applied: author, idempotency key and the
    exclusive recorded_after bound, alone and together."""

    store, projection, service = _service()
    old = _authored(
        service, principal, "who is the owner of the billing service", agent="agent-a", key="op-a"
    )
    projection.record_id = old.record_id
    monkeypatch.setattr(store, "search_record_window", _window_moved_past)
    recorded_at = store.get_record(old.record_id).temporal.recorded_at

    def hit_ids(**selectors):
        receipt = service.search(
            principal,
            MemorySearchRequest(query="who is the owner", namespaces=("repo-a",), **selectors),
        )
        return [hit.record.record_id for hit in receipt.hits]

    admitted = [old.record_id]
    assert hit_ids(author="agent-a") == admitted
    assert hit_ids(idempotency_key="op-a") == admitted
    assert hit_ids(recorded_after=recorded_at - timedelta(seconds=1)) == admitted
    assert (
        hit_ids(
            author="agent-a",
            idempotency_key="op-a",
            recorded_after=recorded_at - timedelta(seconds=1),
        )
        == admitted
    )

    assert hit_ids(author="agent-b") == []
    assert hit_ids(idempotency_key="op-b") == []
    # Exclusive: a record recorded exactly at the bound is not after it.
    assert hit_ids(recorded_after=recorded_at) == []
    # One failing selector refuses the hit even when the others match.
    assert hit_ids(author="agent-a", idempotency_key="op-b") == []
    assert hit_ids(author="agent-a", recorded_after=recorded_at) == []


def test_projection_hit_selected_by_author_reports_both_matches(principal, monkeypatch) -> None:
    """A hydrated hit selected by author says so: ``matched_by`` names the
    projection and the author selector, and no lexical match. (The relevance
    exemption itself is proven without a projection in
    tests/unit/test_search_request_identity.py.)"""

    store, projection, service = _service()
    old = _authored(service, principal, "billing ownership record", agent="agent-a", key="op-a")
    projection.record_id = old.record_id
    monkeypatch.setattr(store, "search_record_window", _window_moved_past)

    receipt = service.search(
        principal,
        MemorySearchRequest(
            query="who is the maintainer", namespaces=("repo-a",), author="agent-a"
        ),
    )
    assert [hit.record.record_id for hit in receipt.hits] == [old.record_id]
    assert {"projection", "author"} <= set(receipt.hits[0].matched_by)
    assert "lexical" not in receipt.hits[0].matched_by
