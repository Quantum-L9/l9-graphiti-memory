# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_outbox_worker_resilience.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.4
#   updated: 2026-12-03

"""The continuous outbox worker survives a canonical-store outage.

In the GRAPH-ON carrier the worker runs beside the server and the container
stops when either exits, so a store error that ended the worker turned a
PostgreSQL restart into a container restart, and a failed start printed a
Python traceback (v3.4.3 release-container carrier smoke). These tests pin the
corrected behaviour without a database.
"""

from __future__ import annotations

import pytest

from l9_graphite_memory.errors import StoreConnectionError, StoreError
from l9_graphite_memory.services import outbox_worker
from l9_graphite_memory.services.outbox_worker import run_forever, store_refusal


class _Worker:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def run_once(self) -> dict[str, int]:
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else {"claimed": 0}
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome  # type: ignore[return-value]


def _outage() -> StoreConnectionError:
    return StoreConnectionError(
        "postgres connection failed (OperationalError): host=db-secret-host",
        driver_error="OperationalError",
    )


def test_a_store_outage_pauses_delivery_instead_of_ending_the_worker() -> None:
    worker = _Worker([_outage(), _outage(), {"claimed": 1}, {"claimed": 0}])
    pauses: list[float] = []
    run_forever(worker, 5.0, sleep=pauses.append, max_cycles=4)  # type: ignore[arg-type]
    assert worker.calls == 4
    # Backoff doubles while the store is down, then returns to the interval.
    assert pauses == [10.0, 20.0, 5.0, 5.0]


def test_the_backoff_is_capped() -> None:
    worker = _Worker([_outage() for _ in range(10)])
    pauses: list[float] = []
    run_forever(worker, 5.0, sleep=pauses.append, ceiling=60.0, max_cycles=10)  # type: ignore[arg-type]
    assert max(pauses) == 60.0


def test_an_unexpected_error_still_ends_the_worker() -> None:
    worker = _Worker([ValueError("a defect, not an outage")])
    with pytest.raises(ValueError):
        run_forever(worker, 5.0, sleep=lambda _: None, max_cycles=3)  # type: ignore[arg-type]


def test_the_refusal_names_the_failure_class_not_the_connection_values() -> None:
    text = store_refusal(_outage())
    assert "postgres connection failed (OperationalError)" in text
    assert "L9_MEMORY_POSTGRES_DSN" in text
    assert "db-secret-host" not in text


def test_a_failed_start_is_one_redacted_line_and_a_nonzero_exit(monkeypatch, capsys) -> None:
    def refuse(_settings: object) -> object:
        raise _outage()

    monkeypatch.setattr("sys.argv", ["l9-memory-worker"])
    monkeypatch.setattr("l9_graphite_memory.adapters.build_store", refuse)
    monkeypatch.setattr("l9_graphite_memory.secrets.load_secrets_sync", lambda: None)
    assert outbox_worker.main() == 70
    err = capsys.readouterr().err
    assert err.startswith("l9-memory-worker: cannot start: postgres connection failed")
    assert "Traceback" not in err
    assert "db-secret-host" not in err


def test_a_generic_store_error_is_redacted_too(monkeypatch) -> None:
    monkeypatch.setenv("L9_MEMORY_POSTGRES_DSN", "host=db-secret-host password=hunter2")
    text = store_refusal(StoreError("failure talking to host=db-secret-host password=hunter2"))
    assert text.startswith("canonical store failed:")
    assert "hunter2" not in text
