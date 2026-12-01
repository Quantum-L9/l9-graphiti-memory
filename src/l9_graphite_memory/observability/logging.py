# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/observability/logging.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Small JSON logging layer with no mandatory third-party dependency."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

if TYPE_CHECKING:
    from l9_graphite_memory.contracts import MemoryPrincipal

_STANDARD_FIELDS = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
}


class JsonFormatter(logging.Formatter):
    """Serialize log records as single-line JSON evidence."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_FIELDS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True, default=str)


def configure_logging(level: str = "INFO", *, json_output: bool = True) -> None:
    """Configure process logging once for CLI and server entrypoints."""

    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        JsonFormatter() if json_output else logging.Formatter("%(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))


def get_logger(name: str) -> logging.Logger:
    """Return a standard logger that accepts structured values through ``extra``."""

    return logging.getLogger(name)


# --- the read access log ---------------------------------------------------
#
# One structured access-log line per canonical read.
# A read used to leave no trace of who read. This line makes "agent B read
# agent A's memory" provable from the service: it names the reading actor and
# the records served, and the records carry the writer's provenance.
#
# The line carries the reader's server-derived ``agent_id`` and surface
# reference and nothing else that identifies a caller: never the token
# subject (``principal_id``), the user id, the OAuth client id, or any
# credential. ``agent_id`` is an actor coordinate, not a person.

#: The logger every read is reported on. Operators route it on its own.
ACCESS_LOGGER_NAME = "l9.memory.access"

#: The ``event`` field of every access line.
READ_EVENT = "memory.read"

#: Record ids listed on one line; a longer result is counted, not listed.
MAX_LOGGED_RECORD_IDS = 200

ReadOperation = Literal["get", "search", "hydrate"]
#: ``error`` is any other terminal failure (store, validation); the read still fails.
ReadOutcome = Literal["served", "not_found", "denied", "error"]

access_log = logging.getLogger(ACCESS_LOGGER_NAME)


def reader_attribution(principal: MemoryPrincipal) -> dict[str, str | None]:
    """Who read: the reader's server-derived agent id and surface reference.

    The one definition shared by the access line and the read receipts
    (``SearchReceipt``, ``HydrationResult``), so both name the reader the same
    way and neither carries a token subject, user id, client id or credential.
    """

    return {
        "reader_agent_id": principal.agent_id,
        "reader_surface_ref": principal.surface_ref,
    }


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
            **reader_attribution(principal),
            "reader_principal_type": principal.principal_type,
            "auth_method": principal.auth_method,
            "namespaces": sorted(set(namespaces)),
            "record_ids": ids[:MAX_LOGGED_RECORD_IDS],
            "record_count": len(ids),
            "receipt_id": str(receipt_id) if receipt_id is not None else None,
        },
    )
