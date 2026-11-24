# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/integrations/constellation.py
#   layer: integration
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Gate-only L9 constellation bridge for memory intents.

The bridge expresses typed intent and preserves canonical packet lineage. It
contains no peer URL, node registry, destination selector, or routing logic.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from l9_graphite_memory.contracts import (
    HydrationRequest,
    MemorySearchRequest,
    MemoryWriteRequest,
    PhaseLockRequest,
)
from l9_graphite_memory.errors import (
    BoundaryAlignmentError,
    GateDispatchError,
    GateMalformedReceiptError,
    GateRejectedError,
    GateTimeoutError,
    GateUnavailableError,
)
from l9_graphite_memory.ports.constellation import (
    GateClientPort,
    GateDispatchReceipt,
    TransportPacketFactory,
    TransportPacketPort,
)


class GateNotAcceptedError(GateRejectedError):
    """A Gate client returned a receipt with ``accepted=False`` (D3: fail closed).

    Subclasses :class:`GateRejectedError`: a receipt that does not admit the
    packet is a rejection, so existing rejection handlers still catch it.
    """


class GatePreSendPolicyError(GateMalformedReceiptError):
    """The SDK refused the packet locally, before anything was sent to Gate.

    No Gate receipt exists for this outcome. The base stays
    :class:`GateMalformedReceiptError` only because that is what this path
    raised before, so existing ``except`` clauses keep catching it.
    """


class GateNotFoundError(GateUnavailableError):
    """Gate answered 404: the execute endpoint is not served at this address."""


class GateRateLimitedError(GateUnavailableError):
    """Gate answered 429: the dispatch was refused for rate, not for content."""


class GateOutcomeUnknownError(GateDispatchError):
    """The packet may have reached Gate, but no receipt proves what happened.

    A caller must not assume the operation did not run; de-duplicate a retry by
    the packet's ``idempotency_key``.
    """


class GateTimeoutOutcomeUnknownError(GateOutcomeUnknownError, GateTimeoutError):
    """A timeout after the request may have been sent."""


class GateServerOutcomeUnknownError(GateOutcomeUnknownError, GateUnavailableError):
    """Gate (or a hop in front of it) answered 5xx after the request was sent."""


class IngestMemoryIntent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["memory.ingest"] = "memory.ingest"
    request: MemoryWriteRequest


class SearchMemoryIntent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["memory.search"] = "memory.search"
    request: MemorySearchRequest


class HydrateMemoryIntent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["memory.hydrate"] = "memory.hydrate"
    request: HydrationRequest


class PhaseLockMemoryIntent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["memory.phase_lock"] = "memory.phase_lock"
    request: PhaseLockRequest


MemoryGateIntent = Annotated[
    IngestMemoryIntent | SearchMemoryIntent | HydrateMemoryIntent | PhaseLockMemoryIntent,
    Field(discriminator="operation"),
]
_MEMORY_GATE_INTENT: TypeAdapter[
    IngestMemoryIntent | SearchMemoryIntent | HydrateMemoryIntent | PhaseLockMemoryIntent
] = TypeAdapter(MemoryGateIntent)


class GateMemoryBridge:
    """Create or derive canonical packets and send them only through Gate."""

    def __init__(
        self, *, packet_factory: TransportPacketFactory, gate_client: GateClientPort
    ) -> None:
        self._packet_factory = packet_factory
        self._gate_client = gate_client

    @staticmethod
    def validate_intent(value: object) -> MemoryGateIntent:
        """Validate an intent without accepting an untyped transport mapping."""

        return _MEMORY_GATE_INTENT.validate_python(value)

    def dispatch_root(self, *, intent: MemoryGateIntent, trace_id: str) -> GateDispatchReceipt:
        """Create a root packet and let Gate resolve its destination."""

        normalized = self.normalize_trace_id(trace_id)
        packet = self._packet_factory.create(payload=intent, trace_id=normalized)
        self._validate_root(packet, normalized)
        return self._dispatch(packet)

    @staticmethod
    def normalize_trace_id(trace_id: str) -> str:
        """Normalize a caller trace id once, at the bridge (GATE-08).

        Surrounding whitespace is removed here so the factory, the root check
        and the receipt check all compare the same value; an empty result is
        rejected rather than replaced by an SDK-minted id.
        """

        if not isinstance(trace_id, str):
            raise BoundaryAlignmentError("trace_id must be a string")
        normalized = trace_id.strip()
        if not normalized:
            raise BoundaryAlignmentError("dispatch_root requires a non-blank trace_id")
        return normalized

    def dispatch_follow_up(
        self,
        *,
        parent: TransportPacketPort,
        intent: MemoryGateIntent,
    ) -> GateDispatchReceipt:
        """Derive an immutable hop from a parent and dispatch it only through Gate."""

        before_lineage = tuple(parent.lineage)
        child = parent.derive_or_with_hop(payload=intent)
        if child is parent:
            raise BoundaryAlignmentError("derive_or_with_hop mutated the parent packet in place")
        if parent.trace_id != child.trace_id:
            raise BoundaryAlignmentError("derived packet did not preserve trace_id")
        if tuple(parent.lineage) != before_lineage:
            raise BoundaryAlignmentError("parent packet lineage changed in place")
        if len(tuple(child.lineage)) <= len(before_lineage):
            raise BoundaryAlignmentError("derived packet did not append a lineage hop")
        self._validate_native_lineage(parent, child)
        return self._dispatch(child)

    @staticmethod
    def _validate_native_lineage(parent: TransportPacketPort, child: TransportPacketPort) -> None:
        """Check the SDK's own lineage, not the adapter's bookkeeping (GATE-04).

        The port's ``lineage`` tuple is built by the adapter, so comparing it
        with itself proves nothing. When both packets wrap an authoritative
        packet, the child's native ``TransportLineage`` must name the parent
        as ``parent_id``, keep its ``root_id``, and advance ``generation`` by
        exactly one.
        """

        parent_raw = getattr(parent, "canonical_packet", None)
        child_raw = getattr(child, "canonical_packet", None)
        if parent_raw is None and child_raw is None:
            return
        if parent_raw is None or child_raw is None:
            raise BoundaryAlignmentError(
                "derived packet and its parent do not both carry a canonical packet"
            )
        parent_lineage = parent_raw.lineage
        child_lineage = child_raw.lineage
        if str(child_lineage.parent_id) != str(parent_raw.header.packet_id):
            raise BoundaryAlignmentError("native lineage parent_id does not name the parent")
        if str(child_lineage.root_id) != str(parent_lineage.root_id):
            raise BoundaryAlignmentError("native lineage root_id changed across the hop")
        if int(child_lineage.generation) != int(parent_lineage.generation) + 1:
            raise BoundaryAlignmentError("native lineage generation did not advance by one")

    @staticmethod
    def _validate_root(packet: TransportPacketPort, expected_trace_id: str) -> None:
        if not packet.packet_id:
            raise BoundaryAlignmentError("packet factory returned an empty packet_id")
        if packet.trace_id != expected_trace_id:
            raise BoundaryAlignmentError("packet factory did not preserve the requested trace_id")

    def _dispatch(self, packet: TransportPacketPort) -> GateDispatchReceipt:
        receipt = self._gate_client.dispatch(packet)
        if receipt.trace_id != packet.trace_id:
            raise BoundaryAlignmentError(
                "Gate receipt trace_id does not match the dispatched packet"
            )
        self._validate_correlation(receipt, packet)
        if not receipt.accepted:
            raise GateNotAcceptedError(
                f"Gate did not accept the dispatched packet ({receipt.status})"
            )
        return receipt

    @staticmethod
    def _validate_correlation(receipt: GateDispatchReceipt, packet: TransportPacketPort) -> None:
        """Bind the receipt to the dispatched packet with Gate's own evidence (GATE-03).

        A receipt whose ``dispatched_packet_id`` is set names the packet Gate
        answered; it must be this one. A receipt that carries a
        ``correlation_id`` must carry the dispatched packet's correlation.
        ``CanonicalGateClient`` always reads both from Gate's response and has
        already compared them with the request; this check holds any other
        ``GateClientPort`` to the same binding.
        """

        if receipt.dispatched_packet_id is not None and (
            receipt.dispatched_packet_id != packet.packet_id
        ):
            raise BoundaryAlignmentError(
                "Gate receipt names a different packet than the one dispatched"
            )
        if receipt.correlation_id is None:
            return
        expected = getattr(packet, "correlation_id", None)
        if expected is None or receipt.correlation_id != str(expected):
            raise BoundaryAlignmentError(
                "Gate receipt correlation_id does not match the dispatched packet"
            )
