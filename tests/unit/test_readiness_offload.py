# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_readiness_offload.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-03

"""Readiness probes never block the event loop (audit F-004).

``MemoryRuntime.readiness`` called the blocking store health and the graph
capability probe on the event loop. With an unreachable optional Neo4j backend
the graph probe spends its whole bounded retry window, so every request on the
server, /readyz included, went unanswered (v3.4.4 release-container carrier
smoke, run 47222223778). The probes now run in worker threads.
"""

from __future__ import annotations

import asyncio
import threading
import time

from l9_graphite_memory.config import MemorySettings
from tests.unit.test_active_memory_runtime import _binding, _runtime

SLOW = 0.4


def test_slow_probes_do_not_stall_other_coroutines(tmp_path) -> None:
    runtime = _runtime(MemorySettings(), _binding(), tmp_path)
    loop_thread: list[int] = []
    probe_threads: list[int] = []

    real_health = runtime.service.health
    real_report = runtime.graph_service.capability_report

    def slow_health():  # type: ignore[no-untyped-def]
        probe_threads.append(threading.get_ident())
        time.sleep(SLOW)
        return real_health()

    def slow_report(*, refresh: bool = False):  # type: ignore[no-untyped-def]
        probe_threads.append(threading.get_ident())
        time.sleep(SLOW)
        return real_report(refresh=refresh)

    runtime.service.health = slow_health  # type: ignore[method-assign]
    runtime.graph_service.capability_report = slow_report  # type: ignore[method-assign]

    async def scenario() -> tuple[object, int]:
        loop_thread.append(threading.get_ident())
        ticks = 0

        async def ticker() -> None:
            nonlocal ticks
            while True:
                await asyncio.sleep(0.02)
                ticks += 1

        task = asyncio.create_task(ticker())
        report = await runtime.readiness()
        task.cancel()
        return report, ticks

    report, ticks = asyncio.run(scenario())
    # Two probes of SLOW seconds each: the loop kept running throughout them.
    assert ticks >= int(2 * SLOW / 0.02) // 2, ticks
    assert probe_threads and all(ident != loop_thread[0] for ident in probe_threads)
    assert getattr(report, "families", None)
