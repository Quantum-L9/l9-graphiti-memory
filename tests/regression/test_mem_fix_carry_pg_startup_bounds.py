# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_mem_fix_carry_pg_startup_bounds.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-12

"""MEM-FIX-CARRY: startup waits for a concurrent initializer; connect stays bounded.

#330 set a session ``lock_timeout`` (default 10 s) on every PostgreSQL
connection. Schema initialization takes two blocking advisory locks on purpose,
the schema-init lock and the schema-9 backfill lock, so a second process waits
for the first. Under the session bound, a slow first initializer made the
second fail startup with ``StoreError`` (master audit of #330, comment
7636800428). The initialization transaction now runs with no ``lock_timeout``.
The session ``statement_timeout`` still bounds it.

The connect bound is proven against a listener that completes the TCP
handshake and never answers the startup packet. Without ``connect_timeout``,
libpq waits on such a server indefinitely.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

from l9_graphite_memory.adapters import PostgresRecordStore
from l9_graphite_memory.adapters.postgres_store import DEFAULT_STARTUP_LOCK_TIMEOUT_MS
from l9_graphite_memory.errors import ConfigurationError, StoreConnectionError, StoreError
from tests.conftest import make_postgres_store, postgres_test_dsn, schema_bound_dsn

# Held well past the 200 ms lock bound below, well inside any CI timeout.
_HOLD_S = 1.0
_LOCK_TIMEOUT_MS = 200


def _hold_advisory_lock(key: str) -> object:
    """Open a raw connection holding the transaction advisory lock for ``key``."""

    import psycopg2

    holder = psycopg2.connect(postgres_test_dsn())
    holder.autocommit = False
    with holder.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
    return holder


def _initialize_behind(key_for_schema) -> float:
    """Initialize a fresh schema while another session holds an init lock briefly."""

    seed = make_postgres_store()
    schema = seed.test_schema
    seed.close()
    store = PostgresRecordStore(
        schema_bound_dsn(postgres_test_dsn(), schema), lock_timeout_ms=_LOCK_TIMEOUT_MS
    )
    holder = _hold_advisory_lock(key_for_schema(schema))
    release = threading.Timer(_HOLD_S, holder.rollback)
    release.start()
    try:
        started = time.monotonic()
        store.initialize()
        return time.monotonic() - started
    finally:
        release.join()
        holder.close()
        store.close()


def test_initializer_waits_out_a_held_schema_init_lock() -> None:
    elapsed = _initialize_behind(lambda schema: f"l9-memory-schema-init:{schema}")
    # It waited for the holder rather than failing at the 200 ms lock bound.
    assert elapsed >= _HOLD_S * 0.8


def test_initializer_waits_out_a_held_backfill_lock() -> None:
    elapsed = _initialize_behind(lambda _schema: "schema-9-backfill")
    assert elapsed >= _HOLD_S * 0.8


def test_initializer_outlasts_the_default_lock_timeout() -> None:
    # K1: a held init lock longer than the default 10 s session lock_timeout.
    seed = make_postgres_store()
    schema = seed.test_schema
    seed.close()
    store = PostgresRecordStore(schema_bound_dsn(postgres_test_dsn(), schema))
    assert store.lock_timeout_ms == 10_000
    hold_s = store.lock_timeout_ms / 1000 + 1.0
    holder = _hold_advisory_lock(f"l9-memory-schema-init:{schema}")
    release = threading.Timer(hold_s, holder.rollback)
    release.start()
    try:
        started = time.monotonic()
        store.initialize()
        assert time.monotonic() - started >= hold_s * 0.9
    finally:
        release.join()
        holder.close()
        store.close()


def test_ordinary_reads_keep_the_session_lock_timeout() -> None:
    # The exemption is SET LOCAL to the initialization transaction only.
    seed = make_postgres_store()
    store = PostgresRecordStore(
        schema_bound_dsn(postgres_test_dsn(), seed.test_schema), lock_timeout_ms=4_321
    )
    try:
        store.initialize()
        with store._cursor() as cursor:
            cursor.execute("SHOW lock_timeout")
            assert cursor.fetchone()["lock_timeout"] == "4321ms"
    finally:
        store.close()
        seed.close()


def _connect_outcome(store: PostgresRecordStore) -> tuple[bool, dict[str, object]]:
    outcome: dict[str, object] = {}

    def connect() -> None:
        started = time.monotonic()
        try:
            store._connection()
        except Exception as exc:  # noqa: BLE001 - the type is asserted by the caller
            outcome["error"] = exc
        outcome["elapsed"] = time.monotonic() - started

    worker = threading.Thread(target=connect, daemon=True)
    worker.start()
    worker.join(timeout=15)
    return worker.is_alive(), outcome


def test_connect_to_a_non_routable_address_fails_within_connect_timeout() -> None:
    # K2: the bound comes from the constructor keyword; the DSN names none.
    # 10.255.255.1 is a private address no route answers for. Where the
    # network drops the SYN, libpq waits until connect_timeout; where it
    # refuses at once, the connect fails sooner. Both are within the bound.
    pytest.importorskip("psycopg2")
    store = PostgresRecordStore(
        "host=10.255.255.1 port=5432 dbname=unused user=unused connect_timeout=600",
        connect_timeout_s=2,
    )
    try:
        still_running, outcome = _connect_outcome(store)
        assert not still_running, "connect did not return within 15 s"
        assert isinstance(outcome.get("error"), StoreConnectionError)
        # The keyword wins over the DSN's 600 s.
        assert float(outcome["elapsed"]) < 10.0
    finally:
        store.close()


def test_connect_to_a_silent_server_fails_within_connect_timeout() -> None:
    pytest.importorskip("psycopg2")
    # A listener that never accepts: the kernel completes the TCP handshake from
    # its backlog, libpq sends the startup packet, and no answer ever comes.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    port = listener.getsockname()[1]
    store = PostgresRecordStore(
        f"host=127.0.0.1 port={port} dbname=unused user=unused", connect_timeout_s=2
    )
    outcome: dict[str, object] = {}

    def connect() -> None:
        started = time.monotonic()
        try:
            store._connection()
        except Exception as exc:  # noqa: BLE001 - the type is asserted below
            outcome["error"] = exc
        outcome["elapsed"] = time.monotonic() - started

    worker = threading.Thread(target=connect, daemon=True)
    worker.start()
    try:
        # libpq treats a connect_timeout under 2 s as 2 s; allow generous slack,
        # but far less than the indefinite wait an unbounded connect makes.
        worker.join(timeout=15)
        assert not worker.is_alive(), "connect did not return within 15 s"
        assert isinstance(outcome.get("error"), StoreConnectionError)
        assert float(outcome["elapsed"]) < 10.0
    finally:
        listener.close()
        store.close()


# MEM-CONV-335 F02: the startup waits are long but finite. Nothing outside the
# process restarts a stalled initializer: the image healthcheck only marks the
# container unhealthy, and the restart policy reacts to an exit, never a hang.


@pytest.mark.parametrize(
    "key_for_schema",
    [lambda schema: f"l9-memory-schema-init:{schema}", lambda _schema: "schema-9-backfill"],
    ids=["schema-init", "backfill"],
)
def test_a_lock_holder_that_never_releases_fails_startup_with_store_error(key_for_schema) -> None:
    seed = make_postgres_store()
    schema = seed.test_schema
    seed.close()
    bound_ms = 1_500
    store = PostgresRecordStore(
        schema_bound_dsn(postgres_test_dsn(), schema), startup_lock_timeout_ms=bound_ms
    )
    holder = _hold_advisory_lock(key_for_schema(schema))
    try:
        started = time.monotonic()
        with pytest.raises(StoreError, match="schema initialization failed"):
            store.initialize()
        elapsed = time.monotonic() - started
        # It waited the startup bound, not the 200 ms-scale ordinary bounds,
        # and returned instead of hanging.
        assert bound_ms / 1000 * 0.8 <= elapsed < bound_ms / 1000 + 10.0
        assert store._initialized is False
    finally:
        holder.rollback()
        holder.close()
        store.close()


def test_the_startup_bound_is_long_finite_and_validated() -> None:
    assert DEFAULT_STARTUP_LOCK_TIMEOUT_MS == 600_000
    store = PostgresRecordStore("postgresql://unused@127.0.0.1:1/unused")
    assert store.startup_lock_timeout_ms == DEFAULT_STARTUP_LOCK_TIMEOUT_MS
    assert store.startup_lock_timeout_ms > store.statement_timeout_ms
    for invalid in (0, -1, True, "600000"):
        with pytest.raises(ConfigurationError):
            PostgresRecordStore(
                "postgresql://unused@127.0.0.1:1/unused", startup_lock_timeout_ms=invalid
            )


def test_startup_waits_restore_the_session_statement_timeout() -> None:
    # The startup bound is SET LOCAL around each wait only; reads after
    # initialization run under the session statement_timeout.
    seed = make_postgres_store()
    store = PostgresRecordStore(
        schema_bound_dsn(postgres_test_dsn(), seed.test_schema),
        statement_timeout_ms=7_654,
        startup_lock_timeout_ms=123_456,
    )
    try:
        store.initialize()
        with store._cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()["statement_timeout"] == "7654ms"
    finally:
        store.close()
        seed.close()
