# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_05.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-05: Gate dispatch failures map to distinct, compatible typed errors.

Red on 16491ab: a pre-send policy ValueError read as "malformed receipt"; 404
and 429 read as plain unavailable; a timeout or 5xx after send did not say the
outcome is unknown; a ValidationError from receipt construction, an SDK
TransportValidationError and a stray OSError escaped unmapped.

``httpx`` and the SDK are replaced by SDK-free stand-ins, so the test runs in
the validate job, which installs neither.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.errors import (
    GateMalformedReceiptError,
    GateTimeoutError,
    GateUnavailableError,
)
from l9_graphite_memory.integrations import gate_client
from l9_graphite_memory.integrations.constellation import (
    GateNotFoundError,
    GateOutcomeUnknownError,
    GatePreSendPolicyError,
    GateRateLimitedError,
    GateServerOutcomeUnknownError,
    GateTimeoutOutcomeUnknownError,
)
from l9_graphite_memory.integrations.gate_client import CanonicalGateClient
from l9_graphite_memory.integrations.transport_packet import CanonicalTransportPacket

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


class _RequestError(Exception):
    pass


class _TimeoutException(_RequestError):
    pass


class _ConnectTimeout(_TimeoutException):
    pass


class _PoolTimeout(_TimeoutException):
    pass


class _ReadTimeout(_TimeoutException):
    pass


class _ConnectError(_RequestError):
    pass


class _RemoteProtocolError(_RequestError):
    pass


class _HTTPStatusError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"status {code}")
        self.response = SimpleNamespace(status_code=code)


_FAKE_HTTPX = SimpleNamespace(
    RequestError=_RequestError,
    TimeoutException=_TimeoutException,
    ConnectTimeout=_ConnectTimeout,
    PoolTimeout=_PoolTimeout,
    ConnectError=_ConnectError,
    HTTPStatusError=_HTTPStatusError,
)


class _TransportError(Exception):
    pass


class _TransportValidationError(_TransportError):
    pass


_TransportError.__name__ = "TransportError"
_TransportError.__module__ = "constellation_node_sdk.transport.errors"
_TransportValidationError.__name__ = "TransportValidationError"
_TransportValidationError.__module__ = "constellation_node_sdk.transport.errors"


@pytest.fixture(autouse=True)
def _fake_httpx(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate_client, "_httpx", lambda: _FAKE_HTTPX)


class _Client:
    """Mirrors GateClient.send_to_gate: outbound checks, then the HTTP exchange."""

    def __init__(
        self,
        *,
        pre_send: BaseException | None = None,
        post_send: BaseException | None = None,
        response: Any = None,
    ) -> None:
        self.pre_send = pre_send
        self.post_send = post_send
        self.response = response

    def _validate_outbound(self, packet: Any) -> None:
        if self.pre_send is not None:
            raise self.pre_send

    async def send_to_gate(self, packet: Any) -> Any:
        self._validate_outbound(packet)
        if self.post_send is not None:
            raise self.post_send
        return self.response


def _dispatch(client: _Client, request: _Packet | None = None) -> Any:
    request = request or _root()
    adapter = CanonicalGateClient(sdk_client=client, packet_type=_Packet)
    return adapter.dispatch(CanonicalTransportPacket(request))


def test_pre_send_policy_error_is_its_own_type() -> None:
    with pytest.raises(GatePreSendPolicyError, match="before send") as caught:
        _dispatch(_Client(pre_send=ValueError("node-originated packets must target 'gate'")))
    assert isinstance(caught.value, GateMalformedReceiptError)  # compatible base


def test_pre_send_sdk_validation_error_is_pre_send() -> None:
    with pytest.raises(GatePreSendPolicyError):
        _dispatch(_Client(pre_send=_TransportValidationError("packet TTL exceeded")))


def test_post_send_shape_error_stays_malformed_receipt() -> None:
    with pytest.raises(GateMalformedReceiptError) as caught:
        _dispatch(_Client(post_send=ValueError("Gate response body must be a JSON object")))
    assert not isinstance(caught.value, GatePreSendPolicyError)


def test_post_send_sdk_validation_error_is_mapped() -> None:
    with pytest.raises(GateMalformedReceiptError, match="transport validation"):
        _dispatch(_Client(post_send=_TransportValidationError("invalid transport signature")))


@pytest.mark.parametrize(
    ("code", "expected"),
    [(404, GateNotFoundError), (429, GateRateLimitedError)],
)
def test_404_and_429_are_distinct_from_unavailable(code: int, expected: type) -> None:
    with pytest.raises(expected) as caught:
        _dispatch(_Client(post_send=_HTTPStatusError(code)))
    assert isinstance(caught.value, GateUnavailableError)  # compatible base
    assert not isinstance(caught.value, GateOutcomeUnknownError)


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_5xx_after_send_is_outcome_unknown(code: int) -> None:
    with pytest.raises(GateServerOutcomeUnknownError) as caught:
        _dispatch(_Client(post_send=_HTTPStatusError(code)))
    assert isinstance(caught.value, GateOutcomeUnknownError)
    assert isinstance(caught.value, GateUnavailableError)


@pytest.mark.parametrize("error", [_ReadTimeout("slow"), TimeoutError("slow")])
def test_timeout_after_send_is_outcome_unknown(error: BaseException) -> None:
    with pytest.raises(GateTimeoutOutcomeUnknownError) as caught:
        _dispatch(_Client(post_send=error))
    assert isinstance(caught.value, GateTimeoutError)
    assert isinstance(caught.value, GateOutcomeUnknownError)


@pytest.mark.parametrize("error", [_ConnectTimeout("no route"), _PoolTimeout("pool")])
def test_timeout_before_connecting_is_a_plain_timeout(error: BaseException) -> None:
    with pytest.raises(GateTimeoutError) as caught:
        _dispatch(_Client(post_send=error))
    assert not isinstance(caught.value, GateOutcomeUnknownError)


def test_connect_error_is_unavailable_not_unknown() -> None:
    with pytest.raises(GateUnavailableError) as caught:
        _dispatch(_Client(post_send=_ConnectError("refused")))
    assert not isinstance(caught.value, GateOutcomeUnknownError)


def test_mid_exchange_transport_error_is_outcome_unknown() -> None:
    with pytest.raises(GateOutcomeUnknownError):
        _dispatch(_Client(post_send=_RemoteProtocolError("peer closed")))


def test_stray_os_errors_are_mapped() -> None:
    with pytest.raises(GateUnavailableError) as refused:
        _dispatch(_Client(post_send=ConnectionRefusedError("refused")))
    assert not isinstance(refused.value, GateOutcomeUnknownError)
    with pytest.raises(GateOutcomeUnknownError):
        _dispatch(_Client(post_send=ConnectionResetError("reset")))


def test_receipt_validation_error_is_wrapped() -> None:
    request = _root()
    response = _response(request, {"status": "accepted", "route_reference": "r" * 501})
    with pytest.raises(GateMalformedReceiptError, match="failed validation"):
        _dispatch(_Client(response=response), request)
