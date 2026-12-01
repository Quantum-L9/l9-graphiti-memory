"""R-04: the search receipt reports only strategies that ran, and ties order stably.

(a) ``lexical-ranking`` and ``temporal-filter`` were marked succeeded the moment
the store answered, though lexical scoring happens later in ``RankingPolicy``
and a request with no temporal selector applies none. A classified strategy
that no target served was left attempted with no outcome.

(b) Hits with equal score and ``recorded_at`` had no tie-break, so their order
followed whatever order the store returned them in.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import MemorySearchRequest, OperationStatus
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.ports.record_store import SearchCandidateWindow
from l9_graphite_memory.projections.runtime import ProjectionRuntime
from l9_graphite_memory.retrieval import RetrievalPlanner
from tests.graph_fakes import seeded_memory

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


class _Projection:
    """A projection target serving ``capabilities``; ``fail`` makes every search raise."""

    name = "graphiti"
    retirement_mode = None

    def __init__(self, capabilities: tuple[str, ...], *, fail: bool) -> None:
        self.capabilities = capabilities
        self._fail = fail

    def health(self) -> dict[str, Any]:
        return {"name": self.name, "healthy": not self._fail}

    def search_strategy(self, strategy, query, namespaces, *, limit, tenant_id):
        if self._fail:
            raise ProjectionError("provider unreachable")
        return []


def _world():
    service, store, _principal, write = seeded_memory()
    write("tenant-a", "falcon depends on osprey")
    return service, store


def _outcome(receipt) -> tuple[set[str], set[str], set[str]]:
    return (
        set(receipt.strategies_attempted),
        set(receipt.strategies_succeeded),
        set(receipt.strategies_failed),
    )


def test_l2_r_store_failure_never_marks_lexical_ranking_succeeded(monkeypatch) -> None:
    _, store = _world()

    def broken(*args, **kwargs):
        raise RuntimeError("store offline")

    monkeypatch.setattr(store, "search_record_window", broken)
    receipt = RetrievalPlanner(store, NullProjection()).search(
        "tenant-a", MemorySearchRequest(query="falcon"), ("shared",), now=NOW
    )
    _, succeeded, failed = _outcome(receipt)
    assert receipt.status is OperationStatus.FAILED and receipt.hits == ()
    assert "lexical-ranking" not in succeeded and "lexical-ranking" in failed


def test_l2_r_lexical_ranking_that_never_ran_is_not_succeeded() -> None:
    # The store answers, but a required projection target fails, so the search
    # fails before ranking: lexical scoring never happened.
    _, store = _world()
    projections = ProjectionRuntime.legacy(
        _Projection(("semantic-search",), fail=True), required=True
    )
    receipt = RetrievalPlanner(store, projections).search(
        "tenant-a", MemorySearchRequest(query="falcon"), ("shared",), now=NOW
    )
    attempted, succeeded, failed = _outcome(receipt)
    assert receipt.status is OperationStatus.FAILED
    assert "lexical-ranking" not in succeeded
    assert "lexical-ranking" in failed and "not run" in receipt.strategies_failed["lexical-ranking"]
    assert attempted <= succeeded | failed  # every attempted strategy has an outcome


@pytest.mark.parametrize("required", [False, True])
def test_l2_r_strategy_failure_is_never_a_zero_result_complete(required: bool) -> None:
    _, store = _world()
    projections = ProjectionRuntime.legacy(
        _Projection(("semantic-search",), fail=True), required=required
    )
    receipt = RetrievalPlanner(store, projections).search(
        "tenant-a", MemorySearchRequest(query="osprey unrelated"), ("shared",), now=NOW
    )
    assert receipt.status in {OperationStatus.PARTIAL, OperationStatus.FAILED}
    assert receipt.status is not OperationStatus.COMPLETE
    assert "semantic-search" in receipt.strategies_failed
    assert "graphiti" in receipt.strategies_failed["semantic-search"]  # says which target


def test_l2_r_a_classified_strategy_no_target_served_is_not_left_attempted() -> None:
    # "preference" classifies as identity: lexical, graph-search, semantic-search.
    # The target serves only semantic-search, so graph-search never ran.
    _, store = _world()
    projections = ProjectionRuntime.legacy(_Projection(("semantic-search",), fail=False))
    receipt = RetrievalPlanner(store, projections).search(
        "tenant-a", MemorySearchRequest(query="falcon preference"), ("shared",), now=NOW
    )
    attempted, succeeded, failed = _outcome(receipt)
    assert "graph-search" not in attempted
    assert attempted <= succeeded | failed
    assert not (succeeded & failed)


def test_l2_r_no_temporal_selector_reports_no_temporal_filter() -> None:
    _, store = _world()
    planner = RetrievalPlanner(store, NullProjection())
    # The service defaults recorded_before to its own ``now``; that is not a
    # selector the caller carried.
    plain = MemorySearchRequest(query="falcon").model_copy(update={"recorded_before": NOW})
    receipt = planner.search("tenant-a", plain, ("shared",), now=NOW)
    assert "temporal-filter" not in receipt.strategies_attempted
    assert "temporal-filter" not in receipt.strategies_succeeded
    assert "lexical-ranking" in receipt.strategies_succeeded

    dated = MemorySearchRequest(query="falcon", valid_at=NOW).model_copy(
        update={"recorded_before": NOW}
    )
    receipt = planner.search("tenant-a", dated, ("shared",), now=NOW)
    assert "temporal-filter" in receipt.strategies_succeeded


def test_l2_r_equal_score_and_recency_order_is_stable_across_store_order() -> None:
    _, store = _world()
    (base,) = store.search_record_window(
        "tenant-a", MemorySearchRequest(query="falcon"), ("shared",)
    ).records
    ids = (
        UUID("00000000-0000-4000-8000-000000000001"),
        UUID("00000000-0000-4000-8000-000000000002"),
        UUID("00000000-0000-4000-8000-000000000003"),
    )
    twins = [base.model_copy(update={"record_id": record_id}) for record_id in ids]

    class FixedStore:
        name = "fixed"

        def __init__(self, records) -> None:
            self.records = tuple(records)

        def search_record_window(self, tenant_id, request, namespaces):
            return SearchCandidateWindow(records=self.records, window=60, truncated=False)

    orders = []
    for records in (twins, list(reversed(twins)), [twins[1], twins[0], twins[2]]):
        receipt = RetrievalPlanner(FixedStore(records), NullProjection()).search(
            "tenant-a", MemorySearchRequest(query="falcon"), ("shared",), now=NOW
        )
        assert len({hit.score for hit in receipt.hits}) == 1
        orders.append([hit.record.record_id for hit in receipt.hits])
    assert orders[0] == orders[1] == orders[2] == sorted(ids, reverse=True)
