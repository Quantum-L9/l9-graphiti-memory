# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_mem_pretrigram.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-12

"""MEM-PRETRIGRAM: a trigram index serves the lexical pre-filter only where pg_trgm exists.

The #325 pre-filter tested ``strpos(...)`` inside an EXISTS over ``unnest``,
a shape no index can serve, so every search scanned the namespace and was
bounded only by its statement timeout. The predicate is now ``LIKE ANY`` over
escaped ``%needle%`` patterns. Initialization creates a GIN index on each
pre-filter expression when, and only when, the database has pg_trgm installed.
It never installs the extension.

Each case runs in its own throwaway database, because an extension belongs to
a whole database: "absent" cannot be arranged in a database another test has
installed it in.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest

from l9_graphite_memory.adapters import NullProjection, PostgresRecordStore
from l9_graphite_memory.adapters.postgres_store import (
    _SEARCH_LEXICAL_PREFILTER,
    _TRIGRAM_INDEXES,
    _like_substring_pattern,
)
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import postgres_test_dsn

_MARKER = "Quantum Cobalt Ledger acceptance marker"
_INDEX_NAMES = {name for name, _ in _TRIGRAM_INDEXES}


def _admin(dsn: str):
    import psycopg2

    connection = psycopg2.connect(dsn)
    connection.autocommit = True
    return connection


@pytest.fixture
def scratch_dsn() -> Iterator[str]:
    """A DSN for a database created for this test and dropped after it."""

    import psycopg2.extensions
    import psycopg2.sql

    base = postgres_test_dsn()
    name = f"l9_trgm_{uuid.uuid4().hex[:16]}"
    admin = _admin(base)
    try:
        with admin.cursor() as cursor:
            cursor.execute(
                psycopg2.sql.SQL("CREATE DATABASE {}").format(psycopg2.sql.Identifier(name))
            )
        yield psycopg2.extensions.make_dsn(base, dbname=name)
    finally:
        with admin.cursor() as cursor:
            cursor.execute(
                psycopg2.sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    psycopg2.sql.Identifier(name)
                )
            )
        admin.close()


def _indexes(dsn: str) -> set[str]:
    connection = _admin(dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'memory_records'")
            return {row[0] for row in cursor.fetchall()}
    finally:
        connection.close()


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


def _search_contents(dsn: str, principal: MemoryPrincipal) -> list[str]:
    service = MemoryService(PostgresRecordStore(dsn), NullProjection())
    service.initialize()
    try:
        _write(service, principal, _MARKER)
        for index in range(45):
            _write(service, principal, f"routine hook heartbeat {index}")
        receipt = service.search(
            principal, MemorySearchRequest(query=_MARKER, namespaces=("repo-a",), limit=2)
        )
        return [hit.record.content for hit in receipt.hits]
    finally:
        service.store.close()


def test_absent_extension_creates_no_index_and_search_still_works(
    scratch_dsn: str, principal: MemoryPrincipal
) -> None:
    store = PostgresRecordStore(scratch_dsn)
    try:
        store.initialize()
    finally:
        store.close()
    assert not (_indexes(scratch_dsn) & _INDEX_NAMES)
    assert _search_contents(scratch_dsn, principal) == [_MARKER]


def test_present_extension_creates_indexes_that_serve_the_prefilter(
    scratch_dsn: str, principal: MemoryPrincipal
) -> None:
    admin = _admin(scratch_dsn)
    try:
        with admin.cursor() as cursor:
            cursor.execute("CREATE EXTENSION pg_trgm")
    finally:
        admin.close()
    store = PostgresRecordStore(scratch_dsn)
    try:
        store.initialize()
        # Initialization is idempotent with the indexes in place.
        store.initialize()
    finally:
        store.close()
    assert _INDEX_NAMES <= _indexes(scratch_dsn)
    assert _search_contents(scratch_dsn, principal) == [_MARKER]

    # The store's own fragment, planned with scans other than bitmap disabled:
    # the plan must reach the trigram indexes.
    patterns = [_like_substring_pattern("cobalt"), _like_substring_pattern("ledger")]
    connection = _admin(scratch_dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET enable_seqscan = off")
            cursor.execute("SET enable_indexscan = off")
            cursor.execute(
                "EXPLAIN SELECT record_id FROM memory_records WHERE true"
                + _SEARCH_LEXICAL_PREFILTER,
                (patterns, patterns),
            )
            plan = "\n".join(row[0] for row in cursor.fetchall())
    finally:
        connection.close()
    assert "Bitmap Index Scan on idx_records_content_trgm" in plan
    assert "Bitmap Index Scan on idx_records_assertion_trgm" in plan


@pytest.mark.parametrize(
    ("needle", "haystack", "contains"),
    [
        ("cobalt", "quantum cobalt ledger", True),
        ("a_b", "xa_by", True),
        ("a_b", "xaZby", False),
        ("50%", "at 50% load", True),
        ("50%", "at 50 load", False),
        ("c:\\d", "path c:\\d here", True),
        ("c:\\d", "path c:d here", False),
    ],
)
def test_like_pattern_is_exact_substring_containment(
    needle: str, haystack: str, contains: bool
) -> None:
    # LIKE with the escaped pattern answers exactly what strpos(...) > 0 did.
    connection = _admin(postgres_test_dsn())
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT %s LIKE %s, strpos(%s, %s) > 0",
                (haystack, _like_substring_pattern(needle), haystack, needle),
            )
            like, strpos = cursor.fetchone()
    finally:
        connection.close()
    assert like is contains
    assert strpos is contains
