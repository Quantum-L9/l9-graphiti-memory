# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/observability/access_log.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-12-01

"""One structured access-log line per canonical read.

A read used to leave no trace of who read. This line makes "agent B read
agent A's memory" provable from the service: it names the reading actor and
the records served, and the records carry the writer's provenance.

The line carries the reader's server-derived ``agent_id`` and surface
reference and nothing else that identifies a caller: never the token
subject (``principal_id``), the user id, the OAuth client id, or any
credential. ``agent_id`` is an actor coordinate, not a person.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from l9_graphite_memory.contracts import MemoryPrincipal

#: The logger every read is reported on. Operators route it on its own.
ACCESS_LOGGER_NAME = "l9.memory.access"

#: The ``event`` field of every access line.
READ_EVENT = "memory.read"

#: Record ids listed on one line; a longer result is counted, not listed.
MAX_LOGGED_RECORD_IDS = 200

ReadOperation = Literal["get", "search", "hydrate"]
ReadOutcome = Literal["served", "not_found", "denied"]

access_log = logging.getLogger(ACCESS_LOGGER_NAME)


def log_read(
    principal: MemoryPrincipal,
    *,
    operation: ReadOperation,
    outcome: ReadOutcome,
    namespaces: Iterable[str] = (),
    record_ids: Iterable[UUID] = (),
    receipt_id: UUID | None = None,
) -> None:
    """Emit the access line for one read by *principal*."""

    ids = [str(value) for value in record_ids]
    access_log.info(
        "%s %s %s",
        READ_EVENT,
        operation,
        outcome,
        extra={
            "event": READ_EVENT,
            "operation": operation,
            "outcome": outcome,
            "reader_agent_id": principal.agent_id,
            "reader_surface_ref": principal.surface_ref,
            "reader_principal_type": principal.principal_type,
            "auth_method": principal.auth_method,
            "namespaces": sorted(set(namespaces)),
            "record_ids": ids[:MAX_LOGGED_RECORD_IDS],
            "record_count": len(ids),
            "receipt_id": str(receipt_id) if receipt_id is not None else None,
        },
    )
