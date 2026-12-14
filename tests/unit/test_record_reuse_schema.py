# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_record_reuse_schema.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.8
#   updated: 2026-12-13

"""memory.record_reuse advertises MemoryReuseEvent's required fields (#343)."""

from __future__ import annotations

from l9_graphite_memory.contracts.generated_data import REUSE_ATTRIBUTION_FIELDS, MemoryReuseEvent
from l9_graphite_memory.mcp_tools import tool_definitions


def test_record_reuse_advertised_required_fields_match_the_model() -> None:
    schema = next(item for item in tool_definitions() if item["name"] == "memory.record_reuse")[
        "inputSchema"
    ]
    event = schema["properties"]["event"]
    advertised = set(event.get("required") or [])
    model_required = {
        name for name, field in MemoryReuseEvent.model_fields.items() if field.is_required()
    }
    assert advertised == model_required
    assert {"event_id", "record_id", "outcome"} <= advertised
    for name in REUSE_ATTRIBUTION_FIELDS:
        assert name in event["properties"]
