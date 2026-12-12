# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_mem_pg_settings.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-12

"""MEM-PG-SETTINGS: the PostgreSQL bounds are settings, not only constructor arguments.

MEM-PG-PREFILTER and MEM-FIX-CARRY bounded the store's connect, lock and
search-read waits through ``PostgresRecordStore`` keyword arguments, and the
factory passed only ``statement_timeout_ms`` (ADR-039 follow-up). These tests
prove the three bounds load from ``L9_MEMORY_POSTGRES_*``, reach the store
through ``build_store``, are refused below their floor, and keep the store's
defaults when unset.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from l9_graphite_memory.adapters import factory
from l9_graphite_memory.adapters.postgres_store import (
    DEFAULT_CONNECT_TIMEOUT_S,
    DEFAULT_LOCK_TIMEOUT_MS,
    DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS,
    DEFAULT_STARTUP_LOCK_TIMEOUT_MS,
)
from l9_graphite_memory.config.loader import load_settings
from l9_graphite_memory.errors import ConfigurationError

_ENV = {
    "connect": "L9_MEMORY_POSTGRES_CONNECT_TIMEOUT_S",
    "lock": "L9_MEMORY_POSTGRES_LOCK_TIMEOUT_MS",
    "search": "L9_MEMORY_POSTGRES_SEARCH_STATEMENT_TIMEOUT_MS",
    "startup": "L9_MEMORY_POSTGRES_STARTUP_LOCK_TIMEOUT_MS",
}


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    monkeypatch.delenv("L9_MEMORY_CONFIG", raising=False)
    for name in (*_ENV.values(), "L9_MEMORY_POSTGRES_STATEMENT_TIMEOUT_MS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    return monkeypatch


def test_defaults_are_the_store_defaults(isolated_env: pytest.MonkeyPatch) -> None:
    settings = load_settings()
    assert settings.postgres_connect_timeout_s == DEFAULT_CONNECT_TIMEOUT_S
    assert settings.postgres_lock_timeout_ms == DEFAULT_LOCK_TIMEOUT_MS
    assert settings.postgres_search_statement_timeout_ms == DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS
    assert settings.postgres_startup_lock_timeout_ms == DEFAULT_STARTUP_LOCK_TIMEOUT_MS
    assert settings.postgres_statement_timeout_ms == 30_000


def test_environment_values_reach_the_store(
    isolated_env: pytest.MonkeyPatch,
) -> None:
    isolated_env.setenv("L9_MEMORY_STORE_BACKEND", "postgres")
    isolated_env.setenv("L9_MEMORY_POSTGRES_DSN", "host=127.0.0.1 port=1 dbname=unused user=unused")
    isolated_env.setenv("L9_MEMORY_POSTGRES_STATEMENT_TIMEOUT_MS", "20000")
    isolated_env.setenv(_ENV["connect"], "7")
    isolated_env.setenv(_ENV["lock"], "4321")
    isolated_env.setenv(_ENV["search"], "6000")
    isolated_env.setenv(_ENV["startup"], "120000")
    settings = load_settings()

    captured: dict[str, object] = {}

    class _Recorder:
        def __init__(self, dsn: str, **bounds: int) -> None:
            captured["dsn"] = dsn
            captured.update(bounds)

        def initialize(self) -> None:
            raise _Stop

    class _Stop(Exception):
        pass

    # build_store constructs the store, then initializes it; the recorder stops
    # at initialize, so no database is touched.
    from l9_graphite_memory.adapters import postgres_store

    isolated_env.setattr(postgres_store, "PostgresRecordStore", _Recorder)
    with pytest.raises(_Stop):
        factory.build_store(settings)
    assert captured == {
        "dsn": "host=127.0.0.1 port=1 dbname=unused user=unused",
        "statement_timeout_ms": 20_000,
        "connect_timeout_s": 7,
        "lock_timeout_ms": 4_321,
        "search_statement_timeout_ms": 6_000,
        "startup_lock_timeout_ms": 120_000,
    }


@pytest.mark.parametrize(
    ("bound", "value"),
    [
        ("connect", "0"),
        ("connect", "-1"),
        ("lock", "0"),
        ("lock", "99"),
        ("search", "0"),
        ("search", "999"),
        ("connect", "ten"),
        ("connect", "301"),
        ("lock", "600001"),
        ("search", "600001"),
        ("startup", "0"),
        ("startup", "999"),
        ("startup", "3600001"),
    ],
)
def test_unbounded_or_invalid_values_are_refused(
    isolated_env: pytest.MonkeyPatch, bound: str, value: str
) -> None:
    isolated_env.setenv(_ENV[bound], value)
    with pytest.raises(ConfigurationError):
        load_settings()


def test_each_bound_is_independent(isolated_env: pytest.MonkeyPatch) -> None:
    # Setting one bound leaves the others at the store defaults.
    isolated_env.setenv(_ENV["lock"], "2500")
    settings = load_settings()
    assert settings.postgres_lock_timeout_ms == 2_500
    assert settings.postgres_connect_timeout_s == DEFAULT_CONNECT_TIMEOUT_S
    assert settings.postgres_search_statement_timeout_ms == DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS
    assert settings.postgres_startup_lock_timeout_ms == DEFAULT_STARTUP_LOCK_TIMEOUT_MS
    assert settings.postgres_statement_timeout_ms == 30_000


def test_a_config_file_without_the_new_settings_still_loads(
    isolated_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = tmp_path / "memory.yaml"
    config.write_text("postgres_statement_timeout_ms: 20000\n", encoding="utf-8")
    settings = load_settings(config)
    assert settings.postgres_statement_timeout_ms == 20_000
    assert settings.postgres_connect_timeout_s == DEFAULT_CONNECT_TIMEOUT_S
    assert settings.postgres_lock_timeout_ms == DEFAULT_LOCK_TIMEOUT_MS
    assert settings.postgres_search_statement_timeout_ms == DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS
    assert settings.postgres_startup_lock_timeout_ms == DEFAULT_STARTUP_LOCK_TIMEOUT_MS


def test_the_environment_overrides_the_config_file(
    isolated_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # defaults -> YAML -> environment, per bound.
    config = tmp_path / "memory.yaml"
    config.write_text(
        "postgres_lock_timeout_ms: 2000\npostgres_search_statement_timeout_ms: 4000\n",
        encoding="utf-8",
    )
    isolated_env.setenv(_ENV["lock"], "3000")
    settings = load_settings(config)
    assert settings.postgres_lock_timeout_ms == 3_000
    assert settings.postgres_search_statement_timeout_ms == 4_000
    assert settings.postgres_connect_timeout_s == DEFAULT_CONNECT_TIMEOUT_S


def test_an_out_of_range_value_in_the_config_file_is_refused(
    isolated_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = tmp_path / "memory.yaml"
    config.write_text("postgres_connect_timeout_s: 0\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_settings(config)
