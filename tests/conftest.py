# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conftest.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-11-22

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from l9_graphite_memory.adapters import (
    InMemoryRecordStore,
    NullProjection,
    SQLiteRecordStore,
)
from l9_graphite_memory.contracts import MemoryPrincipal
from l9_graphite_memory.services import MemoryService

pytest_plugins: list[str] = []

# ci.yml's pull request lane passes its test selection in PYTEST_ADDOPTS. This
# pytest has read it by now; one that a test starts must not inherit it.
os.environ.pop("PYTEST_ADDOPTS", None)

POSTGRES_DSN_ENV = "L9_MEMORY_TEST_POSTGRES_DSN"

# Every canonical store the contract suites exercise. "postgres" is the shared
# production backend (ADR-072); it runs whenever a test DSN is configured and
# skips loudly otherwise so a missing database narrows the matrix visibly.
STORE_BACKENDS = ("memory", "sqlite", "postgres")


def postgres_test_dsn() -> str:
    dsn = os.environ.get(POSTGRES_DSN_ENV, "").strip()
    if not dsn:
        pytest.skip(
            f"{POSTGRES_DSN_ENV} is not set; the shared-backend matrix requires "
            "a PostgreSQL test database"
        )
    return dsn


def make_postgres_store(schema: str | None = None):
    """Build a PostgresRecordStore isolated in its own schema.

    Passing an existing ``schema`` binds a second, independent client to the
    same tables, which is how the shared-backend and concurrency cases model
    two separate agents or workers.

    The schema is carried in the DSN rather than set with a session ``SET``.
    The store opens one connection per thread, so a session-scoped setting
    applied on one thread would not reach the others -- exactly the situation
    the concurrency cases create.
    """

    from l9_graphite_memory.adapters import PostgresRecordStore

    base_dsn = postgres_test_dsn()
    schema = schema or f"l9_test_{uuid.uuid4().hex}"

    import psycopg2.sql

    bootstrap = PostgresRecordStore(base_dsn)
    try:
        connection = bootstrap._connection()
        with connection.cursor() as cursor:
            # Composed as an identifier rather than formatted into the
            # statement, so the schema name can never be read as SQL.
            create_schema = psycopg2.sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                psycopg2.sql.Identifier(schema)
            )
            cursor.execute(create_schema)
        connection.commit()
    finally:
        bootstrap.close()

    store = PostgresRecordStore(schema_bound_dsn(base_dsn, schema))
    store.test_schema = schema
    # Prove the binding took: a DSN that silently lost its search_path would
    # put every "isolated" test in the database's default schema. Only schema
    # names reach the message, never the conninfo, which can carry a password.
    with store._cursor() as cursor:
        cursor.execute("SELECT current_schema() AS schema")
        bound = cursor.fetchone()["schema"]
    if bound != schema:
        store.close()
        raise AssertionError(
            f"test store bound to schema {bound!r}, expected isolated schema {schema!r}"
        )
    return store


def schema_bound_dsn(base_dsn: str, schema: str) -> str:
    """Return ``base_dsn`` with ``search_path`` pinned to ``schema``.

    ``base_dsn`` may be keyword (``host=... dbname=...``) or URI
    (``postgresql://...``) form. Appending ``options=...`` as text only works
    for the keyword form: libpq folds a suffix after a URI into the database
    name, and a second ``options`` keyword silently replaces the first. The
    conninfo is therefore parsed and recomposed by the driver, and any
    ``options`` the caller already set are kept, with the search path appended.
    """

    import psycopg2.extensions

    existing = psycopg2.extensions.parse_dsn(base_dsn).get("options", "").strip()
    pinned = f"-csearch_path={schema}"
    options = f"{existing} {pinned}" if existing else pinned
    return psycopg2.extensions.make_dsn(base_dsn, options=options)


def run_concurrently(workers: Sequence[Callable[[], object]], *, timeout: float) -> list[object]:
    """Run ``workers`` on separate threads released together; prove each finished.

    Returns each worker's result in order. Raises ``AssertionError`` when any
    worker is still running at ``timeout`` (a hang) or raised anything at all --
    not only ``StoreError`` -- so a concurrency case can never pass because a
    worker died or stalled before reaching the state the test then inspects.
    A thread's exception is otherwise only printed by ``threading.excepthook``
    and never fails the test.
    """

    count = len(workers)
    barrier = threading.Barrier(count)
    results: list[object] = [None] * count
    errors: list[BaseException | None] = [None] * count

    def run(index: int) -> None:
        try:
            barrier.wait(timeout)
            results[index] = workers[index]()
        except BaseException as exc:  # noqa: BLE001 -- every outcome is recorded, then asserted
            errors[index] = exc

    threads = [
        threading.Thread(target=run, args=(index,), daemon=True, name=f"l9-worker-{index}")
        for index in range(count)
    ]
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    hung = [index for index, thread in enumerate(threads) if thread.is_alive()]
    if hung:
        raise AssertionError(f"workers {hung} did not finish within {timeout}s")
    failed = [(index, exc) for index, exc in enumerate(errors) if exc is not None]
    if failed:
        summary = ", ".join(f"{index}: {type(exc).__name__}: {exc}" for index, exc in failed)
        raise AssertionError(f"workers raised: {summary}") from failed[0][1]
    return results


def make_store(backend: str, tmp_path: Path):
    """Construct one conforming canonical store for the named backend."""

    if backend == "memory":
        return InMemoryRecordStore()
    if backend == "sqlite":
        return SQLiteRecordStore(tmp_path / f"store-{uuid.uuid4().hex}.sqlite3")
    if backend == "postgres":
        return make_postgres_store()
    raise AssertionError(f"unknown store backend: {backend}")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "asyncio: mark test as asyncio-based (provided by pytest-asyncio)"
    )


@pytest.fixture(autouse=True)
def _pinned_identity_authority_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the operator identity projection receipt for every test (ADR-083, 2026-12-01).

    The signed agent door refuses every canonical identity assertion without
    ``L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON``. This sets the receipt the
    test assertion fixtures are built from. A test that proves the unset or
    malformed refusal deletes or overrides the variable itself.
    """

    from tests.unit.test_signed_assertion import canonical_authority_receipt_env

    for name, value in canonical_authority_receipt_env().items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="tester",
        tenant_id="tenant-a",
        read_namespaces=("repo-a", "workspace"),
        write_namespaces=("repo-a",),
        promote_namespaces=("repo-a",),
    )


@pytest.fixture
def admin_principal() -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="admin",
        tenant_id="tenant-a",
        read_namespaces=("*",),
        write_namespaces=("*",),
        promote_namespaces=("*",),
        is_admin=True,
    )


@pytest.fixture
def memory_service() -> MemoryService:
    store = InMemoryRecordStore()
    service = MemoryService(store, NullProjection())
    service.initialize()
    return service


@pytest.fixture
def sqlite_service(tmp_path: Path) -> MemoryService:
    store = SQLiteRecordStore(tmp_path / "memory.sqlite3")
    service = MemoryService(store, NullProjection())
    service.initialize()
    return service
