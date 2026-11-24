# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_03.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-03: receipt evidence is Gate's, and it is bound to the dispatched packet.

Red on 16491ab: the response correlation was copied but never compared, and
``receipt.packet_id`` was copied from the request, so the bridge's packet-id
check compared the request with itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.contracts import MemorySearchRequest
from l9_graphite_memory.errors import BoundaryAlignmentError, GateMalformedReceiptError
from l9_graphite_memory.integrations.constellation import GateMemoryBridge, SearchMemoryIntent
from l9_graphite_memory.integrations.gate_client import receipt_from_response
from l9_graphite_memory.integrations.transport_packet import CanonicalTransportPacket
from l9_graphite_memory.ports.constellation import GateDispatchReceipt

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


def test_correlation_mismatch_fails_closed() -> None:
    request = _root()
    response = _response(request, {"status": "accepted"}, correlation_id="someone-else")
    with pytest.raises(GateMalformedReceiptError, match="correlation_id"):
        receipt_from_response(request_packet=request, response_packet=response)


def test_missing_request_correlation_fails_closed() -> None:
    request = _root()
    request = _Packet(
        header=_Header(
            packet_id=request.header.packet_id,
            trace_id=request.header.trace_id,
            correlation_id=None,
        ),
        payload=request.payload,
        lineage=request.lineage,
    )
    with pytest.raises(GateMalformedReceiptError, match="correlation_id"):
        receipt_from_response(
            request_packet=request,
            response_packet=_response(request, {"status": "accepted"}, correlation_id="x"),
        )


def test_receipt_packet_id_is_the_response_packet_not_the_request() -> None:
    request = _root()
    response = _response(request, {"status": "accepted"}, causation_id=request.header.packet_id)
    receipt = receipt_from_response(request_packet=request, response_packet=response)
    assert receipt.packet_id == str(response.header.packet_id)
    assert receipt.packet_id != str(request.header.packet_id)
    assert receipt.correlation_id == request.header.correlation_id
    assert receipt.dispatched_packet_id == str(request.header.packet_id)


def test_causation_naming_another_packet_fails_closed() -> None:
    request = _root()
    response = _response(request, {"status": "accepted"}, causation_id=uuid4())
    with pytest.raises(GateMalformedReceiptError, match="causation_id"):
        receipt_from_response(request_packet=request, response_packet=response)


class _Factory:
    def create(self, *, payload: Any, trace_id: str) -> CanonicalTransportPacket:
        return CanonicalTransportPacket(_root(trace_id))


class _MiscorrelatingGate:
    """A GateClientPort that echoes the packet id but another correlation."""

    def dispatch(self, packet: Any) -> GateDispatchReceipt:
        return GateDispatchReceipt(
            accepted=True,
            packet_id=packet.packet_id,
            trace_id=packet.trace_id,
            correlation_id="not-this-packet",
        )


class _MisattributingGate:
    def dispatch(self, packet: Any) -> GateDispatchReceipt:
        return GateDispatchReceipt(
            accepted=True,
            packet_id=packet.packet_id,
            trace_id=packet.trace_id,
            correlation_id=packet.correlation_id,
            dispatched_packet_id="another-packet",
        )


def _intent() -> SearchMemoryIntent:
    return SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",)))


def test_bridge_rejects_a_receipt_for_another_correlation() -> None:
    bridge = GateMemoryBridge(packet_factory=_Factory(), gate_client=_MiscorrelatingGate())
    with pytest.raises(BoundaryAlignmentError, match="correlation_id"):
        bridge.dispatch_root(intent=_intent(), trace_id="trace-1")


def test_bridge_rejects_a_receipt_naming_another_packet() -> None:
    bridge = GateMemoryBridge(packet_factory=_Factory(), gate_client=_MisattributingGate())
    with pytest.raises(BoundaryAlignmentError, match="different packet"):
        bridge.dispatch_root(intent=_intent(), trace_id="trace-1")
