# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_postgres_connection_loss.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.4
#   updated: 2026-12-03

"""A dropped PostgreSQL connection surfaces as the store's connection failure.

When PostgreSQL restarts under an open connection, the next transaction's
first statement raises a raw driver error. ``_transaction`` used to re-raise it
unchanged, so ``claim_outbox`` (which wraps nothing itself) escaped the
continuous worker's StoreError handling and the GRAPH-ON carrier stopped
(review of #265). These tests drive the real ``_transaction`` with a stand-in
connection that fails the way psycopg2 does; no database is needed.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

import pytest

psycopg2 = pytest.importorskip("psycopg2")

from l9_graphite_memory.adapters.postgres_store import PostgresRecordStore
from l9_graphite_memory.errors import StoreConnectionError
from l9_graphite_memory.services.outbox_worker import run_forever

DSN = "host=db-secret-host port=5432 user=memory password=hunter2 dbname=memory"


class _Connection:
    """Fails its first cursor use with ``error``; ``closed`` mirrors psycopg2."""

    def __init__(self, error: BaseException, *, closes: bool) -> None:
        self.error = error
        self.closes = closes
        self.closed = 0
        self.rolled_back = False

    @contextmanager
    def cursor(self, **_: Any) -> Any:
        if self.closes:
            self.closed = 2
        raise self.error
        yield  # pragma: no cover

    def commit(self) -> None:  # pragma: no cover - never reached
        pass

    def rollback(self) -> None:
        self.rolled_back = True


def _store(connection: _Connection) -> PostgresRecordStore:
    store = PostgresRecordStore(DSN)
    store._connection = lambda: connection  # type: ignore[method-assign]
    return store


def _dropped() -> BaseException:
    return psycopg2.OperationalError(
        "server closed the connection unexpectedly on host db-secret-host"
    )


def test_a_dropped_connection_is_a_redacted_store_connection_error() -> None:
    connection = _Connection(_dropped(), closes=True)
    with pytest.raises(StoreConnectionError) as caught, _store(connection)._transaction():
        pass  # pragma: no cover
    assert caught.value.driver_error == "OperationalError"
    assert "hunter2" not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


def test_an_interface_error_is_a_store_connection_error() -> None:
    connection = _Connection(psycopg2.InterfaceError("connection already closed"), closes=False)
    with pytest.raises(StoreConnectionError), _store(connection)._transaction():
        pass  # pragma: no cover


def test_a_statement_failure_on_a_live_connection_is_not_relabelled() -> None:
    # Integrity errors and cancelled statements belong to the caller.
    integrity = psycopg2.IntegrityError("duplicate key")
    connection = _Connection(integrity, closes=False)
    with pytest.raises(psycopg2.IntegrityError), _store(connection)._transaction():
        pass  # pragma: no cover
    assert connection.rolled_back
    cancelled = psycopg2.OperationalError("canceling statement due to statement timeout")
    with (
        pytest.raises(psycopg2.OperationalError),
        _store(_Connection(cancelled, closes=False))._transaction(),
    ):
        pass  # pragma: no cover


def test_the_worker_recovers_from_a_dropped_connection_during_claim() -> None:
    """The reviewer's case: claim_outbox meets a connection the server dropped."""

    store = _store(_Connection(_dropped(), closes=True))

    class _Worker:
        calls = 0

        def run_once(self) -> dict[str, int]:
            self.calls += 1
            if self.calls == 1:
                store.claim_outbox(limit=1, now=datetime.now(timezone.utc))
            return {"claimed": 0}

    worker = _Worker()
    pauses: list[float] = []
    run_forever(worker, 5.0, sleep=pauses.append, max_cycles=2)  # type: ignore[arg-type]
    assert worker.calls == 2
    assert pauses == [10.0, 5.0]
