# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/retrieval/deadline.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 3.3.0
#   updated: 2026-12-01

"""Cooperative retrieval deadline (MEM-STATE-01 M-G).

A hydrate request may carry ``deadline_ms``. The service activates a
:class:`Deadline` for the duration of that request; the planner checks it
between retrieval stages, and each store bounds its own queries by the time
left (Postgres ``SET LOCAL statement_timeout``, SQLite a progress handler).

The deadline travels in a :class:`contextvars.ContextVar` rather than through
the ``RecordStore`` port, so no store signature changes and a request without
a deadline runs exactly as before: every hook here is a no-op when no deadline
is active.

An expired deadline is never an empty success (L9-UNKNOWN-001): the caller
reports the result as deferred with whatever was served before expiry.
"""

from __future__ import annotations

import math
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from l9_graphite_memory.errors import L9MemoryError

Clock = Callable[[], float]

#: Smallest store timeout ever applied. A zero Postgres statement timeout means
#: "no timeout", so the bound is clamped to at least one millisecond.
MIN_STORE_TIMEOUT_MS = 1

_CURRENT: ContextVar[Deadline | None] = ContextVar("l9_retrieval_deadline", default=None)


class DeadlineExceeded(L9MemoryError):
    """Raised when retrieval work runs past the active deadline."""

    def __init__(self, stage: str) -> None:
        super().__init__(f"retrieval deadline expired during {stage}")
        self.stage = stage


@dataclass(frozen=True)
class Deadline:
    """A monotonic point in time after which retrieval work must stop."""

    budget_ms: int
    expires_at: float
    clock: Clock = field(default=time.monotonic, repr=False, compare=False)

    @classmethod
    def after_ms(cls, budget_ms: int, *, clock: Clock = time.monotonic) -> Deadline:
        if budget_ms < 1:
            raise ValueError("deadline budget must be at least one millisecond")
        return cls(budget_ms=budget_ms, expires_at=clock() + budget_ms / 1000.0, clock=clock)

    def remaining_ms(self) -> int:
        """Whole milliseconds left, never negative."""
        return max(0, math.floor((self.expires_at - self.clock()) * 1000.0))

    def expired(self) -> bool:
        return self.clock() >= self.expires_at

    def check(self, stage: str) -> None:
        """Raise :class:`DeadlineExceeded` if the deadline has passed."""
        if self.expired():
            raise DeadlineExceeded(stage)


def current_deadline() -> Deadline | None:
    """The deadline active in this context, if any."""
    return _CURRENT.get()


@contextmanager
def active_deadline(deadline: Deadline | None) -> Iterator[Deadline | None]:
    """Activate ``deadline`` for the enclosed work; ``None`` leaves none active."""
    token = _CURRENT.set(deadline)
    try:
        yield deadline
    finally:
        _CURRENT.reset(token)


def deadline_expired() -> bool:
    """True when a deadline is active and has passed."""
    deadline = _CURRENT.get()
    return deadline is not None and deadline.expired()


def store_timeout_ms() -> int | None:
    """Per-query store timeout for the active deadline, or ``None`` without one.

    Raises :class:`DeadlineExceeded` when the deadline has already passed, so a
    store never starts a query it has no time left to run.
    """
    deadline = _CURRENT.get()
    if deadline is None:
        return None
    deadline.check("store query")
    return max(MIN_STORE_TIMEOUT_MS, deadline.remaining_ms())


#: SQLSTATE Postgres reports for a statement cancelled by ``statement_timeout``.
POSTGRES_QUERY_CANCELED = "57014"


def is_deadline_interrupt(exc: BaseException) -> bool:
    """True only when ``exc`` is the deadline stopping work, never another failure.

    That is :class:`DeadlineExceeded`, or (while a deadline is active) the
    SQLite progress-handler interrupt or a Postgres ``query_canceled``
    (SQLSTATE 57014). A connection loss, SQL error or any other exception is a
    real failure even when it lands after the deadline passed, and must keep
    its own error.
    """

    if isinstance(exc, DeadlineExceeded):
        return True
    if _CURRENT.get() is None:
        return False
    if isinstance(exc, sqlite3.OperationalError) and str(exc) == "interrupted":
        return True
    return getattr(exc, "pgcode", None) == POSTGRES_QUERY_CANCELED


def sqlite_progress_interrupt() -> int:
    """SQLite progress handler: a non-zero return interrupts the running query."""
    return 1 if deadline_expired() else 0
