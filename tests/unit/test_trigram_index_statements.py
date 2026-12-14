# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_trigram_index_statements.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.9
#   updated: 2026-12-14

"""The trigram index statements keep their composition (MEM-REL-SQLFORM-3410).

``_ensure_trigram_indexes`` composes each ``CREATE INDEX`` before executing it
(the store's compose-then-execute form, as for ``drop_primary``). This pins the
executed statements to the exact ``psycopg2.sql`` compositions #337 shipped,
so the form change cannot change what PostgreSQL receives. No database: a
recording cursor answers the extension probe and captures every statement.
"""

from __future__ import annotations

from typing import Any

import pytest

sql = pytest.importorskip("psycopg2.sql")

from l9_graphite_memory.adapters.postgres_store import (
    _FOLD_ARM,
    _FOLD_INDEX,
    _TRIGRAM_INDEXES,
    PostgresRecordStore,
)


class _RecordingCursor:
    def __init__(self) -> None:
        self.statements: list[Any] = []

    def execute(self, statement: Any, *args: Any) -> None:
        self.statements.append(statement)

    def fetchone(self) -> dict[str, str]:
        return {"schema": "extensions"}


def test_trigram_index_statements_are_the_shipped_compositions() -> None:
    cursor = _RecordingCursor()
    store = PostgresRecordStore.__new__(PostgresRecordStore)

    assert store._ensure_trigram_indexes(cursor) is True

    opclass = sql.SQL("{}.gin_trgm_ops").format(sql.Identifier("extensions"))
    expected_indexes = [
        sql.SQL("CREATE INDEX IF NOT EXISTS {} ON memory_records USING gin (({}) {})").format(
            sql.Identifier(name), sql.SQL(expression), opclass
        )
        for name, expression in _TRIGRAM_INDEXES
    ]
    expected_fold = sql.SQL(
        "CREATE INDEX IF NOT EXISTS {} ON memory_records (recorded_at) WHERE {}"
    ).format(sql.Identifier(_FOLD_INDEX), sql.SQL(_FOLD_ARM))

    executed = cursor.statements
    assert executed[1] == "SAVEPOINT l9_trigram_indexes"
    assert executed[2 : 2 + len(expected_indexes)] == expected_indexes
    assert executed[2 + len(expected_indexes)] == expected_fold
    assert executed[-1] == "RELEASE SAVEPOINT l9_trigram_indexes"
    assert len(executed) == 2 + len(expected_indexes) + 2
