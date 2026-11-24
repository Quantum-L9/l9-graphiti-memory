# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_06.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-06: the request's idempotency key rides the root packet.

Red on 16491ab: ``CanonicalTransportPacketFactory.create`` never passed
``idempotency_key`` to ``create_transport_packet``, so a retried write reached
Gate with nothing to de-duplicate it by. ``packet_id`` stays a fresh uuid4 per
create (SDK :264), so the key, never the packet id, is the de-duplication
handle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.contracts import (
    MemoryClass,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.integrations import transport_packet
from l9_graphite_memory.integrations.constellation import IngestMemoryIntent, SearchMemoryIntent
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


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> _Packet:
        self.calls.append(kwargs)
        packet = _root(kwargs["trace_id"], payload=kwargs["payload"])
        return _Packet(
            header=_Header(
                packet_id=packet.header.packet_id,
                trace_id=packet.header.trace_id,
                correlation_id=packet.header.correlation_id,
                idempotency_key=kwargs.get("idempotency_key"),
            ),
            payload=packet.payload,
            lineage=packet.lineage,
        )


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()
    monkeypatch.setattr(
        transport_packet, "load_authoritative_transport", lambda: (_Packet, recorder, "1.0.1")
    )
    monkeypatch.setattr(transport_packet, "_routing_provenance_type", lambda: None, raising=False)
    return recorder


def _write(key: str | None) -> IngestMemoryIntent:
    return IngestMemoryIntent(
        request=MemoryWriteRequest(
            namespace="repo",
            memory_class=MemoryClass.OBSERVATION,
            content="fact",
            provenance=Provenance(source="test", source_id="t-1"),
            idempotency_key=key,
        )
    )


def test_write_idempotency_key_is_on_the_packet(recorder: _Recorder) -> None:
    factory = CanonicalTransportPacketFactory(tenant="quantum-l9")
    first = factory.create(payload=_write("op-1"), trace_id="trace-1")
    retry = factory.create(payload=_write("op-1"), trace_id="trace-1")
    assert [call.get("idempotency_key") for call in recorder.calls] == ["op-1", "op-1"]
    assert first.canonical_packet.header.idempotency_key == "op-1"
    # De-duplication is by key: the packet id is new on every create.
    assert first.packet_id != retry.packet_id


def test_request_without_a_key_sends_none(recorder: _Recorder) -> None:
    factory = CanonicalTransportPacketFactory(tenant="quantum-l9")
    factory.create(payload=_write(None), trace_id="trace-1")
    factory.create(
        payload=SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",))),
        trace_id="trace-1",
    )
    assert all("idempotency_key" not in call for call in recorder.calls)
