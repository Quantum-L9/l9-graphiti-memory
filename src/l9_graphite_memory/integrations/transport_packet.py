# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/integrations/transport_packet.py
#   layer: integration
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-08-21

"""Production TransportPacket factory bound to constellation-node-sdk.

This module does not define TransportPacket. It loads the authoritative
`create_transport_packet` / `derive` APIs and adapts them to the memory
bridge ports. Destination selection stays at the SDK default (`gate`).
"""

from __future__ import annotations

from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from pydantic import BaseModel

from l9_graphite_memory.errors import (
    BoundaryAlignmentError,
    UnsupportedTransportPacketVersion,
)
from l9_graphite_memory.integrations.constellation import (
    GateMemoryBridge,
    MemoryGateIntent,
)
from l9_graphite_memory.ports.constellation import TransportPacketPort

AUTHORITATIVE_PACKAGE = "constellation-node-sdk"
AUTHORITATIVE_REPO = "Quantum-L9/Gate_SDK"
SUPPORTED_VERSION_RANGE = ">=1.0.1,<2.0.0"
_SUPPORTED_MAJOR = 1
_SUPPORTED_MIN_MINOR = 0
_SUPPORTED_MIN_PATCH = 1


def _parse_version(value: str) -> tuple[int, int, int]:
    core = value.split("+", 1)[0].split("-", 1)[0]
    parts = core.split(".")
    if len(parts) < 2:
        raise UnsupportedTransportPacketVersion(
            f"unsupported {AUTHORITATIVE_PACKAGE} version {value!r}"
        )
    try:
        major = int(parts[0])
        minor = int(parts[1])
        patch = int(parts[2]) if len(parts) > 2 else 0
    except ValueError as exc:
        raise UnsupportedTransportPacketVersion(
            f"unsupported {AUTHORITATIVE_PACKAGE} version {value!r}"
        ) from exc
    return major, minor, patch


def assert_supported_sdk_version(installed: str) -> str:
    """Fail closed when the shared package is outside the supported 1.x range (>=1.0.1)."""

    major, minor, patch = _parse_version(installed)
    if major != _SUPPORTED_MAJOR or (minor, patch) < (_SUPPORTED_MIN_MINOR, _SUPPORTED_MIN_PATCH):
        raise UnsupportedTransportPacketVersion(
            f"{AUTHORITATIVE_PACKAGE} {installed} is outside {SUPPORTED_VERSION_RANGE}"
        )
    return installed


def load_authoritative_transport() -> tuple[Any, Any, str]:
    """Import the published SDK and reject unsupported versions."""

    try:
        installed = version(AUTHORITATIVE_PACKAGE)
    except PackageNotFoundError as exc:
        raise UnsupportedTransportPacketVersion(
            f"{AUTHORITATIVE_PACKAGE} is not installed; pin {AUTHORITATIVE_REPO} "
            f"{SUPPORTED_VERSION_RANGE}"
        ) from exc
    assert_supported_sdk_version(installed)
    try:
        module = import_module("constellation_node_sdk")
    except ImportError as exc:
        raise UnsupportedTransportPacketVersion(
            f"{AUTHORITATIVE_PACKAGE} {installed} could not be imported"
        ) from exc
    packet_type = getattr(module, "TransportPacket", None)
    create = getattr(module, "create_transport_packet", None)
    if packet_type is None or create is None:
        raise UnsupportedTransportPacketVersion(
            f"{AUTHORITATIVE_PACKAGE} {installed} is missing TransportPacket "
            "or create_transport_packet"
        )
    return packet_type, create, installed


def _routing_provenance_type() -> Any | None:
    """Return the SDK's RoutingProvenance, or None when this SDK lacks it."""

    try:
        module = import_module("constellation_node_sdk")
    except ImportError:
        return None
    return getattr(module, "RoutingProvenance", None)


def _reject_forbidden_payload(payload: object) -> None:
    name = type(payload).__name__
    module = getattr(type(payload), "__module__", "")
    if name == "Packet" + "Envelope" or "packet_envelope" in module:
        raise BoundaryAlignmentError(
            "deprecated envelope types are rejected at the constellation boundary"
        )
    if name == "TransportPacket" and not module.startswith("constellation_node_sdk"):
        raise BoundaryAlignmentError("local TransportPacket duplicates are rejected")
    if isinstance(payload, dict):
        raise BoundaryAlignmentError("raw-dict transport payloads are rejected")


def _intent_payload(intent: MemoryGateIntent) -> dict[str, Any]:
    """Map a typed memory intent onto the canonical packet payload fields."""

    return {
        "operation": intent.operation,
        "request": intent.request.model_dump(mode="json"),
    }


def _native_lineage(packet: Any) -> tuple[str, str | None, int]:
    """Read ``(root_id, parent_id, generation)`` from the SDK's TransportLineage."""

    lineage = getattr(packet, "lineage", None)
    if lineage is None:
        raise BoundaryAlignmentError("canonical packet carries no native lineage")
    root_id = getattr(lineage, "root_id", None)
    parent_id = getattr(lineage, "parent_id", None)
    generation = getattr(lineage, "generation", None)
    if root_id is None or not isinstance(generation, int) or generation < 0:
        raise BoundaryAlignmentError("canonical packet native lineage is malformed")
    return str(root_id), (str(parent_id) if parent_id is not None else None), generation


def _checked_ancestry(packet: Any, ancestry: tuple[str, ...]) -> tuple[str, ...]:
    """Prove an ancestry tuple against the packet's native lineage (GATE-04).

    The tuple lists packet ids from the root to the direct parent. It must have
    ``generation`` entries, start at the native ``root_id`` and end at the
    native ``parent_id``; a root (generation 0) has no ancestry. An unwrapped
    first-generation packet's ancestry is fully determined by its native
    lineage, so it is derived rather than supplied.
    """

    root_id, parent_id, generation = _native_lineage(packet)
    if generation == 0:
        if ancestry or parent_id is not None:
            raise BoundaryAlignmentError("root packet must have no lineage parent")
        if root_id != str(packet.header.packet_id):
            raise BoundaryAlignmentError("root packet native root_id is not its own packet_id")
        return ()
    if parent_id is None:
        raise BoundaryAlignmentError("derived packet native lineage has no parent_id")
    if not ancestry and generation == 1 and root_id == parent_id:
        return (parent_id,)
    if len(ancestry) != generation:
        raise BoundaryAlignmentError("lineage length does not match native generation")
    if ancestry[-1] != parent_id:
        raise BoundaryAlignmentError("lineage does not end at the native parent_id")
    if ancestry[0] != root_id:
        raise BoundaryAlignmentError("lineage does not start at the native root_id")
    return ancestry


class CanonicalTransportPacket:
    """Port adapter over an authoritative TransportPacket instance.

    ``lineage`` is checked against the SDK-native ``TransportLineage`` at
    construction, so it is evidence about the packet rather than bookkeeping
    the adapter vouches for itself.
    """

    def __init__(self, packet: Any, *, lineage: tuple[str, ...] = ()) -> None:
        self._packet = packet
        self._lineage = _checked_ancestry(packet, tuple(lineage))

    @property
    def packet_id(self) -> str:
        return str(self._packet.header.packet_id)

    @property
    def trace_id(self) -> str:
        return str(self._packet.header.trace_id)

    @property
    def correlation_id(self) -> str | None:
        value = self._packet.header.correlation_id
        return str(value) if value is not None else None

    @property
    def idempotency_key(self) -> str | None:
        value = self._packet.header.idempotency_key
        return str(value) if value is not None else None

    @property
    def lineage(self) -> tuple[str, ...]:
        return self._lineage

    @property
    def canonical_packet(self) -> Any:
        return self._packet

    def derive_or_with_hop(self, *, payload: BaseModel) -> TransportPacketPort:
        _reject_forbidden_payload(payload)
        intent = GateMemoryBridge.validate_intent(payload)
        parent_id = self.packet_id
        parent_trace = self.trace_id
        child = self._packet.derive(
            action=intent.operation,
            payload=_intent_payload(intent),
        )
        if child is self._packet:
            raise BoundaryAlignmentError("canonical derive mutated the parent packet")
        adapted = CanonicalTransportPacket(child, lineage=(*self._lineage, parent_id))
        if adapted.trace_id != parent_trace:
            raise BoundaryAlignmentError("canonical derive did not preserve trace_id")
        return adapted


class CanonicalTransportPacketFactory:
    """Create root packets through constellation-node-sdk.create_transport_packet."""

    def __init__(self, *, tenant: str, local_node: str | None = None) -> None:
        if not tenant or not tenant.strip():
            raise BoundaryAlignmentError("canonical packet factory requires a tenant")
        self._tenant = tenant.strip()
        self._local_node = local_node.strip().lower() if local_node else None
        if local_node is not None and not self._local_node:
            raise BoundaryAlignmentError("canonical packet factory local_node must not be blank")
        packet_type, create, installed = load_authoritative_transport()
        self._packet_type = packet_type
        self._create = create
        self._provenance_type = _routing_provenance_type()
        self.sdk_version = installed

    def create(self, *, payload: BaseModel, trace_id: str) -> TransportPacketPort:
        _reject_forbidden_payload(payload)
        if not trace_id or not trace_id.strip():
            raise BoundaryAlignmentError("canonical packet factory requires a trace_id")
        intent = GateMemoryBridge.validate_intent(payload)
        create_kwargs: dict[str, Any] = {
            "action": intent.operation,
            "payload": _intent_payload(intent),
            "tenant": self._tenant,
            "trace_id": trace_id.strip(),
        }
        # GATE-06: the request's idempotency key travels on the packet, so Gate
        # and any retry de-duplicate by key. packet_id stays a fresh uuid4 per
        # create (SDK), so it is never a de-duplication key.
        idempotency_key = getattr(intent.request, "idempotency_key", None)
        if idempotency_key is not None:
            create_kwargs["idempotency_key"] = idempotency_key
        if self._local_node:
            create_kwargs["source_node"] = self._local_node
            create_kwargs["reply_to"] = self._local_node
            # GATE-10: node-level routing provenance only; it is value-identical
            # to the SDK default for a node origin, so Gate receives the same
            # packet. RoutingProvenance has no principal slot: per-agent
            # authority does not cross the boundary (ADR-026 amendment).
            if self._provenance_type is not None:
                create_kwargs["provenance"] = self._provenance_type(
                    origin_kind="node",
                    requested_action=intent.operation,
                    resolved_by_gate=False,
                    original_source_node=self._local_node,
                )
        packet = self._create(**create_kwargs)
        if not isinstance(packet, self._packet_type):
            raise BoundaryAlignmentError(
                "canonical constructor did not return constellation_node_sdk.TransportPacket"
            )
        adapted = CanonicalTransportPacket(packet)
        if adapted.trace_id != trace_id.strip():
            raise BoundaryAlignmentError(
                "canonical constructor did not preserve the requested trace_id"
            )
        return adapted
