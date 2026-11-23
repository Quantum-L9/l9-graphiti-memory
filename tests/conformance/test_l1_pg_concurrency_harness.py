# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/test_l1_pg_concurrency_harness.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-11-22

"""A2-L1-08: a concurrency case cannot pass while a worker hung or crashed.

The shared-schema cold-start case once collected only ``StoreError`` and never
checked that its threads finished. A worker that raised anything else, or
hung past the join timeout, left the case green, because a thread's exception
is only printed by ``threading.excepthook`` and pytest's warning filters do not
escalate it. ``run_concurrently`` is the harness every PostgreSQL concurrency
case now uses; these cases pin that it reports each of those outcomes.
"""

from __future__ import annotations

import threading

import pytest

from tests.conftest import run_concurrently


def test_results_are_returned_in_worker_order() -> None:
    assert run_concurrently([lambda: 1, lambda: 2, lambda: 3], timeout=10) == [1, 2, 3]


def test_workers_are_released_together() -> None:
    """No worker starts its body until every worker is running."""

    started = threading.Event()
    count = 3
    arrived: list[int] = []
    lock = threading.Lock()

    def worker(index: int):
        def body() -> int:
            with lock:
                arrived.append(index)
                seen = len(arrived)
            if seen == count:
                started.set()
            # Each body waits for all the others; a staggered start would hang
            # here and the harness would report it.
            assert started.wait(10)
            return index

        return body

    assert run_concurrently([worker(i) for i in range(count)], timeout=20) == [0, 1, 2]


def test_a_worker_raising_any_exception_fails_the_case() -> None:
    def broken() -> None:
        raise ValueError("not a StoreError")

    with pytest.raises(AssertionError, match=r"workers raised: 1: ValueError: not a StoreError"):
        run_concurrently([lambda: None, broken], timeout=10)


def test_a_worker_exiting_the_interpreter_fails_the_case() -> None:
    def exits() -> None:
        raise SystemExit(3)

    with pytest.raises(AssertionError, match=r"workers raised: 0: SystemExit"):
        run_concurrently([exits, lambda: None], timeout=10)


def test_a_hung_worker_fails_the_case() -> None:
    release = threading.Event()
    try:
        with pytest.raises(AssertionError, match=r"workers \[1\] did not finish within 0.5s"):
            run_concurrently([lambda: None, lambda: release.wait(30)], timeout=0.5)
    finally:
        release.set()
