# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_retrieval_deadline.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.3.0
#   updated: 2026-12-01

"""The cooperative retrieval deadline and the per-query store bounds (M-G).

A deadline lives in a context variable. Without one, every hook is a no-op;
with one, each store bounds its reads by the time left and refuses to start a
read once it has passed.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from l9_graphite_memory.retrieval.deadline import (
    Deadline,
    DeadlineExceeded,
    active_deadline,
    current_deadline,
    deadline_expired,
    sqlite_progress_interrupt,
    store_timeout_ms,
)
from tests.conftest import make_postgres_store, make_store


class _Clock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


# ---------------------------------------------------------------------------
# Deadline primitive
# ---------------------------------------------------------------------------


def test_deadline_counts_down_on_its_clock() -> None:
    clock = _Clock()
    deadline = Deadline.after_ms(250, clock=clock)
    assert deadline.remaining_ms() == 250
    assert not deadline.expired()
    clock.now += 0.1
    assert deadline.remaining_ms() == 150
    clock.now += 0.15
    assert deadline.expired()
    assert deadline.remaining_ms() == 0
    with pytest.raises(DeadlineExceeded) as raised:
        deadline.check("planner")
    assert raised.value.stage == "planner"


def test_deadline_budget_must_be_positive() -> None:
    with pytest.raises(ValueError):
        Deadline.after_ms(0)


def test_no_active_deadline_makes_every_hook_a_no_op() -> None:
    assert current_deadline() is None
    assert deadline_expired() is False
    assert store_timeout_ms() is None
    assert sqlite_progress_interrupt() == 0


def test_active_deadline_is_scoped_and_restored() -> None:
    clock = _Clock()
    outer = Deadline.after_ms(1_000, clock=clock)
    inner = Deadline.after_ms(10, clock=clock)
    with active_deadline(outer):
        assert current_deadline() is outer
        with active_deadline(inner):
            assert current_deadline() is inner
            assert store_timeout_ms() == 10
        assert current_deadline() is outer
        with active_deadline(None):
            assert current_deadline() is None
    assert current_deadline() is None


def test_store_timeout_refuses_an_expired_deadline_and_clamps_to_one_ms() -> None:
    clock = _Clock()
    deadline = Deadline.after_ms(5, clock=clock)
    with active_deadline(deadline):
        clock.now += 0.0049
        assert store_timeout_ms() == 1
        clock.now += 0.001
        assert deadline_expired() is True
        assert sqlite_progress_interrupt() == 1
        with pytest.raises(DeadlineExceeded):
            store_timeout_ms()


# ---------------------------------------------------------------------------
# SQLite: progress handler
# ---------------------------------------------------------------------------

_SLOW_SQLITE = (
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000000) "
    "SELECT count(*) AS c FROM n"
)


def test_sqlite_read_is_interrupted_once_the_deadline_passes(tmp_path: Path) -> None:
    store = make_store("sqlite", tmp_path)
    store.initialize()
    connection = store._connection()
    clock = _Clock()
    deadline = Deadline.after_ms(1, clock=clock)
    clock.now += 1.0  # already expired
    with active_deadline(deadline), pytest.raises(sqlite3.OperationalError, match="interrupt"):
        connection.execute(_SLOW_SQLITE).fetchone()


def test_sqlite_read_runs_unbounded_without_a_deadline(tmp_path: Path) -> None:
    store = make_store("sqlite", tmp_path)
    store.initialize()
    row = (
        store._connection()
        .execute(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20000) "
            "SELECT count(*) AS c FROM n"
        )
        .fetchone()
    )
    assert row["c"] == 20000


# ---------------------------------------------------------------------------
# Postgres: SET LOCAL statement_timeout
# ---------------------------------------------------------------------------


def test_postgres_read_is_cancelled_by_the_deadline_and_the_bound_does_not_leak() -> None:
    store = make_postgres_store()
    try:
        store.initialize()
        with store._cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            default = cursor.fetchone()["statement_timeout"]
        with active_deadline(Deadline.after_ms(200)):
            with pytest.raises(DeadlineExceeded) as raised, store._cursor() as cursor:
                cursor.execute("SELECT pg_sleep(5)")
            assert raised.value.stage == "postgres query"
        # SET LOCAL ended with that read's transaction; the next read without a
        # deadline sees the connection's own timeout again.
        with store._cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()["statement_timeout"] == default
    finally:
        store.close()


def test_postgres_read_under_a_live_deadline_is_bounded_by_time_left() -> None:
    store = make_postgres_store()
    try:
        store.initialize()
        with active_deadline(Deadline.after_ms(5_000)), store._cursor() as cursor:
            cursor.execute("SELECT setting FROM pg_settings WHERE name = 'statement_timeout'")
            bound_ms = int(cursor.fetchone()["setting"])
        # The connection default is 30 s; under the deadline the bound is the
        # time left, which is positive and at most the 5 s budget.
        assert 0 < bound_ms <= 5_000
    finally:
        store.close()


def test_postgres_refuses_to_start_a_read_after_the_deadline() -> None:
    store = make_postgres_store()
    try:
        store.initialize()
        clock = _Clock()
        deadline = Deadline.after_ms(1, clock=clock)
        clock.now += 1.0
        with active_deadline(deadline), pytest.raises(DeadlineExceeded), store._cursor() as cursor:
            cursor.execute("SELECT 1")
    finally:
        store.close()
