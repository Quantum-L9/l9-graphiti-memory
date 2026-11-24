# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_10.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-10: root packets carry explicit node-level RoutingProvenance.

Decision (ADR-026 amendment, 2026-11-22): ``RoutingProvenance`` fits without a
breaking change, because the factory attaches exactly the value the SDK would
default to for a node origin (packet.py ``_default_provenance``), so Gate
receives the same packet. It has no principal slot (``extra="forbid"``), so
per-agent authority does not cross the boundary.

Red on 16491ab: the factory passed no ``provenance`` to
``create_transport_packet``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel, ConfigDict

from l9_graphite_memory.contracts import MemorySearchRequest
from l9_graphite_memory.integrations import transport_packet
from l9_graphite_memory.integrations.constellation import SearchMemoryIntent
from l9_graphite_memory.integrations.transport_packet import CanonicalTransportPacketFactory

# --- SDK-free stand-ins for constellation_node_sdk.TransportPacket ---------------
# The shapes mirror constellation-node-sdk 1.0.1 @ a770e85 (transport/packet.py,
# transport/models.py): header ids, TransportLineage(root_id, parent_id,
# generation), and derive() advancing lineage while preserving trace and
# correlation. The SDK is not installed in CI, so these tests do not import it.


@dataclass(frozen=True)
class _Header:
    packet_id: UUID
    trace_id: str
    correlation_id: str | None
    causation_id: UUID | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True)
class _Lineage:
    root_id: UUID
    parent_id: UUID | None = None
    generation: int = 0


@dataclass(frozen=True)
class _Packet:
    header: _Header
    payload: Any
    lineage: _Lineage

    def derive(self, *, action: str, payload: dict[str, Any]) -> _Packet:
        child_id = uuid4()
        return _Packet(
            header=_Header(
                packet_id=child_id,
                trace_id=self.header.trace_id,
                correlation_id=self.header.correlation_id,
                causation_id=self.header.packet_id,
                idempotency_key=self.header.idempotency_key,
            ),
            payload=payload,
            lineage=_Lineage(
                root_id=self.lineage.root_id,
                parent_id=self.header.packet_id,
                generation=self.lineage.generation + 1,
            ),
        )


def _root(trace_id: str = "trace-l3", *, payload: Any = None) -> _Packet:
    packet_id = uuid4()
    return _Packet(
        header=_Header(packet_id=packet_id, trace_id=trace_id, correlation_id=str(packet_id)),
        payload=payload if payload is not None else {"operation": "memory.search"},
        lineage=_Lineage(root_id=packet_id),
    )


def _response(
    request: _Packet,
    payload: Any,
    *,
    correlation_id: str | None = None,
    causation_id: UUID | None = None,
) -> _Packet:
    packet_id = uuid4()
    return _Packet(
        header=_Header(
            packet_id=packet_id,
            trace_id=request.header.trace_id,
            correlation_id=(
                request.header.correlation_id if correlation_id is None else correlation_id
            ),
            causation_id=causation_id,
        ),
        payload=payload,
        lineage=_Lineage(root_id=packet_id),
    )


class _RoutingProvenance(BaseModel):
    """Field-for-field copy of the SDK model at a770e85 (transport/provenance.py)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    origin_kind: str
    requested_action: str
    resolved_by_gate: bool = False
    route_kind: str | None = None
    original_source_node: str | None = None


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> _Packet:
        self.calls.append(kwargs)
        return _root(kwargs["trace_id"], payload=kwargs["payload"])


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()
    monkeypatch.setattr(
        transport_packet, "load_authoritative_transport", lambda: (_Packet, recorder, "1.0.1")
    )
    monkeypatch.setattr(
        transport_packet, "_routing_provenance_type", lambda: _RoutingProvenance, raising=False
    )
    return recorder


def _intent() -> SearchMemoryIntent:
    return SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",)))


def test_node_factory_attaches_node_routing_provenance(recorder: _Recorder) -> None:
    factory = CanonicalTransportPacketFactory(tenant="quantum-l9", local_node="Memory-Node")
    factory.create(payload=_intent(), trace_id="trace-1")
    provenance = recorder.calls[0]["provenance"]
    # Value-identical to the SDK default for source_node="memory-node".
    assert provenance == _RoutingProvenance(
        origin_kind="node",
        requested_action="memory.search",
        resolved_by_gate=False,
        original_source_node="memory-node",
    )
    assert set(type(provenance).model_fields) == {
        "origin_kind",
        "requested_action",
        "resolved_by_gate",
        "route_kind",
        "original_source_node",
    }


def test_factory_without_local_node_keeps_the_sdk_default(recorder: _Recorder) -> None:
    factory = CanonicalTransportPacketFactory(tenant="quantum-l9")
    factory.create(payload=_intent(), trace_id="trace-1")
    assert "provenance" not in recorder.calls[0]
