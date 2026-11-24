# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_02.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-02 (D3): the bridge raises on a receipt that does not accept the packet.

Red on 16491ab: ``GateMemoryBridge._dispatch`` returned an ``accepted=False``
receipt as a normal value.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel

from l9_graphite_memory.contracts import MemorySearchRequest
from l9_graphite_memory.errors import GateRejectedError
from l9_graphite_memory.integrations.constellation import (
    GateMemoryBridge,
    GateNotAcceptedError,
    SearchMemoryIntent,
)
from l9_graphite_memory.ports.constellation import GateDispatchReceipt


@dataclass(frozen=True)
class _Packet:
    packet_id: str
    trace_id: str
    lineage: tuple[str, ...]

    def derive_or_with_hop(self, *, payload: BaseModel) -> _Packet:
        return _Packet(f"{self.packet_id}.1", self.trace_id, (*self.lineage, self.packet_id))


class _Factory:
    def create(self, *, payload: BaseModel, trace_id: str) -> _Packet:
        return _Packet("packet-1", trace_id, ())


class _Gate:
    def __init__(self, *, accepted: bool) -> None:
        self.accepted = accepted

    def dispatch(self, packet: _Packet) -> GateDispatchReceipt:
        return GateDispatchReceipt(
            accepted=self.accepted,
            packet_id=packet.packet_id,
            trace_id=packet.trace_id,
            status="accepted" if self.accepted else "held",
        )


def _intent() -> SearchMemoryIntent:
    return SearchMemoryIntent(request=MemorySearchRequest(query="q", namespaces=("repo",)))


def test_root_dispatch_raises_when_not_accepted() -> None:
    bridge = GateMemoryBridge(packet_factory=_Factory(), gate_client=_Gate(accepted=False))
    with pytest.raises(GateNotAcceptedError, match="did not accept"):
        bridge.dispatch_root(intent=_intent(), trace_id="trace-1")


def test_follow_up_dispatch_raises_when_not_accepted() -> None:
    bridge = GateMemoryBridge(packet_factory=_Factory(), gate_client=_Gate(accepted=False))
    parent = _Packet("parent", "trace-1", ())
    with pytest.raises(GateRejectedError):
        bridge.dispatch_follow_up(parent=parent, intent=_intent())


def test_accepted_receipt_is_returned() -> None:
    bridge = GateMemoryBridge(packet_factory=_Factory(), gate_client=_Gate(accepted=True))
    assert bridge.dispatch_root(intent=_intent(), trace_id="trace-1").accepted is True
