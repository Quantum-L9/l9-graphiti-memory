# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_01.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-01 (D3): a Gate receipt with no decidable status fails closed.

Red on 16491ab: ``_status_of`` defaulted a missing or empty status to
"accepted", so ``{}``, a non-mapping payload and ``{"error": ...}`` produced
``accepted=True``; an unknown status or one contradicting ``accepted`` came
back as an ordinary receipt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.errors import GateDeniedError, GateMalformedReceiptError
from l9_graphite_memory.integrations.gate_client import receipt_from_response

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


@pytest.mark.parametrize(
    "payload",
    [
        {},
        None,
        ["accepted"],
        {"error": "upstream exploded"},
        {"status": ""},
        {"status": "   "},
        {"status": "maybe"},
        {"decision": "pending"},
        {"status": "accepted", "decision": "denied"},
        {"status": "accepted", "accepted": False},
        {"status": "ok", "accepted": "yes"},
        {"status": "denied", "accepted": True},
        {"status": "rejected", "accepted": True},
    ],
)
def test_undecidable_or_contradictory_receipt_raises(payload: Any) -> None:
    request = _root()
    with pytest.raises(GateMalformedReceiptError):
        receipt_from_response(request_packet=request, response_packet=_response(request, payload))


def test_explicit_acceptance_still_accepts() -> None:
    request = _root()
    receipt = receipt_from_response(
        request_packet=request,
        response_packet=_response(request, {"status": "Accepted", "accepted": True}),
    )
    assert receipt.accepted is True
    assert receipt.status == "accepted"


def test_decision_field_alone_is_read() -> None:
    request = _root()
    with pytest.raises(GateDeniedError):
        receipt_from_response(
            request_packet=request, response_packet=_response(request, {"decision": "denied"})
        )
