# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_legacy_upcast_determinism.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""Legacy upcasts are deterministic: no clock, no random identity on read (MEM-I3b).

ADR-029 amendment 2026-12-08 (MEM15). An upcaster runs on every store read of a
legacy row, so it must not read the clock or a random source:

- the same raw row upcast under two different frozen clocks is byte-identical;
- a row with no event time takes ``valid_from`` from its persisted
  ``created_at`` (or ``recorded_at``), and ``source_observed_at`` is null;
- a row with neither an event time nor a persisted timestamp is refused;
- an id-less row's derived ``record_id`` is stable across reads and distinct
  across rows.

The clock is frozen by replacing ``datetime`` in ``contracts.temporal``, the
module every model clock default (``utc_now``) reads.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid5

import pytest

from l9_graphite_memory.contracts import temporal
from l9_graphite_memory.errors import UnsupportedSchemaVersion
from l9_graphite_memory.schema import schema_registry, upcasters

NAMESPACE = "repo-a"
CREATED = datetime(2021, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
EVENT = datetime(2019, 3, 14, 15, 9, 26, tzinfo=timezone.utc)
CLOCK_ONE = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
CLOCK_TWO = datetime(2031, 7, 1, 23, 59, tzinfo=timezone.utc)


@contextmanager
def frozen_clock(at: datetime, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return at if tz is None else at.astimezone(tz)

    with monkeypatch.context() as patch:
        patch.setattr(temporal, "datetime", _Frozen)
        assert temporal.utc_now() == at
        yield


def _read_twice(raw: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    outputs: list[str] = []
    for clock in (CLOCK_ONE, CLOCK_TWO):
        with frozen_clock(clock, monkeypatch):
            upcast = schema_registry.upcast(deepcopy(raw))
            record = schema_registry.read_record(deepcopy(raw))
        outputs.append(
            json.dumps(upcast, sort_keys=True, default=str) + "\n" + record.model_dump_json()
        )
    return outputs[0], outputs[1]


LEGACY_ROWS: dict[str, dict[str, Any]] = {
    "episode-event-time": {
        "episode_body": "the rollback runbook restores the release",
        "group_id": NAMESPACE,
        "reference_time": EVENT.isoformat(),
        "created_at": CREATED.isoformat(),
    },
    "episode-no-event-time": {
        "episode_body": "a legacy lesson with only a creation time",
        "group_id": NAMESPACE,
        "created_at": CREATED.isoformat(),
    },
    "episode-event-time-only": {
        "episode_body": "a legacy lesson with only an event time",
        "group_id": NAMESPACE,
        "timestamp": EVENT.isoformat(),
    },
    "v1-created-at": {
        "content": "a legacy v1 fact",
        "namespace": NAMESPACE,
        "created_at": CREATED.isoformat(),
    },
    "v1-nested-partial": {
        "content": "a legacy v1 fact with a partial temporal",
        "namespace": NAMESPACE,
        "temporal": {"valid_from": EVENT.isoformat()},
    },
}


@pytest.mark.parametrize("name", sorted(LEGACY_ROWS))
def test_two_upcasts_under_different_clocks_are_byte_identical(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _read_twice(LEGACY_ROWS[name], monkeypatch)
    assert first == second
    for clock in (CLOCK_ONE, CLOCK_TWO):
        assert clock.isoformat() not in first


def test_upcasters_hold_no_clock_or_random_source() -> None:
    assert not hasattr(upcasters, "_now_iso")
    assert not hasattr(upcasters, "uuid4")
    assert not hasattr(upcasters, "datetime")


@pytest.mark.parametrize(
    "raw",
    [LEGACY_ROWS["episode-no-event-time"], LEGACY_ROWS["v1-created-at"]],
    ids=["episode", "v1"],
)
def test_no_event_time_takes_the_persisted_created_at_and_no_observation(
    raw: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    with frozen_clock(CLOCK_ONE, monkeypatch):
        record = schema_registry.read_record(deepcopy(raw))
    assert record.temporal.valid_from == CREATED
    assert record.temporal.recorded_at == CREATED
    assert record.temporal.source_observed_at is None
    assert record.created_at == CREATED
    assert record.provenance.tool == "legacy-migration"


def test_an_episode_with_recorded_at_only_uses_it(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = {
        "episode_body": "recorded only",
        "group_id": NAMESPACE,
        "recorded_at": CREATED.isoformat(),
    }
    with frozen_clock(CLOCK_ONE, monkeypatch):
        record = schema_registry.read_record(raw)
    assert record.temporal.valid_from == CREATED
    assert record.temporal.source_observed_at is None


def test_an_event_time_stays_the_valid_time_and_the_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with frozen_clock(CLOCK_ONE, monkeypatch):
        record = schema_registry.read_record(deepcopy(LEGACY_ROWS["episode-event-time"]))
    assert record.temporal.valid_from == EVENT
    assert record.temporal.source_observed_at == EVENT
    assert record.temporal.recorded_at == CREATED


@pytest.mark.parametrize(
    "raw",
    [
        {"episode_body": "no time at all", "group_id": NAMESPACE},
        {"content": "no time at all", "namespace": NAMESPACE},
        {"content": "no time at all", "namespace": NAMESPACE, "temporal": {}},
    ],
    ids=["episode", "v1", "v1-empty-temporal"],
)
def test_a_row_with_no_timestamp_at_all_is_refused(
    raw: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    with frozen_clock(CLOCK_ONE, monkeypatch), pytest.raises(UnsupportedSchemaVersion):
        schema_registry.read_record(raw)


def _derived_id(raw: dict[str, Any], monkeypatch: pytest.MonkeyPatch, clock: datetime) -> UUID:
    with frozen_clock(clock, monkeypatch):
        return schema_registry.read_record(deepcopy(raw)).record_id


@pytest.mark.parametrize("name", ["episode-no-event-time", "v1-created-at"])
def test_an_id_less_row_gets_the_same_derived_id_on_every_read(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = LEGACY_ROWS[name]
    assert "record_id" not in raw
    first = _derived_id(raw, monkeypatch, CLOCK_ONE)
    second = _derived_id(raw, monkeypatch, CLOCK_TWO)
    assert first == second
    assert first.version == 5


@pytest.mark.parametrize(
    ("change", "describe"),
    [
        (lambda raw: {**raw, "episode_body": raw["episode_body"] + " (revised)"}, "content"),
        (lambda raw: {**raw, "group_id": "repo-b"}, "group"),
    ],
    ids=["other-content", "other-group"],
)
def test_two_different_rows_get_different_derived_ids(
    change: Callable[[dict[str, Any]], dict[str, Any]],
    describe: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = LEGACY_ROWS["episode-no-event-time"]
    assert _derived_id(base, monkeypatch, CLOCK_ONE) != _derived_id(
        change(base), monkeypatch, CLOCK_ONE
    ), describe


def test_the_derived_id_is_uuid5_over_the_documented_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = LEGACY_ROWS["episode-no-event-time"]
    with frozen_clock(CLOCK_ONE, monkeypatch):
        record = schema_registry.read_record(deepcopy(raw))
    assert upcasters.LEGACY_RECORD_ID_NAMESPACE == UUID("1c2e358b-8a4e-5959-ae68-38478964c9be")
    assert record.record_id == uuid5(
        upcasters.LEGACY_RECORD_ID_NAMESPACE, f"{NAMESPACE}\n{record.original_digest}"
    )
    assert record.provenance.source_id == f"legacy-{record.record_id}"


def test_a_row_carrying_its_own_id_and_name_keeps_them(monkeypatch: pytest.MonkeyPatch) -> None:
    own = "6f1f8e0e-2f39-4a43-9a5d-2d8e7b0c1a11"
    raw = {**LEGACY_ROWS["episode-no-event-time"], "record_id": own, "name": "kept-name"}
    with frozen_clock(CLOCK_ONE, monkeypatch):
        record = schema_registry.read_record(raw)
    assert str(record.record_id) == own
    assert record.provenance.source_id == "kept-name"
