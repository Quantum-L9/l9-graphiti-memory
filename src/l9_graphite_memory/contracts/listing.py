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
from .temporal import coerce_utc, require_utc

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

    @classmethod
    def from_row(cls, recorded_at: datetime | str, record_id: object) -> ListPosition:
        """A position from a store row's ``recorded_at`` and ``record_id`` columns.

        SQLite returns the stored ISO text; PostgreSQL returns an aware
        ``datetime``. Both are normalized to UTC exactly as a persisted datetime
        is read back (``coerce_utc``), so this equals :meth:`of` for the decoded
        record that owns the row.
        """

        at = (
            recorded_at
            if isinstance(recorded_at, datetime)
            else datetime.fromisoformat(str(recorded_at))
        )
        normalized = coerce_utc(at)
        assert normalized is not None
        return cls(recorded_at=normalized, record_id=str(record_id))

    def precedes(self, record: MemoryRecord) -> bool:
        """Whether ``record`` lies strictly after this position."""

        return ListPosition.of(record) > self


@dataclass(frozen=True)
class ListSelectors:
    """What a page selects besides its namespaces and states.

    The same selectors ``search`` has (M-C1), each matched exactly as there:
    ``author`` is ``provenance.source_agent_id``, ``recorded_after`` is
    exclusive, ``idempotency_key`` is equality, and every tag must be held.
    """

    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    author: str | None = None
    recorded_after: datetime | None = None
    idempotency_key: str | None = None

    def admits(self, record: MemoryRecord) -> bool:
        """The reference predicate; every store must agree with it."""

        return (
            (not self.memory_classes or record.memory_class in self.memory_classes)
            and set(self.tags) <= set(record.tags)
            and (self.recorded_after is None or record.temporal.recorded_at > self.recorded_after)
            and (self.author is None or record.provenance.source_agent_id == self.author)
            and (self.idempotency_key is None or record.idempotency_key == self.idempotency_key)
        )


#: No selector: every record of the namespaces and states.
NO_LIST_SELECTORS: Final[ListSelectors] = ListSelectors()


def list_order_key(record: MemoryRecord) -> ListPosition:
    """The ascending sort key every store must agree with."""

    return ListPosition.of(record)


class MemoryListRequest(BaseModel):
    """One page of a namespace enumeration. There is no query and no ranking."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    namespaces: tuple[str, ...] = Field(min_length=1)
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    # M-C1 selectors, with the meaning they have on ``search``.
    author: str | None = Field(default=None, min_length=1, max_length=200)
    recorded_after: datetime | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=300)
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

    @field_validator("recorded_after")
    @classmethod
    def _recorded_after(cls, value: datetime | None) -> datetime | None:
        return require_utc(value)

    def selectors(self) -> ListSelectors:
        return ListSelectors(
            memory_classes=self.memory_classes,
            tags=self.tags,
            author=self.author,
            recorded_after=self.recorded_after,
            idempotency_key=self.idempotency_key,
        )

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
            "author": self.author,
            "recorded_after": (
                None if self.recorded_after is None else self.recorded_after.isoformat()
            ),
            "idempotency_key": self.idempotency_key,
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
            "list cursor belongs to a listing with other namespaces, states or selectors"
        )
    try:
        recorded_at = coerce_utc(datetime.fromisoformat(str(payload["at"])))
        record_id = str(UUID(str(payload["id"])))
    except (KeyError, ValueError):
        raise InvalidListCursor("list cursor is not a cursor this server issued") from None
    assert recorded_at is not None
    return ListPosition(recorded_at=recorded_at, record_id=record_id)


@dataclass(frozen=True)
class RefusedRow:
    """A stored row that ``SchemaRegistry.read_record`` refused (MEM-I8b).

    Internal to the store port: no MCP or CLI response schema carries it.
    ``record_id`` is the row's stored ``record_id`` column; ``stored_digest``
    is the SHA-256 of the row's stored ``record_json`` text, so a change to
    the stored row changes the digest even though it cannot be decoded.
    """

    record_id: str
    stored_digest: str

    @classmethod
    def of(cls, record_id: object, record_json: str) -> RefusedRow:
        return cls(
            record_id=str(record_id),
            stored_digest=hashlib.sha256(record_json.encode("utf-8")).hexdigest(),
        )


@dataclass(frozen=True)
class RecordPage:
    """One page read by a store, and whether another page follows.

    A store proves ``has_more`` by reading one row past the limit; it never
    guesses. ``refused`` names rows of the page that could not be decoded;
    they are reported, never silently dropped (MEM-I8b). ``scanned_position``
    is the position of the last row of the page -- decoded or refused -- and is
    ``None`` for an empty page, so a page whose rows are all refused still
    yields a cursor that advances past them.
    """

    records: tuple[MemoryRecord, ...]
    has_more: bool
    refused: tuple[RefusedRow, ...] = ()
    scanned_position: ListPosition | None = None


class MemoryListReceipt(BaseModel):
    """One page of records in ascending ``(recorded_at, record_id)`` order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OperationStatus = OperationStatus.COMPLETE
    list_canonicalization: str = LIST_CANONICALIZATION
    namespaces_authorized: tuple[str, ...]
    states: tuple[MemoryState, ...]
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    author: str | None = None
    recorded_after: datetime | None = None
    idempotency_key: str | None = None
    limit: int
    records: tuple[MemoryRecord, ...] = ()
    #: Present when another page may follow; pass it back unchanged.
    next_cursor: str | None = None


__all__ = [
    "LIST_CANONICALIZATION",
    "LIST_DEFAULT_LIMIT",
    "LIST_MAX_LIMIT",
    "NO_LIST_SELECTORS",
    "InvalidListCursor",
    "ListPosition",
    "ListSelectors",
    "MemoryListReceipt",
    "MemoryListRequest",
    "RecordPage",
    "RefusedRow",
    "decode_list_cursor",
    "encode_list_cursor",
    "list_order_key",
]
