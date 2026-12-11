# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/contracts/requests.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Service requests. Identity is intentionally not client-writable here."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import ConfidenceMethod, EvidenceKind, MemoryClass, MemoryState
from .evidence import Confidence, EvidenceRef, Provenance
from .identity import NAMESPACE_MAX_LENGTH, require_namespace, require_namespaces
from .memory import MemoryAssertion
from .privacy import ConsentGrant
from .temporal import require_utc, utc_now

#: ``owner/name`` of a GitHub repository (ADR-111). The owner is a GitHub
#: login (letters, digits, hyphens); the name adds ``.`` and ``_``.
_REPOSITORY = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_REPOSITORY_URL_PREFIXES = (
    "https://github.com/",
    "http://github.com/",
    "ssh://git@github.com/",
    "git@github.com:",
)


def require_repository(value: str) -> str:
    """Return *value* as ``owner/name``, else raise ``ValueError`` (ADR-111).

    A GitHub URL or SSH remote is reduced to ``owner/name``; anything that is
    still not ``owner/name`` is refused, with the expected form in the message.
    """

    candidate = value.strip()
    for prefix in _REPOSITORY_URL_PREFIXES:
        if candidate.startswith(prefix):
            candidate = candidate.removeprefix(prefix)
            break
    candidate = candidate.removesuffix(".git").strip("/")
    if not _REPOSITORY.fullmatch(candidate) or candidate.endswith("/.") or "/.." in candidate:
        raise ValueError(
            f"repository {value!r} is not owner/name (for example Quantum-L9/l9-graphiti-memory)"
        )
    return candidate


def require_optional_repository(value: str | None) -> str | None:
    """:func:`require_repository` for an optional field; ``None`` stays ``None``."""

    return None if value is None else require_repository(value)


class MemoryWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(min_length=1, max_length=NAMESPACE_MAX_LENGTH)
    memory_class: MemoryClass = MemoryClass.OBSERVATION
    content: str = Field(min_length=1, max_length=64_000)
    assertion: MemoryAssertion | None = None
    provenance: Provenance
    evidence: tuple[EvidenceRef, ...] = ()
    confidence: Confidence = Field(default_factory=Confidence)
    valid_from: datetime = Field(default_factory=utc_now)
    valid_to: datetime | None = None
    source_observed_at: datetime | None = None
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Explicit operation identity. Two calls that carry the same key are the
    # same operation, so the second is a retry and dedupes. Omitting it means
    # "this is a new operation": identical content submitted twice without a
    # key is admitted twice, and semantic duplication is resolved later by
    # scheduled maintenance rather than at admission (ADR-071).
    # An empty key is no operation identity at all, so it is refused rather
    # than persisted as one (L1-002).
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=300)
    supersedes: tuple[UUID, ...] = ()
    references: tuple[UUID, ...] = ()
    consent: ConsentGrant | None = None
    dry_run: bool = False

    @field_validator("namespace")
    @classmethod
    def literal_namespace(cls, value: str) -> str:
        return require_namespace(value)

    @field_validator("valid_from", "valid_to", "source_observed_at")
    @classmethod
    def require_utc_coordinates(cls, value: datetime | None) -> datetime | None:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_evidence(self) -> MemoryWriteRequest:
        if self.confidence.method in {
            ConfidenceMethod.INFERRED,
            ConfidenceMethod.AGGREGATED,
        }:
            if not self.evidence:
                raise ValueError("inferred or aggregated memory requires evidence")
            if not any(
                item.kind
                in {
                    EvidenceKind.INFERENCE,
                    EvidenceKind.AGGREGATION,
                    EvidenceKind.SOURCE_EXCERPT,
                }
                for item in self.evidence
            ):
                raise ValueError("inferred or aggregated memory requires matching evidence kind")
        return self


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=4_000)
    namespaces: tuple[str, ...] = ()
    memory_classes: tuple[MemoryClass, ...] = ()
    valid_at: datetime = Field(default_factory=utc_now)
    recorded_before: datetime | None = None
    include_superseded: bool = False
    include_archived: bool = False
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    limit: int = Field(default=20, ge=1, le=200)
    token_budget: int | None = Field(default=None, ge=64, le=64_000)
    # A selector, not a ranking signal: every requested tag must be present on
    # a record for it to be returned. Lets a consumer retrieve typed records
    # (a ``session_continuation`` capsule, ADR-082) without guessing at query
    # text that happens to match their content.
    tags: tuple[str, ...] = ()
    # M-C1 read selectors (MEM-STATE-01). Each one belongs to the store
    # predicate, before the candidate window is cut, exactly as tags do.
    # ``author`` is ``provenance.source_agent_id`` matched exactly: the agent
    # that wrote the record, never ``created_by`` (the door's subject, shared
    # by every agent of one person on the OAuth door).
    author: str | None = Field(default=None, min_length=1, max_length=200)
    # Exclusive lower bound on transaction time: records recorded strictly
    # after this instant.
    recorded_after: datetime | None = None
    # The write's operation identity, matched exactly.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=300)
    # M-E as-of read (MEM-STATE-01, D41, F1): the canonical state at
    # transaction time ``as_of``, independent of the current state. A record is
    # in it when it was recorded by then and its lifecycle state *at* ``as_of``
    # (from its status events) is admitted, so a record superseded, archived
    # or retired since is still returned. A request that sets it is v3.
    as_of: datetime | None = None
    # ADR-111: ``provenance.repository`` (owner/name) matched exactly. A
    # selector: only records about this repository are returned. A request that
    # sets it is v4.
    repository: str | None = Field(default=None, max_length=300)
    # ADR-111: the caller's own repository. Not a selector: a record about it
    # gains the bounded ranking factor ``ScoreFactors.repository``. A request
    # that sets it is v4, because it changes the order (and so, under a limit,
    # which records come back).
    prefer_repository: str | None = Field(default=None, max_length=300)

    @field_validator("valid_at", "recorded_before", "recorded_after", "as_of")
    @classmethod
    def require_utc_coordinates(cls, value: datetime | None) -> datetime | None:
        return require_utc(value)

    @field_validator("repository", "prefer_repository")
    @classmethod
    def owner_name_repository(cls, value: str | None) -> str | None:
        return require_optional_repository(value)

    @property
    def admits_superseded(self) -> bool:
        """True when a record superseded *now* may be returned (explicitly, or as of a time)."""

        return self.include_superseded or self.as_of is not None

    @property
    def admits_archived(self) -> bool:
        """True when a record archived *now* may be returned (explicitly, or as of a time)."""

        return self.include_archived or self.as_of is not None

    @property
    def as_of_states(self) -> tuple[MemoryState, ...]:
        """The states a record may have held *at* ``as_of`` to be returned (M-E, F1).

        ``ACTIVE`` always; ``SUPERSEDED`` and ``ARCHIVED`` only when the caller
        asked for them, exactly as for a current-state read.
        """

        states = [MemoryState.ACTIVE]
        if self.include_superseded:
            states.append(MemoryState.SUPERSEDED)
        if self.include_archived:
            states.append(MemoryState.ARCHIVED)
        return tuple(states)

    @field_validator("namespaces")
    @classmethod
    def literal_namespaces(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return require_namespaces(value)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return normalize_tag_selector(value)

    @property
    def selector_canonicalization(self) -> str:
        """The canonicalization this request's selectors need (D27, F1 option c).

        A request that uses only the selectors 3.1.0 knew is identified, and
        answered, under v1 exactly as before, so a pinned 3.1.0 client keeps
        working unchanged. A request using any M-C1 selector is v2. A request
        using ``as_of`` is v3 (M-E, D41).
        """

        if self.repository is not None or self.prefer_repository is not None:
            return SEARCH_SELECTOR_CANONICALIZATION_V4
        if self.as_of is not None:
            return SEARCH_SELECTOR_CANONICALIZATION_V3
        if (
            self.author is not None
            or self.recorded_after is not None
            or self.idempotency_key is not None
        ):
            return SEARCH_SELECTOR_CANONICALIZATION_V2
        return SEARCH_SELECTOR_CANONICALIZATION_V1

    @property
    def has_identity_selector(self) -> bool:
        """True when the caller named records by an explicit selector.

        Tags, author and idempotency key select records by what they are, so a
        record they match is returned even when the query text shares no token
        with it. ``recorded_after`` is a time window, like ``recorded_before``,
        and does not exempt a record from relevance.
        """

        return (
            bool(self.tags)
            or self.author is not None
            or self.idempotency_key is not None
            or self.repository is not None
        )

    def selector_identity(self) -> dict[str, Any]:
        """Every selector that changes *which records come back* (MEM-P2-01).

        A receipt that echoes only the query cannot prove its hits answer the
        request that was made: two searches differing solely in their tag
        selector, their temporal coordinate, or their limit produce different
        result sets under the same query string. This is the authoritative
        list of what memory filtered on, and the receipt binds all of it.

        ``token_budget`` is deliberately absent: it shapes how a hydration
        allocator spends the hits, never which records the planner selects.
        Anything that does reach the planner's filters belongs here — if a
        filter is added to search, it is added here in the same change and
        ``SEARCH_SELECTOR_CANONICALIZATION`` is bumped.

        Ordering follows meaning, not convenience: tags and memory classes are
        unordered *sets* (asking for ``(a, b)`` and ``(b, a)`` is one search),
        while namespaces keep the caller's fan-in order because that order is
        part of what was asked for.
        """

        identity: dict[str, Any] = {
            "canonicalization": self.selector_canonicalization,
            "query": self.query,
            "namespaces": list(self.namespaces),
            "tags": sorted(set(self.tags)),
            "memory_classes": sorted({item.value for item in self.memory_classes}),
            "limit": self.limit,
            "valid_at": self.valid_at.isoformat(),
            "recorded_before": (
                None if self.recorded_before is None else self.recorded_before.isoformat()
            ),
            "include_superseded": self.include_superseded,
            "include_archived": self.include_archived,
            "min_confidence": round(self.min_confidence, 8),
        }
        if self.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1:
            # Exactly the 3.1.0 identity, so its digest is unchanged (D27).
            return identity
        # v2 (M-C1) carries all three keys, ``None`` when unset, so every v2
        # identity has one shape.
        identity.update(
            {
                "author": self.author,
                "recorded_after": (
                    None if self.recorded_after is None else self.recorded_after.isoformat()
                ),
                "idempotency_key": self.idempotency_key,
            }
        )
        if self.selector_canonicalization in {
            SEARCH_SELECTOR_CANONICALIZATION_V3,
            SEARCH_SELECTOR_CANONICALIZATION_V4,
        }:
            # v3 (M-E as-of) is the v2 shape plus ``as_of``.
            identity["as_of"] = None if self.as_of is None else self.as_of.isoformat()
        if self.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V4:
            # v4 (ADR-111) is the v3 shape plus both repository fields.
            identity["repository"] = self.repository
            identity["prefer_repository"] = self.prefer_repository
        return identity


#: Stamped into every selector identity so a change to *this* normalization can
#: never be read as a change to the request itself. v1 is the 3.1.0 selector
#: set; v2 adds the M-C1 selectors. A request is identified and answered under
#: the lowest canonicalization its selectors need (D27). v3 adds ``as_of`` (M-E, D41).
SEARCH_SELECTOR_CANONICALIZATION_V1 = "memory.search-selectors/v1"
SEARCH_SELECTOR_CANONICALIZATION_V2 = "memory.search-selectors/v2"
SEARCH_SELECTOR_CANONICALIZATION_V3 = "memory.search-selectors/v3"
#: v4 adds ``repository`` and ``prefer_repository`` (ADR-111).
SEARCH_SELECTOR_CANONICALIZATION_V4 = "memory.search-selectors/v4"
#: The highest canonicalization this package serves: v4 since the repository
#: selectors (ADR-111). Advertised as ``search_selector_canonicalization``; each
#: request is still answered under the lowest canonicalization its own
#: selectors need.
SEARCH_SELECTOR_CANONICALIZATION = SEARCH_SELECTOR_CANONICALIZATION_V4


def normalize_tag_selector(value: tuple[str, ...]) -> tuple[str, ...]:
    """Lower-case, strip, and dedupe a tag selector so it matches record tags."""

    cleaned = {item.strip().lower() for item in value if item and item.strip()}
    return tuple(sorted(cleaned))


class HydrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str = Field(min_length=1, max_length=8_000)
    namespaces: tuple[str, ...] = ()
    entities: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    memory_classes: tuple[MemoryClass, ...] = ()
    valid_at: datetime = Field(default_factory=utc_now)
    token_budget: int = Field(default=1_200, ge=128, le=64_000)
    max_records: int = Field(default=40, ge=1, le=200)
    tags: tuple[str, ...] = ()
    # M-C1 selectors, passed unchanged to the search hydrate runs.
    author: str | None = Field(default=None, min_length=1, max_length=200)
    recorded_after: datetime | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=300)
    # M-G: the memory classes to return as sections. Only these classes are
    # searched, and each one is returned as a section even when nothing in it
    # was served, so "not served" is explicit. Empty means every class.
    sections: tuple[MemoryClass, ...] = ()
    # M-G: cooperative deadline for the whole hydrate. On expiry the result is
    # DEFERRED with what was served; ``None`` means no deadline.
    deadline_ms: int | None = Field(default=None, ge=1, le=120_000)
    # ADR-111, passed unchanged to the search hydrate runs: a repository
    # selector and the caller's own repository for the ranking factor.
    repository: str | None = Field(default=None, max_length=300)
    prefer_repository: str | None = Field(default=None, max_length=300)

    @field_validator("recorded_after")
    @classmethod
    def require_utc_recorded_after(cls, value: datetime | None) -> datetime | None:
        return require_utc(value)

    @field_validator("repository", "prefer_repository")
    @classmethod
    def owner_name_repository(cls, value: str | None) -> str | None:
        return require_optional_repository(value)

    @field_validator("sections")
    @classmethod
    def dedupe_sections(cls, value: tuple[MemoryClass, ...]) -> tuple[MemoryClass, ...]:
        return tuple(dict.fromkeys(value))

    @model_validator(mode="after")
    def sections_within_memory_classes(self) -> HydrationRequest:
        if self.sections and self.memory_classes:
            outside = [item.value for item in self.sections if item not in self.memory_classes]
            if outside:
                raise ValueError(
                    f"sections must be a subset of memory_classes; not selected: {outside}"
                )
        return self

    def search_memory_classes(self) -> tuple[MemoryClass, ...]:
        """The classes the inner search filters on: the sections when given."""
        return self.sections or self.memory_classes

    @field_validator("namespaces")
    @classmethod
    def literal_namespaces(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return require_namespaces(value)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return normalize_tag_selector(value)

    @field_validator("valid_at")
    @classmethod
    def require_utc_coordinates(cls, value: datetime) -> datetime:
        normalized = require_utc(value)
        assert normalized is not None
        return normalized


class PromotionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: UUID
    target_class: MemoryClass
    explicit_confirmation: bool = False
    governance_approval: bool = False
    test_success_count: int = Field(default=0, ge=0)
    supporting_record_ids: tuple[UUID, ...] = ()
    consent: ConsentGrant | None = None
    reason: str = Field(min_length=1, max_length=2_000)


class PhaseLockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(min_length=1, max_length=NAMESPACE_MAX_LENGTH)
    task_signature: str = Field(min_length=8, max_length=128)
    ttl_seconds: int = Field(default=1_800, ge=60, le=86_400)

    @field_validator("namespace")
    @classmethod
    def literal_namespace(cls, value: str) -> str:
        return require_namespace(value)


class DeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: UUID
    reason: str = Field(min_length=1, max_length=2_000)
    verification_reference: str = Field(min_length=1, max_length=500)
    dry_run: bool = False


class CloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(min_length=1, max_length=NAMESPACE_MAX_LENGTH)
    summary: str = Field(min_length=1, max_length=8_000)
    session_id: str | None = Field(default=None, max_length=200)
    capsule_digest: str | None = Field(default=None, max_length=128)
    # Retry identity of this close, supplied by the caller. A replay under the
    # same key collapses onto the first close record instead of minting a
    # second logical close (ADR-082). Absent, every call is a distinct close.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=300)
    # ADR-111: the repository (``owner/name``) the closed session worked in,
    # stamped as the close record's ``provenance.repository``. The MCP door
    # requires it; the operator CLI may omit it.
    repository: str | None = Field(default=None, max_length=300)
    dry_run: bool = False

    @field_validator("namespace")
    @classmethod
    def literal_namespace(cls, value: str) -> str:
        return require_namespace(value)

    @field_validator("repository")
    @classmethod
    def owner_name_repository(cls, value: str | None) -> str | None:
        return require_optional_repository(value)
