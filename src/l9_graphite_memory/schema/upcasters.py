# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/schema/upcasters.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Built-in migrations from legacy episode and v1 memory records.

Upcasters are pure (ADR-035) and deterministic (ADR-029 amendment
2026-12-08, "Read-time fallback for legacy rows"): they run on every store
read of a legacy row, so they read neither the clock nor a random source. The
same raw row always upcasts to the same record.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid5

from l9_graphite_memory.admission.normalization import normalize_candidate
from l9_graphite_memory.errors import UnsupportedSchemaVersion
from l9_graphite_memory.schema.registry import schema_registry
from l9_graphite_memory.version import MEMORY_SCHEMA_VERSION

#: Fixed namespace for deriving the identity of a legacy row that carries no
#: ``record_id``: ``uuid5(NAMESPACE_URL,
#: "https://github.com/Quantum-L9/l9-graphiti-memory/schema/legacy-record-id")``.
#: Never change it: every derived legacy id depends on it.
LEGACY_RECORD_ID_NAMESPACE = UUID("1c2e358b-8a4e-5959-ae68-38478964c9be")


def legacy_record_id(group_id: str, original_digest: str) -> str:
    """The stable identity of an id-less legacy row: its namespace and content."""

    return str(uuid5(LEGACY_RECORD_ID_NAMESPACE, f"{group_id}\n{original_digest}"))


def _persisted_timestamp(raw: dict[str, Any]) -> Any:
    """The row's own persisted creation time, if it carries one."""

    return raw.get("created_at") or raw.get("recorded_at")


def _refuse_untimed(kind: str) -> UnsupportedSchemaVersion:
    return UnsupportedSchemaVersion(
        f"legacy {kind} row carries no event time and no persisted timestamp; "
        "it cannot be upcast without fabricating one (ADR-029 amendment 2026-12-08)"
    )


@schema_registry.register("0.2.0-episode", MEMORY_SCHEMA_VERSION)
def episode_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    content = str(raw.get("episode_body") or raw.get("body") or raw.get("content") or "")
    normalization = normalize_candidate(content)
    event_time = raw.get("reference_time") or raw.get("timestamp")
    persisted = _persisted_timestamp(raw)
    if not event_time and not persisted:
        raise _refuse_untimed("episode")
    # Valid time is the event time; without one, the row's own creation time.
    # Transaction time is the persisted creation time; without one, the event
    # time. Nothing is observed at read, so source_observed_at is the event
    # time or null (never the fallback).
    valid_from = event_time or persisted
    anchor = persisted or event_time
    source = str(raw.get("source") or "legacy-episode")
    source_description = str(raw.get("source_description") or "legacy episode migration")
    group_id = str(raw.get("group_id") or "legacy")
    record_id = str(
        raw.get("record_id") or legacy_record_id(group_id, normalization.original_digest)
    )
    name = str(raw.get("name") or f"legacy-{record_id}")
    return {
        "record_id": record_id,
        "schema_version": MEMORY_SCHEMA_VERSION,
        "tenant_id": str(raw.get("tenant_id") or "legacy"),
        "namespace": group_id,
        "memory_class": str(raw.get("kind") or "observation"),
        "content": normalization.redacted_content,
        "assertion": None,
        "temporal": {
            "valid_from": valid_from,
            "valid_to": None,
            "recorded_at": anchor,
            "source_observed_at": event_time or None,
            "superseded_at": None,
        },
        "provenance": {
            "source": source,
            "source_id": name,
            "source_digest": normalization.original_digest,
            "source_range": None,
            "source_agent_id": None,
            "session_id": None,
            "repository": None,
            "tool": "legacy-migration",
            "model": None,
            "extraction_method": source_description,
            "source_trust": 1.0,
            "transformed_at": anchor,
        },
        "evidence": [],
        "confidence": {
            "score": 1.0,
            "method": "explicit",
            "evidence_count": 0,
            "policy_version": "legacy-migration/v1",
            "calibrated_at": anchor,
        },
        "state": "active",
        "tags": ["legacy"],
        "metadata": {"legacy_payload": {k: v for k, v in raw.items() if k not in {"episode_body"}}},
        "normalized_digest": normalization.normalized_digest,
        "original_digest": normalization.original_digest,
        "idempotency_key": f"legacy:{group_id}:{normalization.normalized_digest}",
        "supersedes": [],
        "references": [],
        "consent": None,
        "conflicts_with": [],
        "created_by": "legacy-migration",
        "created_at": anchor,
    }


#: The flat v1 keys ``v1_to_v2`` reads and maps into the current record. None
#: is a ``MemoryRecord`` field, so each is consumed once read (MEM-I8).
V1_FLAT_KEYS: tuple[str, ...] = (
    "body",
    "group_id",
    "kind",
    "valid_from",
    "valid_to",
    "recorded_at",
    "source_observed_at",
    "superseded_at",
    "source",
    "source_id",
    "agent_id",
    "session_id",
    "repository",
    "confidence_score",
)


@schema_registry.register("1.0.0", MEMORY_SCHEMA_VERSION)
def v1_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    content = str(raw.get("content") or raw.get("body") or "")
    normalization = normalize_candidate(content)
    nested = raw.get("temporal") if isinstance(raw.get("temporal"), dict) else None
    event_time = (nested or {}).get("valid_from") or raw.get("valid_from")
    persisted = raw.get("created_at") or (nested or {}).get("recorded_at") or raw.get("recorded_at")
    if not event_time and not persisted:
        raise _refuse_untimed("v1")
    valid_from = event_time or persisted
    anchor = persisted or event_time
    raw["schema_version"] = MEMORY_SCHEMA_VERSION
    raw.setdefault("tenant_id", "legacy")
    raw.setdefault("namespace", str(raw.get("group_id") or "legacy"))
    raw.setdefault(
        "record_id", legacy_record_id(str(raw["namespace"]), normalization.original_digest)
    )
    raw.setdefault("memory_class", str(raw.get("kind") or "observation"))
    raw["content"] = normalization.redacted_content
    raw.setdefault("assertion", None)
    if nested is not None:
        # A nested record keeps every coordinate it carries; a missing one is
        # filled from the row, never left to a read-time model default.
        temporal = dict(nested)
        temporal.setdefault("valid_from", valid_from)
        temporal.setdefault("recorded_at", anchor)
        if not temporal.get("valid_from"):
            temporal["valid_from"] = valid_from
        if not temporal.get("recorded_at"):
            temporal["recorded_at"] = anchor
        raw["temporal"] = temporal
    else:
        raw["temporal"] = {
            "valid_from": valid_from,
            "valid_to": raw.get("valid_to"),
            "recorded_at": anchor,
            "source_observed_at": raw.get("source_observed_at"),
            "superseded_at": raw.get("superseded_at"),
        }
    raw.setdefault(
        "provenance",
        {
            "source": str(raw.get("source") or "legacy-v1"),
            "source_id": raw.get("source_id"),
            "source_digest": normalization.original_digest,
            "source_range": None,
            "source_agent_id": raw.get("agent_id"),
            "session_id": raw.get("session_id"),
            "repository": raw.get("repository"),
            "tool": "legacy-migration",
            "model": None,
            "extraction_method": "legacy-v1-upcast",
            "source_trust": 1.0,
            "transformed_at": anchor,
        },
    )
    raw.setdefault("evidence", [])
    raw.setdefault(
        "confidence",
        {
            "score": float(raw.get("confidence_score", 1.0)),
            "method": "explicit",
            "evidence_count": len(raw.get("evidence") or []),
            "policy_version": "legacy-migration/v1",
            "calibrated_at": anchor,
        },
    )
    raw.setdefault("state", "active")
    raw.setdefault("tags", [])
    raw.setdefault("metadata", {})
    raw["normalized_digest"] = normalization.normalized_digest
    raw["original_digest"] = normalization.original_digest
    raw.setdefault(
        "idempotency_key",
        f"legacy:{raw['namespace']}:{normalization.normalized_digest}",
    )
    raw.setdefault("supersedes", [])
    raw.setdefault("references", [])
    raw.setdefault("consent", None)
    raw.setdefault("conflicts_with", [])
    raw.setdefault("created_by", "legacy-migration")
    raw.setdefault("created_at", anchor)
    # Consume the flat v1 keys read above (MEM-I8). They are not MemoryRecord
    # fields, so leaving them made every flat v1 row unreadable. Their raw
    # values are retained in migration metadata (ADR-029). A key not listed
    # here, ``reference_time`` and ``timestamp`` included, is not a v1 field:
    # it stays in place and the row is refused, never silently reinterpreted.
    consumed = {key: raw.pop(key) for key in V1_FLAT_KEYS if key in raw}
    if consumed:
        metadata = dict(raw["metadata"]) if isinstance(raw.get("metadata"), dict) else {}
        metadata.setdefault("legacy_payload", consumed)
        raw["metadata"] = metadata
    return raw


@schema_registry.register("2.0.0", "2.1.0")
def v2_0_to_v2_1(raw: dict[str, Any]) -> dict[str, Any]:
    """Add source trust and explicit record references without mutating history."""

    raw = dict(raw)
    raw["schema_version"] = "2.1.0"
    provenance = dict(raw.get("provenance") or {})
    provenance.setdefault("source_trust", 1.0)
    raw["provenance"] = provenance
    raw.setdefault("references", [])
    raw.setdefault("consent", None)
    metadata = dict(raw.get("metadata") or {})
    metadata.setdefault("upcasted_from", "2.0.0")
    raw["metadata"] = metadata
    return raw


@schema_registry.register("2.1.0", MEMORY_SCHEMA_VERSION)
def v2_1_to_v2_2(raw: dict[str, Any]) -> dict[str, Any]:
    """Adopt the structured source_locator contract (ADR-078).

    2.2.0 only adds the optional ``source_locator`` field to provenance and
    evidence entries. A 2.1.0 record never carried one, so the upcast is a pure
    version restamp: absent stays absent and reads back as ``None``.
    """

    raw = dict(raw)
    raw["schema_version"] = MEMORY_SCHEMA_VERSION
    return raw
