# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/test_l1_pg_conninfo.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-11-22

"""A2-L1-07: the PostgreSQL test store binds its schema for every DSN form.

``make_postgres_store`` once appended ``options=-csearch_path=...`` to the DSN
as text. That is only valid for the keyword form: after a URI
(``postgresql://...``) libpq folds the suffix into the database name, so a
URI-form run produced a connection error instead of proof. A keyword DSN that
already carried ``options`` lost them, because a repeated keyword replaces the
earlier one. These cases run against a real PostgreSQL and derive both DSN
forms from the configured test DSN, so the regression is proven whichever form
the operator supplies.
"""

from __future__ import annotations

import os
from urllib.parse import quote, urlencode

import pytest

from tests.conftest import (
    POSTGRES_DSN_ENV,
    make_postgres_store,
    postgres_test_dsn,
    schema_bound_dsn,
)

_URI_AUTHORITY_KEYS = ("user", "password", "host", "port", "dbname")


def _keyword_form(dsn: str) -> str:
    import psycopg2.extensions

    return psycopg2.extensions.make_dsn(**psycopg2.extensions.parse_dsn(dsn))


def _uri_form(dsn: str) -> str:
    import psycopg2.extensions

    params = psycopg2.extensions.parse_dsn(dsn)
    userinfo = ""
    if "user" in params:
        userinfo = quote(params["user"], safe="")
        if "password" in params:
            userinfo += ":" + quote(params["password"], safe="")
        userinfo += "@"
    host = params.get("host", "")
    if host.startswith("/"):
        # A socket directory is not a URI authority; libpq takes it as a
        # query parameter instead.
        authority = ""
    else:
        authority = host
        if "port" in params:
            authority += f":{params['port']}"
    query = {key: value for key, value in params.items() if key not in _URI_AUTHORITY_KEYS}
    if host.startswith("/"):
        query["host"] = host
        if "port" in params:
            query["port"] = params["port"]
    uri = f"postgresql://{userinfo}{authority}/{quote(params.get('dbname', ''), safe='')}"
    return f"{uri}?{urlencode(query)}" if query else uri


def _with_options(dsn: str, options: str) -> str:
    import psycopg2.extensions

    return psycopg2.extensions.make_dsn(dsn, options=options)


def _bound_settings(store) -> tuple[str, str]:
    with store._cursor() as cursor:
        cursor.execute("SELECT current_schema() AS schema, current_setting('work_mem') AS work_mem")
        row = cursor.fetchone()
    return str(row["schema"]), str(row["work_mem"])


@pytest.fixture(params=("keyword", "uri"))
def dsn_form(request, monkeypatch) -> str:
    """Point the test DSN at one form of the configured database."""

    base = postgres_test_dsn()
    form = _keyword_form(base) if request.param == "keyword" else _uri_form(base)
    monkeypatch.setenv(POSTGRES_DSN_ENV, form)
    return request.param


def test_derived_forms_name_the_same_database() -> None:
    """The two forms under test differ only in spelling, never in target."""

    import psycopg2.extensions

    base = postgres_test_dsn()
    keyword = psycopg2.extensions.parse_dsn(_keyword_form(base))
    uri = psycopg2.extensions.parse_dsn(_uri_form(base))
    assert keyword == uri
    assert _uri_form(base).startswith("postgresql://")
    assert not _keyword_form(base).startswith("postgresql://")


def test_store_binds_its_isolated_schema(dsn_form: str) -> None:
    store = make_postgres_store()
    try:
        schema, _ = _bound_settings(store)
        assert schema == store.test_schema
        store.initialize()
        # Tables land in the isolated schema, not the database default.
        with store._cursor() as cursor:
            cursor.execute(
                "SELECT count(*) AS n FROM information_schema.tables "
                "WHERE table_schema = %s AND table_name = 'memory_records'",
                (store.test_schema,),
            )
            assert cursor.fetchone()["n"] == 1
    finally:
        store.close()


def test_second_client_binds_the_same_schema(dsn_form: str) -> None:
    first = make_postgres_store()
    second = make_postgres_store(first.test_schema)
    try:
        assert _bound_settings(first)[0] == _bound_settings(second)[0] == first.test_schema
    finally:
        first.close()
        second.close()


def test_existing_options_are_kept_beside_the_search_path(dsn_form: str, monkeypatch) -> None:
    """Options the operator set survive; the search path is added, not swapped in."""

    monkeypatch.setenv(
        POSTGRES_DSN_ENV, _with_options(os.environ[POSTGRES_DSN_ENV], "-cwork_mem=7MB")
    )
    store = make_postgres_store()
    try:
        schema, work_mem = _bound_settings(store)
        assert schema == store.test_schema
        assert work_mem == "7MB"
    finally:
        store.close()


def test_schema_bound_dsn_keeps_every_other_parameter() -> None:
    import psycopg2.extensions

    for base in (_keyword_form(postgres_test_dsn()), _uri_form(postgres_test_dsn())):
        original = psycopg2.extensions.parse_dsn(base)
        bound = psycopg2.extensions.parse_dsn(schema_bound_dsn(base, "l9_probe"))
        bound_options = bound.pop("options")
        assert bound_options == "-csearch_path=l9_probe"
        original.pop("options", None)
        assert bound == original
