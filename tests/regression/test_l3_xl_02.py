# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l3_xl_02.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-23

"""L3-XL-02: teardown scheduled from a running loop must not be lost.

``_run_sync`` closes an adapter from a synchronous ``close()``. Inside a
running loop it used to call ``loop.create_task(coroutine)`` and drop the
result. The event loop keeps only a weak reference to a task, so a pending
teardown could be garbage-collected before it finished, and an exception it
raised was never retrieved or logged by this package.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import weakref

from l9_graphite_memory.runtime import _run_sync


def _teardown_tasks(loop: asyncio.AbstractEventLoop) -> list[asyncio.Task[object]]:
    current = asyncio.current_task(loop)
    return [task for task in asyncio.all_tasks(loop) if task is not current]


async def test_pending_teardown_survives_garbage_collection() -> None:
    loop = asyncio.get_running_loop()

    async def teardown() -> None:
        # A future nothing else references: the only path to this task is the
        # reference _run_sync keeps.
        await loop.create_future()

    _run_sync(teardown())
    await asyncio.sleep(0)
    tasks = _teardown_tasks(loop)
    assert len(tasks) == 1
    task_ref = weakref.ref(tasks[0])
    del tasks

    gc.collect()

    task = task_ref()
    assert task is not None, "pending teardown task was garbage-collected"
    assert not task.done()
    task.cancel()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert task.cancelled()


async def test_teardown_exception_is_logged(caplog) -> None:
    async def teardown() -> None:
        raise RuntimeError("teardown boom")

    with caplog.at_level(logging.ERROR, logger="l9.memory.runtime"):
        _run_sync(teardown())
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    records = [r for r in caplog.records if r.name == "l9.memory.runtime"]
    assert records, "teardown exception was not logged by the runtime"
    assert any(r.exc_info and isinstance(r.exc_info[1], RuntimeError) for r in records), records


async def test_completed_teardown_releases_its_reference() -> None:
    loop = asyncio.get_running_loop()
    finished = asyncio.Event()

    async def teardown() -> None:
        finished.set()

    _run_sync(teardown())
    tasks = _teardown_tasks(loop)
    assert len(tasks) == 1
    task_ref = weakref.ref(tasks[0])
    del tasks
    await finished.wait()
    await asyncio.sleep(0)

    gc.collect()

    assert task_ref() is None, "completed teardown task is still referenced"


def test_without_a_running_loop_teardown_runs_to_completion() -> None:
    ran: list[bool] = []

    async def teardown() -> None:
        ran.append(True)

    _run_sync(teardown())

    assert ran == [True]
