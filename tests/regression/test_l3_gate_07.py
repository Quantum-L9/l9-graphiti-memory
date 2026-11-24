# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_gate_07.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""GATE-07: Gate health is Gate's verdict, not "the body was a dict".

Red on 16491ab: ``CanonicalGateClient.ahealth`` reported any dict body healthy,
including ``{"status": "down"}`` and ``{"ok": false}``.
"""

from __future__ import annotations

from typing import Any

import pytest

from l9_graphite_memory.integrations.gate_client import CanonicalGateClient


class _Client:
    def __init__(self, body: Any) -> None:
        self.body = body

    async def health(self) -> Any:
        return self.body


def _health(body: Any) -> dict[str, Any]:
    return CanonicalGateClient(sdk_client=_Client(body), packet_type=object).health()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"version": "1.0.1"},
        {"status": "down"},
        {"status": "degraded"},
        {"ok": False},
        {"ok": "true"},
        {"ok": True, "status": "down"},
        {"ok": False, "status": "ok"},
        ["ok"],
    ],
)
def test_unhealthy_or_undecidable_body_is_not_healthy(body: Any) -> None:
    report = _health(body)
    assert report["healthy"] is False
    assert report["configured"] is True
    assert report["status"] == "unavailable"


@pytest.mark.parametrize(
    "body",
    [{"status": "ok", "version": "1.0.1"}, {"ok": True}, {"status": "Healthy", "ok": True}],
)
def test_healthy_body_is_healthy(body: Any) -> None:
    report = _health(body)
    assert report["healthy"] is True
    assert report["status"] == "available"
