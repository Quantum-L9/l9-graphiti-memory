"""MEM-I9: an unread candidate window is never stamped False (CTO answer MEM-Q32).

The planner only knows whether the canonical store's recency window was full
when the store actually read it. When ``search_record_window`` raises -- a
generic store failure or a deadline interrupt -- nothing was observed about
the window, so the receipt carries ``candidate_window_truncated=None``, never
False. When the window was read, the store's explicit True or False is carried
exactly as reported.
"""

from __future__ import annotations

from datetime import datetime, timezone

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import MemorySearchRequest, OperationStatus
from l9_graphite_memory.ports.record_store import SearchCandidateWindow
from l9_graphite_memory.retrieval import RetrievalPlanner
from l9_graphite_memory.retrieval.deadline import DeadlineExceeded

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class _FakeStore:
    """Return one prepared window, or raise it once, and never touch a database."""

    name = "fake"

    def __init__(self, outcome: SearchCandidateWindow | BaseException) -> None:
        self._outcome = outcome

    def search_record_window(self, tenant_id, request, namespaces):
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        return self._outcome


def _search(outcome: SearchCandidateWindow | BaseException):
    return RetrievalPlanner(_FakeStore(outcome), NullProjection()).search(
        "tenant-a", MemorySearchRequest(query="zebra"), ("repo-a",), now=NOW
    )


def test_a_generic_window_failure_stamps_none_and_is_not_complete() -> None:
    receipt = _search(RuntimeError("store down"))
    assert receipt.candidate_window_truncated is None
    assert receipt.status is not OperationStatus.COMPLETE


def test_a_deadline_interrupt_stamps_none_and_defers() -> None:
    receipt = _search(DeadlineExceeded("store query"))
    assert receipt.candidate_window_truncated is None
    assert receipt.status is OperationStatus.DEFERRED


def test_a_read_truncated_window_is_carried_true() -> None:
    receipt = _search(SearchCandidateWindow(records=(), window=20, truncated=True))
    assert receipt.candidate_window_truncated is True


def test_a_read_complete_window_is_carried_false() -> None:
    receipt = _search(SearchCandidateWindow(records=(), window=20, truncated=False))
    assert receipt.candidate_window_truncated is False
