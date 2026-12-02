# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/export_bundle.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""Governed export bundles (MEM-STATE-01 M-F; ADR-053 checkpoint integrity).

An export is a digest-bound bundle of a selection as of a transaction time.
It is a read: nothing is written, projected or projected away. The bundle is
sealed with :class:`~l9_graphite_memory.integrity.checkpoint.CheckpointIntegrity`,
so a consumer can prove the records it holds are the records the exporter
selected, and an operator who configured
``L9_MEMORY_EXPORT_SIGNING_KEY`` gets an HMAC signature over the same digest.

The selection follows the as-of semantics of ``search`` (M-E): a record is in
the bundle when it was recorded at or before ``as_of`` and its lifecycle state
*at* ``as_of`` was ``active``, ``superseded`` or ``archived``. Quarantined,
rejected, deletion-pending and deleted records are excluded, as are
consent-bound records (identity and preference content carries a
:class:`ConsentGrant`; its revocation semantics are not a bulk-export
decision). Deletion wins over ``as_of``: a record whose current state is
deletion-pending or deleted is excluded whatever it held at ``as_of``, because
verified deletion has already redacted its canonical content. Records recorded
after ``as_of`` are excluded. Every exclusion is counted, never silent.

The caller's own read grants gate the selection: every namespace needs a
``READ`` grant, and the store confines the walk to the principal's tenant, so
one tenant's export never names another's record.
"""

from __future__ import annotations

import hmac
import os
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from l9_graphite_memory.authz import NamespacePolicy
from l9_graphite_memory.contracts import (
    AuthorizationAction,
    Confidence,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemoryRecord,
    MemoryState,
    Provenance,
    TemporalCoordinates,
)
from l9_graphite_memory.contracts.listing import ListPosition, ListSelectors
from l9_graphite_memory.contracts.temporal import coerce_utc
from l9_graphite_memory.errors import AuthorizationError, L9MemoryError
from l9_graphite_memory.integrity.checkpoint import CheckpointEnvelope, CheckpointIntegrity
from l9_graphite_memory.ports import Clock, RecordStore, SystemClock

#: Bumped whenever the meaning of the selection, the record shape or the
#: digest payload changes, so a verifier never accepts another canonicalization.
EXPORT_SCHEMA_VERSION = "memory.export/v1"
#: One page of the store walk. The walk is keyset-ordered, so the size is a
#: throughput knob, never a semantic one.
EXPORT_PAGE_LIMIT = 200
#: The states an export enumerates. Everything is enumerated so every
#: exclusion can be counted; only the states live at ``as_of`` are included.
_EXPORT_STATES: tuple[MemoryState, ...] = (
    MemoryState.CANDIDATE,
    MemoryState.ACTIVE,
    MemoryState.SUPERSEDED,
    MemoryState.ARCHIVED,
    MemoryState.QUARANTINED,
    MemoryState.REJECTED,
    MemoryState.DELETION_PENDING,
    MemoryState.DELETED,
)
_INCLUDED_STATES = frozenset(
    {MemoryState.ACTIVE, MemoryState.SUPERSEDED, MemoryState.ARCHIVED}
)
#: The environment variable that carries an optional export signing key
#: (operator data, never source). Unset means an unsigned digest envelope.
EXPORT_SIGNING_KEY_VARIABLE = "L9_MEMORY_EXPORT_SIGNING_KEY"
DEFAULT_MAX_RECORDS = 10_000
MAX_RECORDS_CEILING = 50_000


class ExportLimitExceeded(L9MemoryError):
    """The selection is larger than the bundle's declared ceiling."""


class ExportRequest(BaseModel):
    """One governed export: authorized namespaces, as of a transaction time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    namespaces: tuple[str, ...] = Field(min_length=1)
    #: Transaction time the selection is read at. ``None`` means "now", the
    #: exporter's clock, captured once so the whole walk shares one instant.
    as_of: datetime | None = None
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    #: Hard ceiling on selected records. Exceeding it refuses the export
    #: instead of truncating it: a bundle is a digest of the selection, and a
    #: truncated one would claim to be something it is not.
    max_records: int = Field(default=DEFAULT_MAX_RECORDS, ge=1, le=MAX_RECORDS_CEILING)

    @field_validator("as_of")
    @classmethod
    def require_utc_as_of(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        normalized = coerce_utc(value)
        if normalized is None:
            raise ValueError("as_of must be a UTC instant")
        return normalized


class ExportRecord(BaseModel):
    """One selected record, with its lifecycle state then and now."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: UUID
    namespace: str
    memory_class: MemoryClass
    content: str
    assertion: MemoryAssertion | None = None
    temporal: TemporalCoordinates
    provenance: Provenance
    confidence: Confidence
    tags: tuple[str, ...] = ()
    state_at_as_of: MemoryState
    state_now: MemoryState
    normalized_digest: str
    original_digest: str
    idempotency_key: str
    supersedes: tuple[UUID, ...] = ()
    references: tuple[UUID, ...] = ()
    created_by: str
    created_at: datetime

    @classmethod
    def of(cls, record: MemoryRecord, state_at_as_of: MemoryState) -> ExportRecord:
        return cls(
            record_id=record.record_id,
            namespace=record.namespace,
            memory_class=record.memory_class,
            content=record.content,
            assertion=record.assertion,
            temporal=record.temporal,
            provenance=record.provenance,
            confidence=record.confidence,
            tags=record.tags,
            state_at_as_of=state_at_as_of,
            state_now=record.state,
            normalized_digest=record.normalized_digest,
            original_digest=record.original_digest,
            idempotency_key=record.idempotency_key,
            supersedes=record.supersedes,
            references=record.references,
            created_by=record.created_by,
            created_at=record.created_at,
        )


class ExportExclusions(BaseModel):
    """Why records were left out. Counts, never content."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate: int = 0
    quarantined: int = 0
    rejected: int = 0
    deletion_pending: int = 0
    deleted: int = 0
    consent_bound: int = 0
    recorded_after: int = 0


class ExportBundle(BaseModel):
    """A sealed selection of canonical records."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = EXPORT_SCHEMA_VERSION
    bundle_id: UUID
    tenant_id: str
    namespaces: tuple[str, ...]
    as_of: datetime
    created_at: datetime
    memory_classes: tuple[MemoryClass, ...] = ()
    tags: tuple[str, ...] = ()
    record_count: int
    records: tuple[ExportRecord, ...]
    exclusions: ExportExclusions
    checkpoint: CheckpointEnvelope


def export_signing_key_from_env() -> bytes | None:
    """The optional operator signing key, or ``None`` when unset.

    Read here, once, so the CLI and the service agree on the one variable and
    an empty value is "unset", never an empty HMAC key.
    """

    value = os.environ.get(EXPORT_SIGNING_KEY_VARIABLE, "")
    return value.encode("utf-8") if value else None


def _checkpoint_state(bundle: ExportBundle) -> dict[str, Any]:
    """The exact content the digest binds. ``model_dump(mode="json")`` makes
    every nested UUID and instant a canonical string before ``canonical_json``
    sorts the mapping, so the verifier rebuilds the same payload."""

    return {
        "schema_version": bundle.schema_version,
        "bundle_id": str(bundle.bundle_id),
        "tenant_id": bundle.tenant_id,
        "namespaces": list(bundle.namespaces),
        "as_of": bundle.as_of.isoformat(),
        "created_at": bundle.created_at.isoformat(),
        "memory_classes": [item.value for item in bundle.memory_classes],
        "tags": list(bundle.tags),
        "record_count": bundle.record_count,
        "records": [record.model_dump(mode="json") for record in bundle.records],
        "exclusions": bundle.exclusions.model_dump(mode="json"),
    }


def build_export_bundle(
    store: RecordStore,
    namespace_policy: NamespacePolicy,
    principal: MemoryPrincipal,
    request: ExportRequest,
    *,
    clock: Clock | None = None,
    signing_key: bytes | None = None,
) -> ExportBundle:
    """Read the authorized selection at ``as_of`` and seal it (ADR-053)."""

    clock = clock or SystemClock()
    namespaces = tuple(dict.fromkeys(request.namespaces))
    for namespace in namespaces:
        namespace_policy.require(principal, AuthorizationAction.READ, namespace)
    as_of = request.as_of if request.as_of is not None else clock.now()
    created_at = clock.now()
    selectors = ListSelectors(
        memory_classes=request.memory_classes,
        tags=request.tags,
    )
    records: list[ExportRecord] = []
    exclusions = {
        "candidate": 0,
        "quarantined": 0,
        "rejected": 0,
        "deletion_pending": 0,
        "deleted": 0,
        "consent_bound": 0,
        "recorded_after": 0,
    }
    position: ListPosition | None = None
    while True:
        page = store.list_record_page(
            principal.tenant_id,
            namespaces,
            states=_EXPORT_STATES,
            selectors=selectors,
            after=position,
            limit=EXPORT_PAGE_LIMIT,
        )
        if page.records:
            states_then = store.get_record_states_as_of(
                principal.tenant_id,
                tuple(record.record_id for record in page.records),
                as_of,
            )
            for record in page.records:
                if record.state in (MemoryState.DELETION_PENDING, MemoryState.DELETED):
                    # Deletion wins over as-of: a tombstone's content is gone
                    # from canonical state, so no export reconstructs it.
                    exclusions[record.state.value] += 1
                    continue
                if record.temporal.recorded_at > as_of:
                    exclusions["recorded_after"] += 1
                    continue
                state_then = states_then.get(record.record_id)
                if state_then is None:
                    # Not recorded at as_of: the store's own predicate says so.
                    exclusions["recorded_after"] += 1
                    continue
                if state_then not in _INCLUDED_STATES:
                    exclusions[state_then.value] += 1
                    continue
                if record.consent is not None:
                    exclusions["consent_bound"] += 1
                    continue
                records.append(ExportRecord.of(record, state_then))
                if len(records) > request.max_records:
                    raise ExportLimitExceeded(
                        f"the selection exceeds max_records={request.max_records}; "
                        "narrow the namespaces, filters or as_of, or raise the ceiling "
                        "up to the contract maximum"
                    )
            position = ListPosition.of(page.records[-1])
        if not page.has_more or not page.records:
            break
    bundle_id = uuid4()
    bundle = ExportBundle(
        bundle_id=bundle_id,
        tenant_id=principal.tenant_id,
        namespaces=namespaces,
        as_of=as_of,
        created_at=created_at,
        memory_classes=request.memory_classes,
        tags=request.tags,
        record_count=len(records),
        records=tuple(records),
        exclusions=ExportExclusions(**exclusions),
        # Placeholder: replaced below once the content exists to bind.
        checkpoint=CheckpointEnvelope(
            schema_version=EXPORT_SCHEMA_VERSION,
            checkpoint_id=str(bundle_id),
            state={},
            digest="0" * 64,
        ),
    )
    envelope = CheckpointIntegrity.seal(
        EXPORT_SCHEMA_VERSION,
        str(bundle_id),
        _checkpoint_state(bundle),
        signing_key=signing_key,
    )
    return bundle.model_copy(update={"checkpoint": envelope})


def verify_export_bundle(
    bundle: ExportBundle,
    *,
    signing_key: bytes | None = None,
    require_signature: bool = False,
) -> bool:
    """Whether the bundle still hashes (and, when asked, signs) as sealed.

    Any edit to a record, an exclusion count or the selection coordinates
    changes the digest; an envelope whose declared digest is not the content's
    is refused. A signature is verified only when one is required or present.
    """

    state = _checkpoint_state(bundle)
    expected = CheckpointIntegrity.digest(
        bundle.schema_version, str(bundle.bundle_id), state
    )
    if not hmac.compare_digest(expected, bundle.checkpoint.digest):
        return False
    if bundle.checkpoint.signature is not None and signing_key is None:
        # A signed bundle cannot be verified without its key; do not report
        # integrity on evidence that was not checked.
        return False
    return CheckpointIntegrity.verify(
        bundle.checkpoint,
        signing_key=signing_key,
        require_signature=require_signature,
    )


__all__ = [
    "DEFAULT_MAX_RECORDS",
    "EXPORT_SCHEMA_VERSION",
    "EXPORT_SIGNING_KEY_VARIABLE",
    "ExportBundle",
    "ExportExclusions",
    "ExportLimitExceeded",
    "ExportRecord",
    "ExportRequest",
    "build_export_bundle",
    "export_signing_key_from_env",
    "verify_export_bundle",
]
