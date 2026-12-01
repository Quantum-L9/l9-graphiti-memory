"""``memory.list``: enumerate records by a keyset cursor (MEM-STATE-01 M-C2).

``search`` cannot enumerate: it needs a query, drops records of zero
relevance and orders by score (spec correction X4). ``list`` is a separate
read operation with no query and no ranking. It walks the records of one or
more namespaces in ascending ``(recorded_at, record_id)`` order and hands back
an opaque cursor for the next page.

Ascending order is what keeps the cursor stable while other writers insert:
a new record is recorded after every record already listed, so it lands
behind the cursor and is reached by a later page. No page shifts, repeats or
skips a record that existed when the walk began.

These are new models. No existing request or response model gains a field,
so a pre-M-C2 client is unaffected by a server that offers ``list`` (D22).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import MemoryClass, MemoryState, OperationStatus
from .identity import require_namespaces
from .memory import MemoryRecord
from .temporal import coerce_utc

#: Bumped whenever the meaning of a list filter or of the cursor changes, so a
#: cursor minted under another canonicalization is refused, never reinterpreted.
LIST_CANONICALIZATION: Final[str] = "memory.list/v1"
LIST_DEFAULT_LIMIT: Final[int] = 50
LIST_MAX_LIMIT: Final[int] = 200
_CURSOR_VERSION: Final[int] = 1


class InvalidListCursor(ValueError):
    """A cursor that is malformed, or was minted for a different listing."""


@dataclass(frozen=True, order=True)
class ListPosition:
    """A point in the ``(recorded_at, record_id)`` order; a page starts after it.

    ``record_id`` compares as its canonical lowercase text, which is the order
    of the UUID's bytes, so every store sorts ties identically.
    """

    recorded_at: datetime
    record_id: str

    @classmethod
    def of(cls, record: MemoryRecord) -> ListPosition:
        return cls(recorded_at=record.temporal.recorded_at, record_id=str(record.record_id))

    def precedes(self, record: MemoryRecord) -> bool:
        """Whether ``record`` lies strictly after this position."""

        return ListPosition.of(record) > self


def list_order_key(record: MemoryRecord) -> ListPosition:
    """The ascending sort key every store must agree with."""

    return ListPosition.of(record)


class MemoryListRequest(BaseModel):
    """One page of a namespace enumeration. There is no query and no ranking."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    namespaces: tuple[str, ...] = Field(min_length=1)
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    include_superseded: bool = False
    include_archived: bool = False
    #: Quarantined records are visible to an administrator only, as ``get``.
    include_quarantined: bool = False
    limit: int = Field(default=LIST_DEFAULT_LIMIT, ge=1, le=LIST_MAX_LIMIT)
    cursor: str | None = None

    @field_validator("namespaces")
    @classmethod
    def _namespaces(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(require_namespaces(value))

    def states(self) -> tuple[MemoryState, ...]:
        """The lifecycle states this page reads, in a fixed order."""

        states = [MemoryState.ACTIVE]
        if self.include_superseded:
            states.append(MemoryState.SUPERSEDED)
        if self.include_archived:
            states.append(MemoryState.ARCHIVED)
        if self.include_quarantined:
            states.append(MemoryState.QUARANTINED)
        return tuple(states)

    def filter_digest(self) -> str:
        """Identity of everything but the position, so a cursor cannot change filters."""

        identity: dict[str, Any] = {
            "canonicalization": LIST_CANONICALIZATION,
            "namespaces": sorted(set(self.namespaces)),
            "states": sorted(state.value for state in self.states()),
            "memory_classes": sorted({item.value for item in self.memory_classes}),
            "tags": sorted(set(self.tags)),
        }
        encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        return "sha256:" + hashlib.sha256(encoded).hexdigest()

    def position(self) -> ListPosition | None:
        """The position this page starts after, or ``None`` for the first page."""

        if self.cursor is None:
            return None
        return decode_list_cursor(self.cursor, filter_digest=self.filter_digest())


def encode_list_cursor(position: ListPosition, *, filter_digest: str) -> str:
    payload = {
        "v": _CURSOR_VERSION,
        "at": coerce_utc(position.recorded_at).isoformat(),  # type: ignore[union-attr]
        "id": position.record_id,
        "f": filter_digest,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_list_cursor(token: str, *, filter_digest: str) -> ListPosition:
    try:
        padded = token + "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeEncodeError, binascii.Error):
        raise InvalidListCursor("list cursor is not a cursor this server issued") from None
    if not isinstance(payload, dict) or payload.get("v") != _CURSOR_VERSION:
        raise InvalidListCursor("list cursor is not a cursor this server issued")
    if payload.get("f") != filter_digest:
        raise InvalidListCursor(
            "list cursor belongs to a listing with other namespaces, states, classes or tags"
        )
    try:
        recorded_at = coerce_utc(datetime.fromisoformat(str(payload["at"])))
        record_id = str(UUID(str(payload["id"])))
    except (KeyError, ValueError):
        raise InvalidListCursor("list cursor is not a cursor this server issued") from None
    assert recorded_at is not None
    return ListPosition(recorded_at=recorded_at, record_id=record_id)


@dataclass(frozen=True)
class RecordPage:
    """One page read by a store, and whether another page follows.

    A store proves ``has_more`` by reading one row past the limit; it never
    guesses.
    """

    records: tuple[MemoryRecord, ...]
    has_more: bool


class MemoryListReceipt(BaseModel):
    """One page of records in ascending ``(recorded_at, record_id)`` order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OperationStatus = OperationStatus.COMPLETE
    list_canonicalization: str = LIST_CANONICALIZATION
    namespaces_authorized: tuple[str, ...]
    states: tuple[MemoryState, ...]
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    limit: int
    records: tuple[MemoryRecord, ...] = ()
    #: Present when another page may follow; pass it back unchanged.
    next_cursor: str | None = None


__all__ = [
    "LIST_CANONICALIZATION",
    "LIST_DEFAULT_LIMIT",
    "LIST_MAX_LIMIT",
    "InvalidListCursor",
    "ListPosition",
    "MemoryListReceipt",
    "MemoryListRequest",
    "RecordPage",
    "decode_list_cursor",
    "encode_list_cursor",
    "list_order_key",
]
