# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l1_sto_f04_postgres_connection_close.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""F04: close() must release the PostgreSQL connections of every thread.

Connections live in a ``threading.local``. ``close()`` used to close only the
calling thread's connection, so five worker threads that had each read left
five backends open after the store was closed.
"""

from __future__ import annotations

import threading
import time
import uuid

from tests.conftest import make_postgres_store, postgres_test_dsn

_WORKERS = 5


def _backends(application_name: str) -> int:
    import psycopg2

    connection = psycopg2.connect(postgres_test_dsn())
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE application_name = %s",
                (application_name,),
            )
            row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        connection.close()


def _backends_after_close(application_name: str, *, deadline_s: float = 5.0) -> int:
    """Backends left once the server has processed the closed connections.

    ``connection.close()`` returns as soon as the client sends Terminate; the
    server removes the backend from ``pg_stat_activity`` asynchronously. Poll
    until it reads 0 or the wall-clock deadline passes, then return the last
    count, so a connection close() really missed still fails the test.
    """

    deadline = time.monotonic() + deadline_s
    count = _backends(application_name)
    while count and time.monotonic() < deadline:
        time.sleep(0.05)
        count = _backends(application_name)
    return count


def test_close_releases_every_thread_connection() -> None:
    from l9_graphite_memory.adapters import PostgresRecordStore

    base = make_postgres_store()
    application_name = f"l9sto_f04_{uuid.uuid4().hex[:12]}"
    store = PostgresRecordStore(f"{base.dsn} application_name={application_name}")
    store.initialize()
    read = threading.Barrier(_WORKERS + 1)
    release = threading.Event()
    failures: list[BaseException] = []

    def worker() -> None:
        try:
            store.health()
        except Exception as exc:  # noqa: BLE001 - surfaced below
            failures.append(exc)
        finally:
            read.wait()
            release.wait(timeout=30)

    threads = [threading.Thread(target=worker) for _ in range(_WORKERS)]
    for thread in threads:
        thread.start()
    try:
        read.wait(timeout=30)
        assert not failures
        # The workers are alive and holding their connections; the initializing
        # main thread holds one too.
        assert _backends(application_name) == _WORKERS + 1
        store.close()
        leftover = _backends_after_close(application_name)
        assert leftover == 0, f"{leftover} backend(s) still open 5s after close()"
        store.close()  # idempotent
        # A closed store reconnects on next use and initializes again.
        assert store.health()["healthy"] is False
        store.initialize()
        assert store.health()["healthy"] is True
        store.close()
        leftover = _backends_after_close(application_name)
        assert leftover == 0, f"{leftover} backend(s) still open 5s after close()"
    finally:
        release.set()
        for thread in threads:
            thread.join(timeout=30)
        base.close()
