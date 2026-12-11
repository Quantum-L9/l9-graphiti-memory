# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_mem_pg_prefilter_bounds.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.9
#   updated: 2026-12-11

"""MEM-PG-PREFILTER: the PostgreSQL store bounds every wait it can meet.

#325 added an unindexed lexical pre-filter to the search window (ADR-039
amendment 2026-12-11), so one search scans the namespace's selector-matched
rows. The store opened connections with no ``connect_timeout`` and no
``lock_timeout``, and a search read was bounded only by the session's
30-second ``statement_timeout``. These tests prove the bounds: the session
carries ``connect_timeout`` and ``lock_timeout``, a search read carries its own
``statement_timeout``, and a search that meets either bound returns a receipt
that reports the failure instead of waiting.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest

from l9_graphite_memory.adapters import NullProjection, PostgresRecordStore
from l9_graphite_memory.adapters.postgres_store import (
    DEFAULT_CONNECT_TIMEOUT_S,
    DEFAULT_LOCK_TIMEOUT_MS,
    DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS,
)
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
)
from l9_graphite_memory.errors import ConfigurationError
from l9_graphite_memory.services import MemoryService
from tests.conftest import make_postgres_store, postgres_test_dsn, schema_bound_dsn

_MARKER = "Quantum Cobalt Ledger acceptance marker"
# Far above either bound under test, far below a hang a CI job would notice late.
_RETURNS_WITHIN_S = 5.0


def _write(service: MemoryService, principal: MemoryPrincipal, content: str) -> None:
    service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.EPISODIC,
            content=content,
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )


def _schema_store(schema: str, **bounds: int) -> PostgresRecordStore:
    """A second client on an existing isolated test schema, with its own bounds."""

    return PostgresRecordStore(schema_bound_dsn(postgres_test_dsn(), schema), **bounds)


def _hold_table_lock(schema: str):
    """Open a raw connection holding ACCESS EXCLUSIVE on the schema's records table."""

    import psycopg2
    import psycopg2.sql

    holder = psycopg2.connect(postgres_test_dsn())
    holder.autocommit = False
    with holder.cursor() as cursor:
        cursor.execute(
            psycopg2.sql.SQL("LOCK TABLE {}.memory_records IN ACCESS EXCLUSIVE MODE").format(
                psycopg2.sql.Identifier(schema)
            )
        )
    return holder


@pytest.mark.parametrize(
    "bound",
    ["statement_timeout_ms", "connect_timeout_s", "lock_timeout_ms", "search_statement_timeout_ms"],
)
@pytest.mark.parametrize("value", [0, -1, True])
def test_constructor_refuses_an_unbounded_value(bound: str, value: int) -> None:
    # Zero is "no limit" to PostgreSQL and libpq; a bool is not a duration.
    with pytest.raises(ConfigurationError, match=bound):
        PostgresRecordStore("postgresql://unused", **{bound: value})


def test_documented_defaults_are_bounded() -> None:
    store = PostgresRecordStore("postgresql://unused")
    assert store.connect_timeout_s == DEFAULT_CONNECT_TIMEOUT_S == 10
    assert store.lock_timeout_ms == DEFAULT_LOCK_TIMEOUT_MS == 10_000
    assert store.search_statement_timeout_ms == DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS == 10_000
    # The search read is tighter than the session-wide statement bound.
    assert store.search_statement_timeout_ms < store.statement_timeout_ms


def test_session_carries_connect_and_lock_timeouts() -> None:
    seed = make_postgres_store()
    store = _schema_store(seed.test_schema, connect_timeout_s=7, lock_timeout_ms=4_321)
    try:
        connection = store._connection()
        assert connection.get_dsn_parameters()["connect_timeout"] == "7"
        with connection.cursor() as cursor:
            cursor.execute("SHOW lock_timeout")
            assert cursor.fetchone()[0] == "4321ms"
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()[0] == "30s"
        connection.rollback()
    finally:
        store.close()
        seed.close()


def test_search_window_read_sets_its_own_statement_timeout() -> None:
    seed = make_postgres_store()
    store = _schema_store(seed.test_schema, search_statement_timeout_ms=1_234)
    try:
        store.initialize()
        with store._cursor(read_timeout_ms=store.search_statement_timeout_ms) as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()["statement_timeout"] == "1234ms"
        # SET LOCAL: the next plain read is back on the session bound.
        with store._cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()["statement_timeout"] == "30s"
    finally:
        store.close()
        seed.close()


def test_search_read_never_relaxes_a_tighter_session_timeout() -> None:
    # SET LOCAL replaces the session value; a configured session bound below the
    # search default must still hold for the search read (Codex review, #330).
    seed = make_postgres_store()
    store = _schema_store(
        seed.test_schema, statement_timeout_ms=1_000, search_statement_timeout_ms=10_000
    )
    try:
        store.initialize()
        with store._cursor(read_timeout_ms=store.search_statement_timeout_ms) as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()["statement_timeout"] == "1s"
    finally:
        store.close()
        seed.close()


def _blocked_search(principal: MemoryPrincipal, **bounds: int) -> tuple[object, float]:
    """Search a namespace whose records table another session holds locked."""

    seed = make_postgres_store()
    store = _schema_store(seed.test_schema, **bounds)
    service = MemoryService(store, NullProjection())
    service.initialize()
    holder = None
    try:
        _write(service, principal, _MARKER)
        holder = _hold_table_lock(seed.test_schema)
        started = time.monotonic()
        receipt = service.search(
            principal,
            MemorySearchRequest(query=_MARKER, namespaces=("repo-a",), limit=2),
        )
        return receipt, time.monotonic() - started
    finally:
        if holder is not None:
            holder.rollback()
            holder.close()
        store.close()
        seed.close()


def test_search_blocked_past_its_statement_timeout_reports_failure(
    principal: MemoryPrincipal,
) -> None:
    receipt, elapsed = _blocked_search(
        principal, search_statement_timeout_ms=300, lock_timeout_ms=600_000
    )
    assert elapsed < _RETURNS_WITHIN_S
    assert receipt.status is OperationStatus.FAILED
    assert receipt.hits == ()
    assert "statement timeout (300 ms)" in receipt.stores_failed["postgres"]
    assert "lexical-ranking" in receipt.strategies_failed
    # A store bound is a failure, never a deadline deferral.
    assert receipt.candidate_window_truncated is None


def test_search_blocked_on_a_lock_fails_at_lock_timeout(principal: MemoryPrincipal) -> None:
    receipt, elapsed = _blocked_search(
        principal, search_statement_timeout_ms=600_000, lock_timeout_ms=300
    )
    assert elapsed < _RETURNS_WITHIN_S
    assert receipt.status is OperationStatus.FAILED
    assert "lock timeout" in receipt.stores_failed["postgres"]
    assert "lexical-ranking" in receipt.strategies_failed


def test_bounded_search_returns_the_same_hits_as_an_unbounded_read(
    principal: MemoryPrincipal, tmp_path: Path
) -> None:
    del tmp_path
    seed = make_postgres_store()
    bounded = MemoryService(_schema_store(seed.test_schema), NullProjection())
    wide = MemoryService(
        _schema_store(seed.test_schema, search_statement_timeout_ms=600_000), NullProjection()
    )
    try:
        bounded.initialize()
        wide.initialize()
        _write(bounded, principal, _MARKER)
        # Unrelated noise past the window (limit * 20 = 40), filtered out by the
        # pre-filter, plus fewer term-sharing records than the window holds, so
        # the marker stays a candidate and outranks them lexically.
        for index in range(45):
            _write(bounded, principal, f"routine hook heartbeat {index} {uuid.uuid4().hex}")
        for index in range(15):
            _write(bounded, principal, f"ledger noise {index}")
        request = MemorySearchRequest(query=_MARKER, namespaces=("repo-a",), limit=2)
        narrow_receipt = bounded.search(principal, request)
        wide_receipt = wide.search(principal, request)
        assert narrow_receipt.status is wide_receipt.status
        assert [hit.record.record_id for hit in narrow_receipt.hits] == [
            hit.record.record_id for hit in wide_receipt.hits
        ]
        assert narrow_receipt.hits[0].record.content == _MARKER
        assert narrow_receipt.candidate_window_truncated == wide_receipt.candidate_window_truncated
    finally:
        bounded.store.close()
        wide.store.close()
        seed.close()
