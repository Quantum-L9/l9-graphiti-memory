# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_v1_reader_shape.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.6
#   updated: 2026-12-08

"""Flat v1 rows read through the upcaster (MEM-I8, MEM15 Q2).

``v1_to_v2`` reads fourteen flat keys that are not ``MemoryRecord`` fields
(``V1_FLAT_KEYS``) and used to leave them in place, so every flat v1 row was
refused as carrying extra fields. They are now consumed and retained in
``metadata.legacy_payload``. The #291 guarantees hold: no clock, no random
source, and refusal of a row with no persisted timestamp. A flat
``reference_time`` or ``timestamp`` is not a v1 field and is still refused.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

import pytest

from l9_graphite_memory.contracts import MemoryClass, temporal
from l9_graphite_memory.errors import UnsupportedSchemaVersion
from l9_graphite_memory.schema import schema_registry
from l9_graphite_memory.schema.upcasters import V1_FLAT_KEYS

CREATED = datetime(2021, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
EVENT = datetime(2019, 3, 14, 15, 9, 26, tzinfo=timezone.utc)
UNTIL = datetime(2024, 1, 1, tzinfo=timezone.utc)
CLOCKS = (
    datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc),
    datetime(2031, 7, 1, 23, 59, tzinfo=timezone.utc),
)

#: Every flat key v1_to_v2 consumes, in one row.
FULL_FLAT_ROW: dict[str, Any] = {
    "body": "the rollback runbook restores the release",
    "group_id": "repo-a",
    "kind": "decision",
    "valid_from": EVENT.isoformat(),
    "valid_to": UNTIL.isoformat(),
    "recorded_at": CREATED.isoformat(),
    "source_observed_at": EVENT.isoformat(),
    "superseded_at": None,
    "source": "legacy-l9",
    "source_id": "legacy-42",
    "agent_id": "legacy-agent",
    "session_id": "session-7",
    "repository": "Quantum-L9/example",
    "confidence_score": 0.8,
}

#: One shape per flat key: a minimal readable row plus that key.
_MINIMAL: dict[str, Any] = {"content": "a legacy v1 fact", "created_at": CREATED.isoformat()}
_ONE_KEY_VALUES: dict[str, Any] = {
    "body": "a legacy v1 body",
    "group_id": "repo-a",
    "kind": "decision",
    "valid_from": EVENT.isoformat(),
    "valid_to": UNTIL.isoformat(),
    "recorded_at": CREATED.isoformat(),
    "source_observed_at": EVENT.isoformat(),
    "superseded_at": None,
    "source": "legacy-l9",
    "source_id": "legacy-42",
    "agent_id": "legacy-agent",
    "session_id": "session-7",
    "repository": "Quantum-L9/example",
    "confidence_score": 0.8,
}


def test_the_consumed_keys_are_exactly_the_shape_table() -> None:
    assert set(V1_FLAT_KEYS) == set(_ONE_KEY_VALUES) == set(FULL_FLAT_ROW)


@pytest.mark.parametrize("key", V1_FLAT_KEYS)
def test_each_flat_v1_key_now_reads(key: str) -> None:
    raw = {**_MINIMAL, key: _ONE_KEY_VALUES[key]}
    record = schema_registry.read_record(raw)
    assert record.metadata["legacy_payload"] == {key: _ONE_KEY_VALUES[key]}
    for flat in V1_FLAT_KEYS:
        assert flat not in record.model_dump()


def test_a_full_flat_v1_row_maps_every_key() -> None:
    record = schema_registry.read_record(deepcopy(FULL_FLAT_ROW))
    assert record.namespace == "repo-a"
    assert record.memory_class is MemoryClass.DECISION
    assert record.content == FULL_FLAT_ROW["body"]
    assert record.temporal.valid_from == EVENT
    assert record.temporal.valid_to == UNTIL
    assert record.temporal.recorded_at == CREATED
    assert record.temporal.source_observed_at == EVENT
    assert record.provenance.source == "legacy-l9"
    assert record.provenance.source_id == "legacy-42"
    assert record.provenance.source_agent_id == "legacy-agent"
    assert record.provenance.session_id == "session-7"
    assert record.provenance.repository == "Quantum-L9/example"
    assert record.provenance.tool == "legacy-migration"
    assert record.confidence.score == 0.8
    assert record.metadata["legacy_payload"] == FULL_FLAT_ROW


def test_a_flat_v1_row_reads_without_the_clock_or_a_random_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outputs = []
    for clock in CLOCKS:

        class _Frozen(datetime):
            @classmethod
            def now(cls, tz: Any = None, _at: datetime = clock) -> datetime:  # type: ignore[override]
                return _at if tz is None else _at.astimezone(tz)

        with monkeypatch.context() as patch:
            patch.setattr(temporal, "datetime", _Frozen)
            record = schema_registry.read_record(deepcopy(FULL_FLAT_ROW))
        outputs.append(record.model_dump_json())
    assert outputs[0] == outputs[1]
    for clock in CLOCKS:
        assert clock.isoformat() not in outputs[0]
    assert json.loads(outputs[0])["record_id"] == json.loads(outputs[1])["record_id"]


def test_a_flat_v1_row_with_no_persisted_timestamp_is_still_refused() -> None:
    raw = {
        key: value
        for key, value in FULL_FLAT_ROW.items()
        if key not in {"valid_from", "recorded_at"}
    }
    with pytest.raises(UnsupportedSchemaVersion, match="no event time"):
        schema_registry.read_record(raw)


@pytest.mark.parametrize("key", ["reference_time", "timestamp"])
def test_a_flat_reference_time_is_not_a_v1_event_time_and_is_refused(key: str) -> None:
    raw = {**_MINIMAL, key: EVENT.isoformat()}
    with pytest.raises(ValueError, match=key):
        schema_registry.read_record(raw)


def test_a_flat_v1_row_without_metadata_gains_only_the_legacy_payload() -> None:
    raw = {**_MINIMAL, "kind": "decision", "metadata": {"kept": True}}
    record = schema_registry.read_record(raw)
    assert record.metadata == {"kept": True, "legacy_payload": {"kind": "decision"}}
