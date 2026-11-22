# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/integrations/gate_client.py
#   layer: integration
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-08-21

"""Production GateClientPort bound to constellation-node-sdk.GateClient.

This module does not select a destination, store a node registry, or expose a
peer URL to callers. Authentication and node identity come from the hosting
runtime config (env), never from request payloads. Retry and circuit-breaking
are omitted because GateClient.send_to_gate does not authorize them.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Mapping
from importlib import import_module
from typing import Any, NoReturn, TypeVar

from pydantic import ValidationError

from l9_graphite_memory.contracts.enums import OperationStatus
from l9_graphite_memory.contracts.receipts import HealthReport
from l9_graphite_memory.errors import (
    BoundaryAlignmentError,
    GateDeniedError,
    GateMalformedReceiptError,
    GateRejectedError,
    GateTimeoutError,
    GateUnavailableError,
    UnsupportedTransportPacketVersion,
)
from l9_graphite_memory.integrations.constellation import (
    GateNotFoundError,
    GateOutcomeUnknownError,
    GatePreSendPolicyError,
    GateRateLimitedError,
    GateServerOutcomeUnknownError,
    GateTimeoutOutcomeUnknownError,
)
from l9_graphite_memory.integrations.transport_packet import (
    load_authoritative_transport,
)
from l9_graphite_memory.ports.constellation import (
    GateDispatchReceipt,
    TransportPacketPort,
)

_T = TypeVar("_T")

_DENIED_STATUS = frozenset({"denied", "forbidden", "unauthorized"})
_REJECTED_STATUS = frozenset({"rejected", "invalid", "malformed"})
_ACCEPTED_STATUS = frozenset({"accepted", "ok", "allowed", "admitted", "complete"})
_HEALTHY_STATUS = frozenset({"ok", "healthy", "available", "up", "pass", "ready"})

# SDK frames that run before the HTTP request is issued (GateClient at the
# pinned a770e85). An exception raised inside one of them proves nothing was
# sent to Gate.
_PRE_SEND_FRAMES = frozenset({"_validate_outbound", "_maybe_sign"})
_RESPONSE_SHAPE_ERROR = "Gate response body must be a JSON object"


def _httpx() -> Any | None:
    try:
        return import_module("httpx")
    except ImportError:
        return None


def _is_sdk_error(exc: BaseException) -> bool:
    """True for the SDK's TransportError / GateClientError families."""

    for klass in type(exc).__mro__:
        if klass.__module__.startswith("constellation_node_sdk") and klass.__name__ in {
            "TransportError",
            "GateClientError",
        }:
            return True
    return False


def _sdk_transport_errors() -> tuple[type[BaseException], ...]:
    types: list[type[BaseException]] = [TimeoutError, ValueError, TypeError, OSError]
    httpx = _httpx()
    if httpx is not None:
        types.extend(
            (
                httpx.TimeoutException,
                httpx.ConnectError,
                httpx.HTTPStatusError,
                httpx.RequestError,
            )
        )
    return tuple(types)


def _is_mappable(exc: Exception) -> bool:
    """True for every failure ``_raise_mapped`` owns, SDK families included.

    The SDK families are recognized by name and module, so the mapping holds
    whether or not the SDK is importable in this process.
    """

    return isinstance(exc, _sdk_transport_errors()) or _is_sdk_error(exc)


def _raised_before_send(exc: BaseException) -> bool:
    tb = exc.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code.co_name in _PRE_SEND_FRAMES:
            return True
        tb = tb.tb_next
    return False


def _raise_mapped(exc: BaseException) -> NoReturn:
    """Map an SDK/transport failure onto a typed Gate error (GATE-05).

    Every new type subclasses the type this path raised before, so existing
    ``except`` clauses keep catching it.
    """

    if _raised_before_send(exc):
        raise GatePreSendPolicyError(
            f"gate dispatch refused before send: {exc}"
            if str(exc)
            else "gate dispatch refused before send"
        ) from exc
    httpx = _httpx()
    if httpx is not None:
        if isinstance(exc, (httpx.ConnectTimeout, httpx.PoolTimeout)):
            raise GateTimeoutError("gate connection timed out before send") from exc
        if isinstance(exc, httpx.TimeoutException):
            raise GateTimeoutOutcomeUnknownError(
                "gate request timed out after send; outcome unknown"
            ) from exc
        if isinstance(exc, httpx.ConnectError):
            raise GateUnavailableError("gate is unavailable") from exc
        if isinstance(exc, httpx.HTTPStatusError):
            code = exc.response.status_code
            if code in {401, 403}:
                raise GateDeniedError(f"gate denied dispatch ({code})") from exc
            if code in {400, 409, 422}:
                raise GateRejectedError(f"gate rejected dispatch ({code})") from exc
            if code == 404:
                raise GateNotFoundError("gate execute endpoint not found (404)") from exc
            if code == 429:
                raise GateRateLimitedError("gate rate-limited dispatch (429)") from exc
            if 500 <= code <= 599:
                raise GateServerOutcomeUnknownError(
                    f"gate answered {code} after send; outcome unknown"
                ) from exc
            raise GateUnavailableError(f"gate dispatch failed ({code})") from exc
        if isinstance(exc, httpx.RequestError):
            raise GateServerOutcomeUnknownError(
                f"gate transport failed after send ({type(exc).__name__}); outcome unknown"
            ) from exc
    if isinstance(exc, TimeoutError):
        raise GateTimeoutOutcomeUnknownError("gate request timed out; outcome unknown") from exc
    if _is_sdk_error(exc):
        raise GateMalformedReceiptError(
            f"gate response failed transport validation: {exc}"
        ) from exc
    if isinstance(exc, ConnectionRefusedError):
        raise GateUnavailableError("gate is unavailable") from exc
    if isinstance(exc, OSError):
        raise GateServerOutcomeUnknownError(
            f"gate transport failed ({type(exc).__name__}); outcome unknown"
        ) from exc
    if isinstance(exc, (ValueError, TypeError)):
        raise GateMalformedReceiptError(str(exc) or "gate receipt was malformed") from exc
    raise GateUnavailableError(f"gate dispatch failed: {type(exc).__name__}") from exc


def _payload_mapping(payload: Any) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise GateMalformedReceiptError("gate receipt payload is not a mapping")
    if not payload:
        raise GateMalformedReceiptError("gate receipt payload is empty")
    return payload


def _normalized(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def _status_of(payload: Mapping[str, Any]) -> str:
    """Read Gate's decision; a missing, empty, unknown or split status raises (D3)."""

    status = _normalized(payload.get("status"))
    decision = _normalized(payload.get("decision"))
    if status is not None and decision is not None and status != decision:
        raise GateMalformedReceiptError("gate receipt status and decision disagree")
    resolved = status or decision
    if resolved is None:
        raise GateMalformedReceiptError("gate receipt carries no status")
    if resolved not in _DENIED_STATUS | _REJECTED_STATUS | _ACCEPTED_STATUS:
        raise GateMalformedReceiptError(f"gate receipt status {resolved!r} is not recognized")
    return resolved


def _accepted_of(payload: Mapping[str, Any], status: str) -> bool:
    accepted = status in _ACCEPTED_STATUS
    if "accepted" in payload:
        claimed = payload["accepted"]
        if not isinstance(claimed, bool):
            raise GateMalformedReceiptError("gate receipt accepted field is not a boolean")
        if claimed is not accepted:
            raise GateMalformedReceiptError(
                f"gate receipt accepted={claimed} contradicts status {status!r}"
            )
    return accepted


def receipt_from_response(*, request_packet: Any, response_packet: Any) -> GateDispatchReceipt:
    """Validate a production Gate response packet against the dispatched packet.

    Every receipt field is read from the response (GATE-03): trace and
    correlation must echo the request, a causation id (when Gate supplies one)
    must name the request packet, and the receipt's ``packet_id`` is the
    response packet's own id.
    """

    request_trace = str(request_packet.header.trace_id)
    response_trace = str(response_packet.header.trace_id)
    if response_trace != request_trace:
        raise GateMalformedReceiptError("receipt trace_id does not match the dispatched packet")
    request_correlation = request_packet.header.correlation_id
    response_correlation = response_packet.header.correlation_id
    if (
        request_correlation is None
        or response_correlation is None
        or str(response_correlation) != str(request_correlation)
    ):
        raise GateMalformedReceiptError(
            "receipt correlation_id does not match the dispatched packet"
        )
    causation = getattr(response_packet.header, "causation_id", None)
    if causation is not None and str(causation) != str(request_packet.header.packet_id):
        raise GateMalformedReceiptError("receipt causation_id names a different packet")
    payload = _payload_mapping(response_packet.payload)
    status = _status_of(payload)
    accepted = _accepted_of(payload, status)
    if status in _DENIED_STATUS:
        raise GateDeniedError(f"gate denied dispatch ({status})")
    if status in _REJECTED_STATUS:
        raise GateRejectedError(f"gate rejected dispatch ({status})")
    authorization = payload.get("authorization") or payload.get("authorization_decision")
    route = payload.get("route_reference") or payload.get("route")
    warnings = payload.get("warnings") or ()
    warning_tuple: tuple[str, ...]
    try:
        if isinstance(warnings, str):
            warning_tuple = (warnings,)
        else:
            warning_tuple = tuple(str(item) for item in warnings)
        return GateDispatchReceipt(
            accepted=accepted,
            packet_id=str(response_packet.header.packet_id),
            trace_id=response_trace,
            route_reference=str(route) if route else None,
            warnings=warning_tuple,
            status=status,
            authorization=str(authorization) if authorization is not None else None,
            correlation_id=str(response_correlation),
            dispatched_packet_id=str(causation) if causation is not None else None,
        )
    except (ValidationError, TypeError) as exc:
        raise GateMalformedReceiptError(f"gate receipt failed validation: {exc}") from exc


def attach_gate_health(report: HealthReport, gate: dict[str, Any]) -> HealthReport:
    """Keep memory-core status distinct from Gate availability."""
    degraded = list(report.degraded_reasons)
    status = report.status
    if gate.get("configured") and not gate.get("healthy"):
        if "gate is unavailable" not in degraded:
            degraded.append("gate is unavailable")
        if status == OperationStatus.COMPLETE:
            status = OperationStatus.PARTIAL
    return report.model_copy(
        update={"gate": gate, "status": status, "degraded_reasons": tuple(degraded)}
    )


def _health_from_body(body: Any) -> dict[str, Any]:
    """Read Gate's own health verdict from the body (GATE-07).

    Healthy only when the body says so: ``ok`` is ``True`` or ``status`` is a
    healthy word, and neither field contradicts the other. A body that states
    no verdict is malformed, never healthy.
    """

    unhealthy: dict[str, Any] = {
        "name": "gate",
        "configured": True,
        "healthy": False,
        "status": "unavailable",
    }
    if not isinstance(body, dict):
        return {**unhealthy, "error": "malformed-health"}
    detail = {key: body[key] for key in body if key in {"status", "ok", "version"}}
    ok = body.get("ok")
    if "ok" in body and not isinstance(ok, bool):
        return {**unhealthy, "error": "malformed-health", "detail": detail}
    status = _normalized(body.get("status"))
    if ok is None and status is None:
        return {**unhealthy, "error": "malformed-health", "detail": detail}
    if ok is False or (status is not None and status not in _HEALTHY_STATUS):
        return {**unhealthy, "error": "unhealthy", "detail": detail}
    return {
        "name": "gate",
        "configured": True,
        "healthy": True,
        "status": "available",
        "detail": detail,
    }


class CanonicalGateClient:
    """GateClientPort adapter around constellation-node-sdk.GateClient."""

    def __init__(self, *, sdk_client: Any, packet_type: type[Any]) -> None:
        if sdk_client is None:
            raise UnsupportedTransportPacketVersion(
                "production Gate adapter requires constellation-node-sdk.GateClient"
            )
        self._client = sdk_client
        self._packet_type = packet_type

    @classmethod
    def from_env(cls) -> CanonicalGateClient:
        packet_type, _create, _installed = load_authoritative_transport()
        sdk = import_module("constellation_node_sdk")
        config = sdk.get_gate_client_config_from_env()
        return cls(sdk_client=sdk.GateClient(config), packet_type=packet_type)

    def dispatch(self, packet: TransportPacketPort) -> GateDispatchReceipt:
        return self._run(self.adispatch(packet))

    async def adispatch(self, packet: TransportPacketPort) -> GateDispatchReceipt:
        raw = getattr(packet, "canonical_packet", None)
        if raw is None or not isinstance(raw, self._packet_type):
            raise BoundaryAlignmentError(
                "production Gate adapter requires an authoritative TransportPacket"
            )
        try:
            response = await self._client.send_to_gate(raw)
        except Exception as exc:
            if not _is_mappable(exc):
                raise
            _raise_mapped(exc)
        if not isinstance(response, self._packet_type):
            raise GateMalformedReceiptError(
                "gate response was not a constellation-node-sdk TransportPacket"
            )
        return receipt_from_response(request_packet=raw, response_packet=response)

    def health(self) -> dict[str, Any]:
        return self._run(self.ahealth())

    async def ahealth(self) -> dict[str, Any]:
        try:
            body = await self._client.health()
        except Exception as exc:
            if not _is_mappable(exc):
                raise
            try:
                _raise_mapped(exc)
            except GateTimeoutError:
                return {
                    "name": "gate",
                    "configured": True,
                    "healthy": False,
                    "status": "unavailable",
                    "error": "timeout",
                }
            except GateDeniedError:
                return {
                    "name": "gate",
                    "configured": True,
                    "healthy": False,
                    "status": "denied",
                    "error": "denied",
                }
            except (
                GateUnavailableError,
                GateRejectedError,
                GateMalformedReceiptError,
                GateOutcomeUnknownError,
            ):
                return {
                    "name": "gate",
                    "configured": True,
                    "healthy": False,
                    "status": "unavailable",
                    "error": type(exc).__name__,
                }
        return _health_from_body(body)

    def _run(self, coro: Coroutine[Any, Any, _T]) -> _T:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        raise BoundaryAlignmentError(
            "CanonicalGateClient.dispatch cannot nest in a running loop; use adispatch"
        )
