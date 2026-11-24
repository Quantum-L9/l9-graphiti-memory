# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_04.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-04: follow-up lineage is checked against the SDK-native TransportLineage.

Red on 16491ab: the adapter appended its own tuple entry and the bridge checked
that tuple, so a derive() that broke the native lineage still passed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.contracts import MemorySearchRequest
from l9_graphite_memory.errors import BoundaryAlignmentError
from l9_graphite_memory.integrations.constellation import GateMemoryBridge, SearchMemoryIntent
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


@dataclass(frozen=True)
class _BrokenParentPacket(_Packet):
    def derive(self, *, action: str, payload: dict[str, Any]) -> _Packet:
        child = super().derive(action=action, payload=payload)
        return _Packet(
            header=child.header,
            payload=child.payload,
            lineage=_Lineage(root_id=child.lineage.root_id, parent_id=uuid4(), generation=1),
        )


@dataclass(frozen=True)
class _StalledGenerationPacket(_Packet):
    def derive(self, *, action: str, payload: dict[str, Any]) -> _Packet:
        child = super().derive(action=action, payload=payload)
        return _Packet(
            header=child.header,
            payload=child.payload,
            lineage=_Lineage(
                root_id=child.lineage.root_id,
                parent_id=child.lineage.parent_id,
                generation=self.lineage.generation,
            ),
        )


@dataclass(frozen=True)
class _ReRootedPacket(_Packet):
    def derive(self, *, action: str, payload: dict[str, Any]) -> _Packet:
        child = super().derive(action=action, payload=payload)
        return _Packet(
            header=child.header,
            payload=child.payload,
            lineage=_Lineage(
                root_id=uuid4(),
                parent_id=child.lineage.parent_id,
                generation=child.lineage.generation,
            ),
        )


class _Gate:
    def dispatch(self, packet: Any) -> GateDispatchReceipt:
        return GateDispatchReceipt(
            accepted=True,
            packet_id=packet.packet_id,
            trace_id=packet.trace_id,
            correlation_id=packet.correlation_id,
        )


class _UnusedFactory:
    def create(self, *, payload: Any, trace_id: str) -> Any:
        raise AssertionError("follow-up dispatch must not create a root")


def _intent() -> SearchMemoryIntent:
    return SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",)))


def _parent(kind: type[_Packet]) -> CanonicalTransportPacket:
    root = _root()
    return CanonicalTransportPacket(
        kind(header=root.header, payload=root.payload, lineage=root.lineage)
    )


@pytest.mark.parametrize("kind", [_BrokenParentPacket, _StalledGenerationPacket, _ReRootedPacket])
def test_follow_up_with_broken_native_lineage_fails_closed(kind: type[_Packet]) -> None:
    bridge = GateMemoryBridge(packet_factory=_UnusedFactory(), gate_client=_Gate())
    with pytest.raises(BoundaryAlignmentError, match="lineage"):
        bridge.dispatch_follow_up(parent=_parent(kind), intent=_intent())


def test_sound_native_lineage_dispatches_and_matches_the_port_tuple() -> None:
    sent: list[Any] = []

    class _Recording(_Gate):
        def dispatch(self, packet: Any) -> GateDispatchReceipt:
            sent.append(packet)
            return super().dispatch(packet)

    parent = _parent(_Packet)
    bridge = GateMemoryBridge(packet_factory=_UnusedFactory(), gate_client=_Recording())
    bridge.dispatch_follow_up(parent=parent, intent=_intent())
    child = sent[0]
    assert child.lineage == (parent.packet_id,)
    native = child.canonical_packet.lineage
    assert str(native.parent_id) == parent.packet_id
    assert native.generation == 1

    grandchild = child.derive_or_with_hop(payload=_intent())
    assert grandchild.lineage == (parent.packet_id, child.packet_id)
    assert grandchild.canonical_packet.lineage.generation == 2


def test_adapter_refuses_an_ancestry_the_native_lineage_contradicts() -> None:
    root = _root()
    child = root.derive(action="memory.search", payload={})
    with pytest.raises(BoundaryAlignmentError, match="lineage"):
        CanonicalTransportPacket(child, lineage=("not-the-root",))
    with pytest.raises(BoundaryAlignmentError, match="lineage"):
        CanonicalTransportPacket(root, lineage=("phantom-parent",))
