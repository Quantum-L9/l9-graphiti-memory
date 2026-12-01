# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/services/corrections.py
#   layer: service
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-01

"""Correction records (MEM-STATE-01 M-E, R3 = AUTHORITY).

A correction is an ordinary write: a record whose ``references`` name the
corrected record id and that carries the tag ``corrects:<record_id>``. It needs
the WRITE right the door already grants and nothing else. It does not retire
or supersede the corrected record; retirement stays with deterministic
maintenance under MAINTAIN (ADR-007 unchanged, F06 holds). Readers rank an
active correction above the record it names (``superseded-pending``).

At admission this module checks that a correction is well formed; it runs
after authorization allows the write, so a denied principal never causes a
store lookup (F12). At read time it decides which corrections are active and
how far each corrected record sits from the head of its chain.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from uuid import UUID

from l9_graphite_memory.contracts import MemoryRecord, MemoryState
from l9_graphite_memory.errors import AdmissionError, AuthorizationError

#: Tag prefix that marks a record as a correction of the named record id.
CORRECTS_TAG_PREFIX = "corrects:"
#: Tag prefixes of a stable key whose chain has a current view (``<prefix>:<id>``).
STABLE_KEY_PREFIXES = frozenset({"decision", "constraint"})
#: ``SearchHit.matched_by`` entry naming one active correction of the hit.
#: Carried in an existing response field, so a client pinned before M-0
#: (3.0.1, strict response models) parses the receipt unchanged (D22).
SUPERSEDED_PENDING_PREFIX = "superseded-pending:"
#: States a record may hold now and still have stood at an earlier time.
_AS_OF_STATES = frozenset({MemoryState.ACTIVE, MemoryState.SUPERSEDED})


def corrected_record_ids(tags: Iterable[str]) -> tuple[str, ...]:
    """The raw ids named by ``corrects:`` tags, in tag order, without duplicates."""

    return tuple(
        dict.fromkeys(
            tag[len(CORRECTS_TAG_PREFIX) :] for tag in tags if tag.startswith(CORRECTS_TAG_PREFIX)
        )
    )


def corrects_tag(record_id: UUID) -> str:
    """The canonical tag a correction of ``record_id`` carries."""

    return f"{CORRECTS_TAG_PREFIX}{record_id}"


def validate_correction(
    *,
    tenant_id: str,
    namespace: str,
    tags: Iterable[str],
    references: Iterable[UUID],
    lookup: Callable[[str, UUID], MemoryRecord | None],
    writer_is_hook: bool = False,
) -> tuple[UUID, ...]:
    """Check every ``corrects:`` tag on a write and return the corrected ids.

    Each tag must name a canonical lowercase record id that the write also
    lists in ``references``, and that record must exist in the same tenant and
    namespace. A missing record and one in another namespace are refused with
    the same message, so the refusal discloses nothing outside the namespace
    the writer is authorized for. A write without ``corrects:`` tags is not a
    correction and is returned ``()`` without any store lookup. A hook
    principal (``writer_is_hook``) is refused any correction.
    """

    raw_ids = corrected_record_ids(tags)
    if not raw_ids:
        return ()
    if writer_is_hook:
        # A hook captures session state; it never authors a correction of
        # canonical memory (F06 for hooks, D41). Refused before any lookup.
        raise AuthorizationError("a hook principal cannot write a correction (corrects: tag)")
    referenced = set(references)
    corrected: list[UUID] = []
    for raw in raw_ids:
        try:
            record_id = UUID(raw)
        except ValueError:
            raise AdmissionError(
                f"tag {CORRECTS_TAG_PREFIX}{raw} does not name a record id"
            ) from None
        if str(record_id) != raw:
            raise AdmissionError(
                f"tag {CORRECTS_TAG_PREFIX}{raw} must use the canonical lowercase record id "
                f"{record_id}"
            )
        if record_id not in referenced:
            raise AdmissionError(
                f"tag {corrects_tag(record_id)} must name a record id listed in references"
            )
        target = lookup(tenant_id, record_id)
        if target is None or target.namespace != namespace:
            raise AdmissionError(
                f"corrected record {record_id} is not a record in namespace {namespace}"
            )
        corrected.append(record_id)
    return tuple(corrected)


def superseded_pending_mark(correction_id: UUID) -> str:
    """The ``matched_by`` entry that marks a hit as corrected by ``correction_id``."""

    return f"{SUPERSEDED_PENDING_PREFIX}{correction_id}"


def pending_corrections(matched_by: Iterable[str]) -> tuple[UUID, ...]:
    """The correction ids a hit's ``matched_by`` marks it superseded-pending by.

    Empty means the record is current. Only entries this module wrote are
    read; anything else in ``matched_by`` is a retrieval strategy name.
    """

    return tuple(
        UUID(entry[len(SUPERSEDED_PENDING_PREFIX) :])
        for entry in matched_by
        if entry.startswith(SUPERSEDED_PENDING_PREFIX)
    )


def is_active_correction(
    record: MemoryRecord,
    corrected: UUID,
    *,
    recorded_by: datetime,
    as_of: datetime | None = None,
) -> bool:
    """True when ``record`` is an active correction of ``corrected`` for this read.

    The record must carry ``corrects:<corrected>``, list ``corrected`` in
    ``references``, and have been recorded no later than the read's
    transaction-time bound ``recorded_by``. Without ``as_of`` it must be
    ``ACTIVE`` now. With ``as_of`` it must have been in canonical state then
    (recorded by then, not yet superseded then), whatever its state now, so an
    as-of read sees the corrections that stood at that time.
    """

    if corrected not in record.references or corrects_tag(corrected) not in record.tags:
        return False
    if record.temporal.recorded_at > recorded_by:
        return False
    if as_of is None:
        return record.state is MemoryState.ACTIVE
    return record.state in _AS_OF_STATES and record.temporal.present_as_of(as_of)


def correction_distances(pending: Mapping[UUID, tuple[UUID, ...]]) -> dict[UUID, int]:
    """Steps from each corrected record to the head of its correction chain.

    ``pending`` maps a record to the corrections naming it. A record no active
    correction names is at distance 0; otherwise its distance is one more than
    the nearest of its corrections. Corrections always name an older, existing
    record, so the graph has no cycles; a guard keeps a malformed store from
    looping regardless.
    """

    distances: dict[UUID, int] = {}

    def distance(record_id: UUID, trail: frozenset[UUID]) -> int:
        if record_id in distances:
            return distances[record_id]
        correctors = pending.get(record_id, ())
        if not correctors or record_id in trail:
            value = 0
        else:
            value = 1 + min(distance(item, trail | {record_id}) for item in correctors)
        distances[record_id] = value
        return value

    for record_id in pending:
        distance(record_id, frozenset())
    return distances


__all__ = [
    "CORRECTS_TAG_PREFIX",
    "STABLE_KEY_PREFIXES",
    "SUPERSEDED_PENDING_PREFIX",
    "corrected_record_ids",
    "correction_distances",
    "corrects_tag",
    "is_active_correction",
    "pending_corrections",
    "superseded_pending_mark",
    "validate_correction",
]
