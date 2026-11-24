# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_08.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-08: dispatch_root normalizes the trace id once, before the factory.

Red on 16491ab: dispatch_root handed the raw trace id to the factory, which
stripped it, then compared the stripped packet trace with the raw value and
raised for any padded trace id.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel

from l9_graphite_memory.contracts import MemorySearchRequest
from l9_graphite_memory.errors import BoundaryAlignmentError
from l9_graphite_memory.integrations.constellation import GateMemoryBridge, SearchMemoryIntent
from l9_graphite_memory.ports.constellation import GateDispatchReceipt


@dataclass(frozen=True)
class _Packet:
    packet_id: str
    trace_id: str
    lineage: tuple[str, ...] = ()

    def derive_or_with_hop(self, *, payload: BaseModel) -> _Packet:
        raise AssertionError("not used")


class _StrippingFactory:
    """Behaves like CanonicalTransportPacketFactory: it strips the trace id."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def create(self, *, payload: BaseModel, trace_id: str) -> _Packet:
        self.seen.append(trace_id)
        return _Packet("packet-1", trace_id.strip())


class _Gate:
    def dispatch(self, packet: _Packet) -> GateDispatchReceipt:
        return GateDispatchReceipt(
            accepted=True, packet_id=packet.packet_id, trace_id=packet.trace_id
        )


def _intent() -> SearchMemoryIntent:
    return SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",)))


def test_padded_trace_id_is_normalized_once() -> None:
    factory = _StrippingFactory()
    bridge = GateMemoryBridge(packet_factory=factory, gate_client=_Gate())
    receipt = bridge.dispatch_root(intent=_intent(), trace_id="  trace-1\t")
    assert factory.seen == ["trace-1"]
    assert receipt.trace_id == "trace-1"


@pytest.mark.parametrize("trace_id", ["", "   "])
def test_blank_trace_id_is_rejected_before_the_factory(trace_id: str) -> None:
    factory = _StrippingFactory()
    bridge = GateMemoryBridge(packet_factory=factory, gate_client=_Gate())
    with pytest.raises(BoundaryAlignmentError):
        bridge.dispatch_root(intent=_intent(), trace_id=trace_id)
    assert factory.seen == []
