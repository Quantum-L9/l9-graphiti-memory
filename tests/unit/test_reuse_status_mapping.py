# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_reuse_status_mapping.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-06

"""``record_reuse`` must not report a non-RECORDED write as ``recorded``.

A reuse-event write passes through ``MemoryService.write``, so its receipt can
carry any terminal :class:`WriteStatus` -- admitted, duplicate, quarantined,
rejected or superseded. Reporting a quarantined write as ``recorded`` overstates
what is durably available: the event was held for review, not admitted. This
suite pins the mapping at the service boundary so an over-optimistic
default can never silently reappear.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from l9_graphite_memory.services.generated_data import GeneratedDataService


class _FakeMemory:
    """A store-shaped double that returns a chosen terminal write status."""

    def __init__(self, write_status: str) -> None:
        self.write_status = write_status
        self.last_request = None

    def get(self, principal, record_id):
        # The reuse event inherits the referenced record's namespace.
        return SimpleNamespace(namespace="repository/Quantum-L9/example")

    def write(self, principal, request):
        self.last_request = request
        return SimpleNamespace(
            status=SimpleNamespace(value=self.write_status),
            record_id=uuid4() if self.write_status != "rejected" else None,
            receipt_id=uuid4(),
        )


class _MissingRecordMemory:
    def get(self, principal, record_id):
        return None


def _reuse_payload() -> dict:
    return {
        "event_id": "reuse-event-001",
        "record_id": str(uuid4()),
        "outcome": "accelerated_execution",
        "body": {},
    }


@pytest.mark.parametrize(
    ("write_status", "expected_reuse_status"),
    [
        ("admitted", "recorded"),
        ("duplicate", "duplicate"),
        ("quarantined", "quarantined"),
        ("rejected", "rejected"),
        ("superseded", "recorded"),
    ],
)
def test_record_reuse_maps_terminal_write_statuses_without_overclaiming(
    write_status: str, expected_reuse_status: str
) -> None:
    principal = SimpleNamespace(agent_id="agent-001")
    service = GeneratedDataService(_FakeMemory(write_status))
    result = service.record_reuse(principal, _reuse_payload())
    assert result.status.value == expected_reuse_status


def test_record_reuse_rejects_a_missing_record() -> None:
    principal = SimpleNamespace(agent_id="agent-001")
    result = GeneratedDataService(_MissingRecordMemory()).record_reuse(
        principal, _reuse_payload()
    )
    assert result.status.value == "rejected"
    assert result.reason == "record not found"
