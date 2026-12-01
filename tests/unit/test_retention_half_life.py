"""Retention class half-lives (ADR-040 amendment 2026-12-01, MEM-STATE-01 M-D)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from l9_graphite_memory.contracts import MemoryClass, MemoryRecord, Provenance, TemporalCoordinates
from l9_graphite_memory.curation import RetentionEngine, RetentionPolicy
from l9_graphite_memory.version import RETENTION_POLICY_VERSION

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_policy_version_names_the_class_half_life_change() -> None:
    assert RETENTION_POLICY_VERSION == "memory-retention/v3"
    assert RetentionPolicy().policy_version == RETENTION_POLICY_VERSION


@pytest.mark.parametrize("memory_class", [MemoryClass.DECISION, MemoryClass.CONSTRAINT])
def test_decisions_and_constraints_decay_over_two_years(memory_class: MemoryClass) -> None:
    policy = RetentionPolicy()
    assert policy.half_life_days(memory_class) == 730.0
    assert policy.half_life_days(memory_class) > policy.default_half_life_days


@pytest.mark.parametrize(
    ("memory_class", "days"),
    [
        (MemoryClass.EPISODIC, 30.0),
        (MemoryClass.OBSERVATION, 60.0),
        (MemoryClass.INSIGHT, 180.0),
        (MemoryClass.SEMANTIC, 365.0),
        (MemoryClass.META, 365.0),
        (MemoryClass.PROCEDURAL, 120.0),
        (MemoryClass.IDENTITY, 120.0),
        (MemoryClass.PREFERENCE, 120.0),
    ],
)
def test_other_classes_keep_their_half_lives(memory_class: MemoryClass, days: float) -> None:
    assert RetentionPolicy().half_life_days(memory_class) == days


def _record(memory_class: MemoryClass, age_days: float) -> MemoryRecord:
    recorded_at = NOW - timedelta(days=age_days)
    return MemoryRecord(
        tenant_id="tenant-a",
        namespace="repo-a",
        memory_class=memory_class,
        content="the release train merges bottom-up",
        provenance=Provenance(source="unit-test"),
        temporal=TemporalCoordinates(recorded_at=recorded_at),
        normalized_digest="a" * 64,
        original_digest="b" * 64,
        idempotency_key=f"k-{memory_class.value}-{age_days}",
        created_by="test",
    )


@pytest.mark.parametrize("memory_class", [MemoryClass.DECISION, MemoryClass.CONSTRAINT])
def test_a_two_year_old_decision_or_constraint_ranks_at_half_weight(
    memory_class: MemoryClass,
) -> None:
    policy = RetentionPolicy()
    assert policy.decay_score(_record(memory_class, 730.0), now=NOW) == pytest.approx(0.5)
    # Under the 120-day default it would have fallen below 2%.
    assert math.exp(-math.log(2) * 730.0 / 120.0) < 0.02


@pytest.mark.parametrize("memory_class", [MemoryClass.DECISION, MemoryClass.CONSTRAINT])
def test_the_half_life_changes_ranking_weight_not_archive_eligibility(
    memory_class: MemoryClass,
) -> None:
    record = _record(memory_class, 365.0)
    (decision,) = RetentionEngine().evaluate((record,), now=NOW)
    assert decision.action == "retain"
    assert decision.reason == "class is protected from automatic archive"
    assert decision.decay_score == pytest.approx(2**-0.5)
