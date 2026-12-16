# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/mcp_tools.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""One machine-readable MCP tool inventory and its canonical handlers."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from l9_graphite_memory.admission.normalization import NUMERIC_DECLARATIONS_KEY
from l9_graphite_memory.admission.policy import caller_asserted_explicit
from l9_graphite_memory.authz.hook_principal import enforce_hook_envelope, hook_tool_names
from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE
from l9_graphite_memory.contracts import (
    AuthorizationAction,
    CloseRequest,
    Confidence,
    ConsentGrant,
    ControlPlaneCapabilities,
    DeletionRequest,
    EvidenceKind,
    EvidenceRef,
    HydrationRequest,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    PhaseLockRequest,
    PromotionRequest,
    Provenance,
    build_capabilities,
)
from l9_graphite_memory.contracts.class_vocabulary import (
    agent_writable_class,
    agent_writable_summary,
    alias_summary,
    resolve_memory_class,
)
from l9_graphite_memory.contracts.generated_data import MemoryReuseEvent
from l9_graphite_memory.contracts.identity import (
    ACTOR_REGISTRY_PREFIX,
    HOOK_PRINCIPAL_TYPE,
    HOOK_SURFACE_PROVENANCE_PREFIX,
    MEMORY_PRODUCT_REF,
    OAUTH_AUTH_METHOD,
    HostedIdentityCoordinates,
    caller_identity_argument,
    hosted_coordinates_from_oauth,
    oauth_grant_claims_operator,
)
from l9_graphite_memory.contracts.listing import (
    LIST_DEFAULT_LIMIT,
    LIST_MAX_LIMIT,
    MemoryListRequest,
)
from l9_graphite_memory.contracts.requests import require_repository
from l9_graphite_memory.curation.procedural import (
    PatternProceduralSynthesizer,
    ProceduralSynthesisWorker,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.export_bundle import (
    DEFAULT_MAX_RECORDS,
    MAX_RECORDS_CEILING,
    ExportRequest,
    export_signing_key_from_env,
)
from l9_graphite_memory.extraction import SourceDistiller
from l9_graphite_memory.graph.contracts import GraphIntelligenceRequest, GraphOperation
from l9_graphite_memory.graph.service import GraphIntelligenceService, graph_service_for
from l9_graphite_memory.ingestion import RepositoryBootstrapper
from l9_graphite_memory.services import GeneratedDataService, MemoryService
from l9_graphite_memory.services.memory_service import door_trust_cap


def _object_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _memory_reuse_event_schema() -> dict[str, Any]:
    """Publish MemoryReuseEvent's JSON schema as the record_reuse event contract."""
    return MemoryReuseEvent.model_json_schema()


def _consent_schema() -> dict[str, Any]:
    return _object_schema(
        {
            "subject_id": {"type": "string"},
            "purpose": {"type": "string"},
            "evidence_description": {"type": "string"},
            "source_id": {"type": "string"},
            "allowed_classes": {"type": "array", "items": {"type": "string"}},
            "granted_at": {"type": "string", "format": "date-time"},
            "expires_at": {"type": "string", "format": "date-time"},
        },
        ["subject_id", "purpose", "evidence_description", "granted_at"],
    )


def _evidence_schema() -> dict[str, Any]:
    """Caller-supplied evidence. The server decides what counts as explicit.

    An item sent with ``kind: explicit`` is recorded as a caller-asserted,
    OBSERVATION-grade reference; it never satisfies a class that requires
    explicit evidence (operator decision 2026-11-02).
    """

    return {
        "type": "array",
        "items": _object_schema(
            {
                "kind": {"enum": [kind.value for kind in EvidenceKind]},
                "description": {"type": "string", "minLength": 1, "maxLength": 2_000},
                "source_id": {"type": "string", "maxLength": 500},
            },
            ["kind", "description"],
        ),
    }


#: What a caller may declare a bare 9- or 10-digit token to be. A declared
#: epoch or identifier is kept verbatim; a declared phone or SSN is redacted;
#: an undeclared token is stored redacted and held in quarantine.
NUMERIC_DECLARATION_KINDS = ("epoch", "identifier", "phone", "ssn")


def _numeric_declarations_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "propertyNames": {"pattern": "^[0-9]{9,10}$"},
        "additionalProperties": {"enum": list(NUMERIC_DECLARATION_KINDS)},
    }


def _repository_schema() -> dict[str, Any]:
    return {
        "type": "string",
        "maxLength": 300,
        "description": (
            "The repository this record is about, as owner/name (ADR-111). Required: "
            f"memory is one organization namespace ({ORG_NAMESPACE}) and repository "
            "identity is the record's provenance.repository."
        ),
    }


def _repository_read_properties() -> dict[str, Any]:
    """ADR-111 read inputs of memory.search and memory.hydrate (selectors v4)."""

    return {
        "repository": {
            "type": "string",
            "maxLength": 300,
            "description": (
                "Selector: only records whose provenance.repository is this owner/name."
            ),
        },
        "prefer_repository": {
            "type": "string",
            "maxLength": 300,
            "description": (
                "Your own repository (owner/name): records about it rank slightly higher; "
                "nothing is filtered."
            ),
        },
    }


def _repository_selectors(args: dict[str, Any]) -> dict[str, Any]:
    """The ADR-111 read inputs in ``args``; absent ones stay unset."""

    return {
        key: str(args[key])
        for key in ("repository", "prefer_repository")
        if args.get(key) is not None
    }


#: Write tools whose records must carry ``provenance.repository`` (ADR-111):
#: the agent lane and the hook ``write``. The operator CLI is not an MCP tool.
REPOSITORY_REQUIRED_WRITE_TOOLS: frozenset[str] = frozenset(
    {"memory.write_agent", "memory.write_governed", "memory.ingest"}
)


def _required_repository(args: dict[str, Any], *, tool: str) -> str:
    """The caller's ``repository`` as owner/name, or a clear refusal (ADR-111)."""

    raw = args.get("repository")
    if raw is None or not str(raw).strip():
        raise ValueError(
            f"{tool} requires repository (owner/name, for example "
            f"Quantum-L9/l9-graphiti-memory): records in the {ORG_NAMESPACE} "
            "organization namespace are told apart by provenance.repository (ADR-111)"
        )
    return require_repository(str(raw))


def _write_properties(**extra: dict[str, Any]) -> dict[str, Any]:
    """Return the shared MemoryWriteRequest input properties.

    memory.ingest and memory.write_governed admit the same record shape through
    MemoryService.write; only the phase-lock requirement differs. Both derive
    their schema from here so the two tools cannot drift apart.
    """
    return {
        "namespace": {"type": "string"},
        "content": {"type": "string"},
        "repository": _repository_schema(),
        **extra,
        "memory_class": {"type": "string", "default": "observation"},
        "subject": {"type": "string"},
        "predicate": {"type": "string"},
        "object": {"type": "string"},
        "source_id": {"type": "string"},
        "idempotency_key": {"type": "string"},
        "valid_from": {"type": "string", "format": "date-time"},
        "valid_to": {"type": "string", "format": "date-time"},
        "confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 1,
        },
        "source_trust": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "description": (
                "Lower this record's trust. Omitted, it is the caller's door cap; a value "
                "above the cap is stored at the cap with a receipt warning (ADR-044)."
            ),
        },
        "consent": _consent_schema(),
        "evidence": _evidence_schema(),
        "numeric_declarations": _numeric_declarations_schema(),
        "tags": {"type": "array", "items": {"type": "string"}},
        "supersedes": {
            "type": "array",
            "items": {"type": "string", "format": "uuid"},
        },
        "references": {
            "type": "array",
            "items": {"type": "string", "format": "uuid"},
        },
        "dry_run": {"type": "boolean", "default": False},
    }


#: The agent lane's canonical tool name, referenced by the inventory, the
#: handler map, the alias table and the write-request provenance.
WRITE_AGENT_TOOL = "memory.write_agent"


def _graph_anchor_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "maxProperties": 1,
        "properties": {
            "record_id": {"type": "string", "format": "uuid"},
            "entity_uuid": {"type": "string", "format": "uuid"},
            "query": {"type": "string", "minLength": 1, "maxLength": 1000},
        },
    }


def _graph_request_schema() -> dict[str, Any]:
    """Tool input mirroring ``graph-intelligence-request.schema.json`` (ADR-087).

    There is no tenant, group id, or query-text field: scope is derived from
    the authenticated principal and statements are fixed server-side.
    """

    return _object_schema(
        {
            "namespaces": {
                "type": "array",
                "minItems": 1,
                "uniqueItems": True,
                "items": {"type": "string", "minLength": 1},
            },
            "anchor": _graph_anchor_schema(),
            "target": _graph_anchor_schema(),
            "relationship_types": {
                "type": "array",
                "uniqueItems": True,
                "items": {"type": "string", "pattern": "^[A-Z][A-Z0-9_]{0,63}$"},
            },
            "direction": {"enum": ["out", "in", "both"], "default": "both"},
            "as_of": {"type": "string", "format": "date-time"},
            "recorded_before": {"type": "string", "format": "date-time"},
            "algorithm": {"type": "string", "maxLength": 100},
            "required": {"type": "boolean", "default": False},
            "profile_ref": {"type": "string", "maxLength": 300},
            "limits": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "max_depth": {"type": "integer", "minimum": 0, "maximum": 6},
                    "max_nodes": {"type": "integer", "minimum": 1, "maximum": 1000},
                    "max_edges": {"type": "integer", "minimum": 1, "maximum": 5000},
                    "max_paths": {"type": "integer", "minimum": 1, "maximum": 100},
                    "max_runtime_ms": {"type": "integer", "minimum": 10, "maximum": 30000},
                },
            },
        },
        ["namespaces"],
    )


#: MCP tool -> graph-intelligence operation (ADR-090). Memory-owned names; a
#: future Gate action registry maps to these, never to a provider.
GRAPH_OPERATION_TOOLS: dict[str, GraphOperation] = {
    f"memory.{operation.value}": operation for operation in GraphOperation
}
_GRAPH_TOOL_DESCRIPTIONS: dict[GraphOperation, str] = {
    GraphOperation.SEARCH: "Graph candidate search through the Graphiti projection, rehydrated.",
    GraphOperation.SEMANTIC_SEARCH: "Semantic fact search through the Graphiti projection, rehydrated.",
    GraphOperation.TRAVERSE: "Bounded directed traversal from an anchor.",
    GraphOperation.PATH: "Bounded shortest paths between two anchors.",
    GraphOperation.NEIGHBORHOOD: "Bounded 0..N-hop neighborhood around an anchor.",
    GraphOperation.STRUCTURAL_SIMILARITY: "Nodes in similar structural positions (FastRP cosine).",
    GraphOperation.COMMUNITY: "Community assignment (Louvain or Leiden).",
    GraphOperation.CENTRALITY: "Importance scores (PageRank, Degree, or Betweenness).",
    GraphOperation.LINK_PREDICTION: "Advisory candidate links; alpha, feature-gated, never written.",
    GraphOperation.STRUCTURAL_EMBEDDING: "Structural embedding digests (FastRP).",
}
GRAPH_TOOLS: tuple[dict[str, Any], ...] = (
    *(
        {
            "name": name,
            "description": (
                f"{_GRAPH_TOOL_DESCRIPTIONS[operation]} Advisory projection intelligence "
                "bound to canonical records; returns a typed receipt."
            ),
            "inputSchema": _graph_request_schema(),
        }
        for name, operation in GRAPH_OPERATION_TOOLS.items()
    ),
    {
        "name": "memory.graph.capabilities",
        "description": "Graph-intelligence capabilities, backend health, and algorithm gates.",
        "inputSchema": _object_schema({}),
    },
)

CANONICAL_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": WRITE_AGENT_TOOL,
        # Both lists are generated from contracts.class_vocabulary. Hand-keeping
        # a third copy of the vocabulary here is how the agent reading this
        # description came to be told a mapping the resolver did not perform.
        "description": (
            "Admit one memory record from a verified agent. "
            "No phase-lock required. "
            f"Allowed memory_class values: {agent_writable_summary()} "
            f"(aliases: {alias_summary()})."
        ),
        "inputSchema": _object_schema(
            _write_properties(),
            ["namespace", "content", "repository"],
        ),
    },
    {
        "name": "memory.ingest",
        "description": "Admit one governed, evidence-bearing memory record.",
        "inputSchema": _object_schema(
            _write_properties(),
            ["namespace", "content", "repository"],
        ),
    },
    {
        "name": "memory.write_governed",
        "description": "Admit one governed memory record only while a phase-lock is held.",
        "inputSchema": _object_schema(
            _write_properties(task_signature={"type": "string"}),
            ["namespace", "content", "task_signature", "repository"],
        ),
    },
    {
        "name": "memory.search",
        "description": "Search authorized namespaces with temporal and class filters.",
        "inputSchema": _object_schema(
            {
                "query": {"type": "string"},
                "namespaces": {"type": "array", "items": {"type": "string"}},
                "memory_classes": {"type": "array", "items": {"type": "string"}},
                "valid_at": {"type": "string", "format": "date-time"},
                "recorded_before": {"type": "string", "format": "date-time"},
                "include_superseded": {"type": "boolean", "default": False},
                "include_archived": {"type": "boolean", "default": False},
                "min_confidence": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "default": 0,
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": 20,
                },
                "tags": {"type": "array", "items": {"type": "string"}},
                # M-C1 read selectors (canonicalization v2).
                "author": {"type": "string", "minLength": 1, "maxLength": 200},
                "recorded_after": {"type": "string", "format": "date-time"},
                "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 300},
                # M-E as-of read (canonicalization v3 when given).
                "as_of": {"type": "string", "format": "date-time"},
                **_repository_read_properties(),
            },
            ["query"],
        ),
    },
    {
        "name": "memory.list",
        "description": (
            "Enumerate records of authorized namespaces in ascending (recorded_at, record_id) "
            "order, a page at a time: no query and no ranking. Pass next_cursor back unchanged "
            "for the next page."
        ),
        "inputSchema": _object_schema(
            {
                "namespaces": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "memory_classes": {"type": "array", "items": {"type": "string"}},
                "tags": {"type": "array", "items": {"type": "string"}},
                "author": {"type": "string", "minLength": 1, "maxLength": 200},
                "recorded_after": {"type": "string", "format": "date-time"},
                "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 300},
                "include_superseded": {"type": "boolean", "default": False},
                "include_archived": {"type": "boolean", "default": False},
                "include_quarantined": {"type": "boolean", "default": False},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": LIST_MAX_LIMIT,
                    "default": LIST_DEFAULT_LIMIT,
                },
                "cursor": {"type": "string"},
            },
            ["namespaces"],
        ),
    },
    {
        "name": "memory.export",
        "description": (
            "Export a sealed, as-of selection of authorized records as a digest-bound "
            "bundle (ADR-053). Quarantined, rejected, deletion-pending, deleted and "
            "consent-bound records are excluded and counted; verify the bundle with "
            "its checkpoint digest before relying on it."
        ),
        "inputSchema": _object_schema(
            {
                "namespaces": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "as_of": {"type": "string", "format": "date-time"},
                "memory_classes": {"type": "array", "items": {"type": "string"}},
                "tags": {"type": "array", "items": {"type": "string"}},
                "max_records": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_RECORDS_CEILING,
                    "default": DEFAULT_MAX_RECORDS,
                },
            },
            ["namespaces"],
        ),
    },
    {
        "name": "memory.hydrate",
        "description": "Build a bounded, class-aware context bundle for a task.",
        "inputSchema": _object_schema(
            {
                "task": {"type": "string"},
                "namespaces": {"type": "array", "items": {"type": "string"}},
                "entities": {"type": "array", "items": {"type": "string"}},
                "topics": {"type": "array", "items": {"type": "string"}},
                "memory_classes": {"type": "array", "items": {"type": "string"}},
                "token_budget": {
                    "type": "integer",
                    "minimum": 128,
                    "maximum": 64000,
                    "default": 1200,
                },
                "max_records": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": 40,
                },
                "tags": {"type": "array", "items": {"type": "string"}},
                # M-C1 read selectors (canonicalization v2).
                "author": {"type": "string", "minLength": 1, "maxLength": 200},
                "recorded_after": {"type": "string", "format": "date-time"},
                "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 300},
                # M-G: the classes to return as sections, and a cooperative
                # deadline; on expiry the result is "deferred" with what was
                # served.
                "sections": {"type": "array", "items": {"type": "string"}},
                "deadline_ms": {"type": "integer", "minimum": 1, "maximum": 120000},
                **_repository_read_properties(),
            },
            ["task"],
        ),
    },
    {
        "name": "memory.get",
        "description": "Retrieve one authorized canonical memory record by UUID.",
        "inputSchema": _object_schema(
            {"record_id": {"type": "string", "format": "uuid"}}, ["record_id"]
        ),
    },
    {
        "name": "memory.conflicts",
        "description": "Find overlapping structured assertions with different values.",
        "inputSchema": _object_schema({"namespace": {"type": "string"}}, ["namespace"]),
    },
    {
        "name": "memory.phase_lock",
        "description": "Grant a task lock only after a successful conflict check.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "task_signature": {"type": "string"},
                "ttl_seconds": {
                    "type": "integer",
                    "minimum": 60,
                    "maximum": 86400,
                    "default": 1800,
                },
            },
            ["namespace", "task_signature"],
        ),
    },
    {
        "name": "memory.verify_phase_lock",
        "description": "Verify that a phase lock is current, conflict-free, and bound to the current namespace snapshot.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "task_signature": {"type": "string"},
            },
            ["namespace", "task_signature"],
        ),
    },
    {
        "name": "memory.lineage",
        "description": "Replay a record's supersession, reference, conflict, and provenance lineage.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "record_id": {"type": "string", "format": "uuid"},
            },
            ["namespace", "record_id"],
        ),
    },
    {
        "name": "memory.retention",
        "description": "Evaluate or apply reference-aware retention without destructive deletion.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "apply": {"type": "boolean", "default": False},
            },
            ["namespace"],
        ),
    },
    {
        "name": "memory.delete",
        "description": "Request verified administrative deletion with a durable tombstone receipt.",
        "inputSchema": _object_schema(
            {
                "record_id": {"type": "string", "format": "uuid"},
                "reason": {"type": "string"},
                "verification_reference": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
            ["record_id", "reason", "verification_reference"],
        ),
    },
    {
        "name": "memory.promote",
        "description": "Promote a record through deterministic, default-deny curation rules.",
        "inputSchema": _object_schema(
            {
                "record_id": {"type": "string", "format": "uuid"},
                "target_class": {"type": "string"},
                "reason": {"type": "string"},
                "explicit_confirmation": {"type": "boolean", "default": False},
                "governance_approval": {"type": "boolean", "default": False},
                "test_success_count": {"type": "integer", "minimum": 0, "default": 0},
                "supporting_record_ids": {
                    "type": "array",
                    "items": {"type": "string", "format": "uuid"},
                },
                "consent": _consent_schema(),
            },
            ["record_id", "target_class", "reason"],
        ),
    },
    {
        "name": "memory.bootstrap",
        "description": "Import repository docs and ADRs through canonical ingestion. Admin only.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "repo_path": {"type": "string", "default": "."},
                "dry_run": {"type": "boolean", "default": False},
            },
            ["namespace"],
        ),
    },
    {
        "name": "memory.distill",
        "description": "Distill a local text file into evidence-bound atomic memory candidates. Admin only.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "path": {"type": "string"},
                "repository": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
            ["namespace", "path"],
        ),
    },
    {
        "name": "memory.synthesize_procedures",
        "description": "Create review-required procedural candidates from corroborated successful records.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "source_record_ids": {
                    "type": "array",
                    "items": {"type": "string", "format": "uuid"},
                    "minItems": 1,
                },
                "minimum_support": {"type": "integer", "minimum": 2, "default": 3},
                "dry_run": {"type": "boolean", "default": False},
            },
            ["namespace", "source_record_ids"],
        ),
    },
    {
        "name": "memory.health",
        "description": "Check canonical store, projection, schema, and outbox health.",
        "inputSchema": _object_schema({}),
    },
    {
        "name": "memory.close",
        "description": "Commit session-close state through MemoryService before returning success.",
        "inputSchema": _object_schema(
            {
                "namespace": {"type": "string"},
                "summary": {"type": "string"},
                "session_id": {"type": "string"},
                "capsule_digest": {"type": "string"},
                "idempotency_key": {"type": "string"},
                "repository": _repository_schema(),
                "dry_run": {"type": "boolean", "default": False},
            },
            ["namespace", "summary", "repository"],
        ),
    },
    {
        "name": "memory.capabilities",
        "description": "Report the control-plane contract, package, and lifecycle operations each transport exposes.",
        "inputSchema": _object_schema({}),
    },
    {
        "name": "memory.ingest_governed_candidate",
        "description": "Admit one Cursor-Governance governed memory candidate through MemoryService.write.",
        "inputSchema": _object_schema({"candidate": {"type": "object"}}, []),
    },
    {
        "name": "memory.record_reuse",
        "description": "Persist one generated-data reuse event through MemoryService.write.",
        "inputSchema": _object_schema({"event": _memory_reuse_event_schema()}, []),
    },
    {
        "name": "memory.invalidate_source",
        "description": "Archive the current records matching structured source selectors, without deleting memory.",
        "inputSchema": _object_schema({"request": {"type": "object"}}, []),
    },
    {
        "name": "memory.generated_data_capabilities",
        "description": "Report generated-data ingress capability and write-path binding.",
        "inputSchema": _object_schema({}),
    },
)

# Handlers that never persist canonical or lock state. Every other handler is
# consequential and requires server-verified actor evidence from an OAuth
# principal (ADR-100: an OAuth client is not an actor). The gate is an
# allowlist of read-only handlers, so a handler added later is gated until it
# is deliberately listed here. Graph operations are read-only (ADR-086).
_READ_ONLY_HANDLERS = frozenset(
    {
        "_search",
        "_list",
        "_hydrate",
        "_get",
        "_conflicts",
        "_verify_phase_lock",
        "_lineage",
        "_health",
        "_capabilities",
        "_generated_data_capabilities",
        "_graph_capabilities",
        "_graph_operation",
    }
)


_CANONICAL_HANDLER_METHODS: dict[str, str] = {
    "memory.ingest": "_ingest",
    WRITE_AGENT_TOOL: "_write_agent",
    "memory.write_governed": "_write_governed",
    "memory.search": "_search",
    "memory.list": "_list",
    "memory.export": "_export",
    "memory.hydrate": "_hydrate",
    "memory.get": "_get",
    "memory.conflicts": "_conflicts",
    "memory.phase_lock": "_phase_lock",
    "memory.verify_phase_lock": "_verify_phase_lock",
    "memory.lineage": "_lineage",
    "memory.retention": "_retention",
    "memory.delete": "_delete",
    "memory.promote": "_promote",
    "memory.bootstrap": "_bootstrap",
    "memory.distill": "_distill",
    "memory.synthesize_procedures": "_synthesize_procedures",
    "memory.health": "_health",
    "memory.capabilities": "_capabilities",
    "memory.close": "_close",
    "memory.ingest_governed_candidate": "_ingest_governed_candidate",
    "memory.record_reuse": "_record_reuse",
    "memory.invalidate_source": "_invalidate_source",
    "memory.generated_data_capabilities": "_generated_data_capabilities",
    **{name: "_graph_operation" for name in GRAPH_OPERATION_TOOLS},
    "memory.graph.capabilities": "_graph_capabilities",
}


ALIASES: dict[str, str] = {
    "write": "memory.ingest",
    "write_agent": WRITE_AGENT_TOOL,
    "search": "memory.search",
    "health": "memory.health",
    "bootstrap": "memory.bootstrap",
    "phase_lock": "memory.phase_lock",
    "verify_phase_lock": "memory.verify_phase_lock",
    "conflicts": "memory.conflicts",
    "graphiti.query": "memory.search",
    "graphiti.write_governed": "memory.write_governed",
}


def canonical_tool_names() -> tuple[str, ...]:
    return tuple(item["name"] for item in (*CANONICAL_TOOLS, *GRAPH_TOOLS))


def canonical_handler_names() -> tuple[str, ...]:
    """Return the canonical tool names backed by the live dispatcher."""
    return tuple(_CANONICAL_HANDLER_METHODS)


def mcp_capabilities() -> ControlPlaneCapabilities:
    """Capability receipt as seen from the MCP transport.

    The CLI inventory is taken from the CLI parser itself so this receipt and
    the ``l9-memory capabilities`` command report one truth (ADR-082).
    """

    from l9_graphite_memory.cli import cli_command_names

    return build_capabilities(cli_commands=cli_command_names(), mcp_tools=canonical_tool_names())


class UnknownToolArgumentsError(ValueError):
    """A tool call named an argument outside the tool's advertised input schema.

    A ``ValueError``, so every transport reports it as an invalid request.
    """


#: Declared input properties per canonical tool. A KeyError for one of these,
#: absent from the call, is a missing argument; any other is internal.
_TOOL_INPUT_PROPERTIES: dict[str, frozenset[str]] = {
    item["name"]: frozenset(item["inputSchema"].get("properties", {}))
    for item in (*CANONICAL_TOOLS, *GRAPH_TOOLS)
}


def tool_definitions() -> list[dict[str, Any]]:
    definitions = [*CANONICAL_TOOLS, *GRAPH_TOOLS]
    by_name = {item["name"]: item for item in CANONICAL_TOOLS}
    for alias, canonical in ALIASES.items():
        base = by_name[canonical]
        definitions.append(
            {
                **base,
                "name": alias,
                "description": f"Compatibility alias for {canonical}. {base['description']}",
            }
        )
    return definitions


def tool_definitions_for(principal: MemoryPrincipal) -> list[dict[str, Any]]:
    """Tools offered to one principal.

    A hook principal (ADR-108) is offered only the canonical tools its
    envelope binds, never an alias and never ``memory.write_agent``. Every
    other principal sees the full list, as before.
    """

    envelope = principal.hook_envelope
    if principal.principal_type != HOOK_PRINCIPAL_TYPE or envelope is None:
        return tool_definitions()
    allowed = hook_tool_names(envelope)
    return [item for item in CANONICAL_TOOLS if item["name"] in allowed]


def _hook_provenance_evidence(principal: MemoryPrincipal) -> EvidenceRef | None:
    """Server-built ``hook-surface:<surface>`` evidence for a hook principal's write."""

    envelope = principal.hook_envelope
    if principal.principal_type != HOOK_PRINCIPAL_TYPE or envelope is None:
        return None
    return EvidenceRef(
        kind=EvidenceKind.OBSERVATION,
        description="envelope-bound hook principal submitted this memory through MCP",
        source_id=envelope.provenance,
    )


#: Tag prefixes only the server stamps (ADR-044 amendment 2026-12-01). The
#: surface is a server-derived coordinate: a caller tag that equals this
#: principal's own server stamp is that stamp; any other caller value is kept
#: as a ``claimed-`` tag with a receipt warning (decision D25), so it can never
#: equal or impersonate a server stamp.
SURFACE_TAG_PREFIX = "surface:"
SERVER_STAMPED_TAG_PREFIXES: tuple[str, ...] = (
    SURFACE_TAG_PREFIX,
    HOOK_SURFACE_PROVENANCE_PREFIX,
)
#: Prefix a caller surface or hook-surface claim is rewritten under.
CLAIMED_TAG_PREFIX = "claimed-"
#: Caller tags refused on every door: the actor is server-derived, and the
#: ``claimed-`` forms are written only by the server.
CALLER_REFUSED_TAG_PREFIXES: tuple[str, ...] = (
    "actor:",
    *(f"{CLAIMED_TAG_PREFIX}{prefix}" for prefix in SERVER_STAMPED_TAG_PREFIXES),
)
#: Receipt warning prefix for a caller surface claim stored as ``claimed-``.
SURFACE_CLAIM_WARNING = "surface_tag_claimed"


def _server_surface_stamps(principal: MemoryPrincipal) -> tuple[str, ...]:
    """The surface tags the server stamps for this principal on this door."""

    envelope = principal.hook_envelope
    if principal.principal_type == HOOK_PRINCIPAL_TYPE and envelope is not None:
        return (envelope.provenance,)
    if principal.auth_method == OAUTH_AUTH_METHOD and principal.surface_ref:
        return (f"{SURFACE_TAG_PREFIX}{principal.surface_ref}",)
    return ()


def _write_tags(
    principal: MemoryPrincipal, args: dict[str, Any]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Caller tags plus the server's surface stamp, and receipt warnings.

    The server stamps ``hook-surface:<surface>`` from a hook envelope and
    ``surface:<surface_ref>`` from an OAuth actor binding when one was bound.
    On every door a caller ``surface:`` or ``hook-surface:`` tag equal to that
    stamp is dropped as its duplicate; any other value, including one on a door
    with no server surface, is stored as ``claimed-<prefix><value>`` with a
    warning. A caller ``actor:``, ``claimed-surface:`` or
    ``claimed-hook-surface:`` tag is refused. ``agent:`` is not reserved.
    """

    stamps = _server_surface_stamps(principal)
    tags: list[str] = []
    warnings: list[str] = []
    for value in args.get("tags", []):
        tag = str(value)
        stripped = tag.strip()
        folded = stripped.lower()
        refused = next(
            (prefix for prefix in CALLER_REFUSED_TAG_PREFIXES if folded.startswith(prefix)),
            None,
        )
        if refused is not None:
            raise AuthorizationError(f"tags cannot set {refused}*; the server stamps it")
        stamped = next(
            (prefix for prefix in SERVER_STAMPED_TAG_PREFIXES if folded.startswith(prefix)),
            None,
        )
        if stamped is None:
            tags.append(tag)
            continue
        canonical = f"{stamped}{stripped[len(stamped) :]}"
        if canonical in stamps:
            continue  # the server stamp below is this tag
        claimed = f"{CLAIMED_TAG_PREFIX}{canonical}"
        tags.append(claimed)
        warnings.append(
            f"{SURFACE_CLAIM_WARNING}: caller tag {stripped!r} is not this principal's "
            f"server-derived surface; stored as {claimed!r} (ADR-044)"
        )
    tags.extend(stamps)
    return tuple(dict.fromkeys(tags)), tuple(warnings)


def _with_tag_warnings(receipt: Any, warnings: tuple[str, ...]) -> Any:
    """Append tag-normalization warnings to a write receipt."""

    if not warnings:
        return receipt
    return receipt.model_copy(update={"warnings": (*receipt.warnings, *warnings)})


def _dt(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _consent_from_payload(
    value: Any,
    *,
    namespace: str,
    memory_class: MemoryClass,
    principal: MemoryPrincipal,
) -> ConsentGrant | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("consent must be an object")  # noqa: TRY004
    return ConsentGrant(
        subject_id=str(value["subject_id"]),
        namespace=namespace,
        allowed_classes=tuple(
            MemoryClass(str(item)) for item in value.get("allowed_classes", [memory_class.value])
        ),
        purpose=str(value["purpose"]),
        evidence=EvidenceRef(
            kind=EvidenceKind.OBSERVATION,
            description=str(value["evidence_description"]),
            source_id=str(value.get("source_id") or principal.audit_subject),
        ),
        granted_at=_required_granted_at(value),
        expires_at=_dt(value.get("expires_at")),
    )


def _required_granted_at(value: dict[str, Any]) -> datetime:
    if "granted_at" not in value:
        raise ValueError("consent.granted_at is required")
    granted_at = _dt(value.get("granted_at"))
    if granted_at is None:
        raise ValueError("consent.granted_at is required")
    return granted_at


def _numeric_declarations_from_args(args: dict[str, Any]) -> dict[str, str]:
    raw = args.get("numeric_declarations")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("numeric_declarations must be an object")  # noqa: TRY004
    declarations: dict[str, str] = {}
    for token, kind in raw.items():
        if not (str(token).isdigit() and len(str(token)) in {9, 10}):
            raise ValueError("numeric_declarations keys must be 9- or 10-digit tokens")
        if str(kind) not in NUMERIC_DECLARATION_KINDS:
            raise ValueError(
                f"numeric_declarations values must be one of {', '.join(NUMERIC_DECLARATION_KINDS)}"
            )
        declarations[str(token)] = str(kind)
    return declarations


def _declaration_metadata(args: dict[str, Any]) -> dict[str, Any]:
    declarations = _numeric_declarations_from_args(args)
    return {NUMERIC_DECLARATIONS_KEY: declarations} if declarations else {}


#: Description of the explicit evidence the server adds when an OAuth caller's
#: purpose-bound consent names the caller's own verified subject (ADR-103).
OAUTH_SUBJECT_CONSENT_EVIDENCE = (
    "purpose-bound consent granted by the verified OAuth subject for this write"
)


def oauth_hosted_coordinates(principal: MemoryPrincipal) -> HostedIdentityCoordinates:
    """Hosted coordinates of an OAuth principal, built only from server evidence.

    The actor and surface come from the operator binding the resource server
    matched for the token's (subject, client id) pair; the client id is passed
    so that it can never resolve as either. Release and runtime are unknown at
    this layer and stay null.
    """

    actor_ref = f"{ACTOR_REGISTRY_PREFIX}{principal.agent_id}" if principal.agent_id else None
    return hosted_coordinates_from_oauth(
        product_ref=MEMORY_PRODUCT_REF,
        release_digest=None,
        runtime_id=None,
        verified_actor_ref=actor_ref,
        evidence_refs=principal.actor_evidence_refs,
        oauth_client_id=principal.oauth_client_id,
        surface_evidence_ref=principal.surface_ref,
    )


def _server_explicit_evidence(
    principal: MemoryPrincipal, consent: ConsentGrant | None
) -> EvidenceRef | None:
    """Explicit evidence the server itself establishes, or ``None``.

    Over MCP the server decides explicit evidence, never the caller (operator
    decision 2026-11-02). On the OAuth door it has one source: purpose-bound
    consent whose ``subject_id`` is the subject the validated token proves,
    supplied by a caller the server resolved to an actor. Any other consent,
    and every other door, adds nothing here.
    """

    if (
        consent is None
        or principal.auth_method != OAUTH_AUTH_METHOD
        or oauth_hosted_coordinates(principal).actor_ref is None
        or consent.subject_id != principal.principal_id
    ):
        return None
    return EvidenceRef(
        kind=EvidenceKind.EXPLICIT,
        description=OAUTH_SUBJECT_CONSENT_EVIDENCE,
        source_id=principal.audit_subject,
    )


def _evidence_from_args(
    args: dict[str, Any],
    principal: MemoryPrincipal,
    consent: ConsentGrant | None = None,
) -> tuple[EvidenceRef, ...]:
    supplied = args.get("evidence") or []
    if not isinstance(supplied, list):
        raise ValueError("evidence must be a list")  # noqa: TRY004
    refs: list[EvidenceRef] = []
    for item in supplied:
        if not isinstance(item, dict):
            raise ValueError("evidence items must be objects")  # noqa: TRY004
        kind = EvidenceKind(str(item["kind"]))
        description = str(item["description"])
        source_id = str(item["source_id"]) if item.get("source_id") else None
        if kind is EvidenceKind.EXPLICIT:
            # The server decides explicit evidence, never the caller: a claim
            # is kept as a claim (operator decision 2026-11-02).
            refs.append(caller_asserted_explicit(description, source_id=source_id))
            continue
        refs.append(EvidenceRef(kind=kind, description=description, source_id=source_id))
    refs.append(
        EvidenceRef(
            kind=EvidenceKind.OBSERVATION,
            description="authenticated caller submitted this memory through MCP",
            source_id=principal.audit_subject,
        )
    )
    server_explicit = _server_explicit_evidence(principal, consent)
    if server_explicit is not None:
        refs.append(server_explicit)
    hook_evidence = _hook_provenance_evidence(principal)
    if hook_evidence is not None:
        refs.append(hook_evidence)
    return tuple(refs)


#: Auth methods of a principal the stdio transport or the CLI serves locally.
#: Only these may run ``memory.distill`` with no ingest root (ADR-048 amendment 2026-11-22).
_LOCAL_DISTILL_AUTH_METHODS = frozenset(
    {"local", "stdio-local", "stdio-human-door", "stdio-agent-assertion"}
)


def _read_selectors(args: dict[str, Any]) -> dict[str, Any]:
    """The M-C1 read selectors in ``args``, typed; absent ones stay unset."""

    selectors: dict[str, Any] = {}
    if args.get("author") is not None:
        selectors["author"] = str(args["author"])
    if args.get("recorded_after") is not None:
        selectors["recorded_after"] = _dt(args["recorded_after"])
    if args.get("idempotency_key") is not None:
        selectors["idempotency_key"] = str(args["idempotency_key"])
    return selectors


class MCPToolApplication:
    """Convert tool payloads to typed requests and call MemoryService."""

    def __init__(
        self,
        service: MemoryService,
        graph: GraphIntelligenceService | None = None,
        *,
        distill_ingest_root: Path | None = None,
    ) -> None:
        self.service = service
        self._graph = graph
        self.distill_ingest_root = distill_ingest_root

    @property
    def graph(self) -> GraphIntelligenceService:
        """Graph service, composed lazily so construction touches no service state."""

        if self._graph is None:
            from l9_graphite_memory.adapters import NullGraphIntelligence

            self._graph = graph_service_for(self.service, NullGraphIntelligence())
        return self._graph

    def call(self, principal: MemoryPrincipal, name: str, arguments: dict[str, Any]) -> Any:
        # Resolve the tool before anything reads the principal: an unknown
        # name is a method error (-32601) whoever asks, and no handler runs.
        canonical = ALIASES.get(name, name)
        handler_name = _CANONICAL_HANDLER_METHODS.get(canonical)
        if handler_name is None:
            raise KeyError(f"unknown tool: {name}")
        supplied = caller_identity_argument(arguments)
        if supplied is not None:
            raise AuthorizationError(
                f"tool arguments cannot set {supplied}; actor and surface are server-derived"
            )
        if oauth_grant_claims_operator(
            principal.auth_method,
            is_admin=principal.is_admin,
            is_global_admin=principal.is_global_admin,
        ):
            raise AuthorizationError("an OAuth grant is not an operator admin grant")
        # A hook principal (ADR-108) has no actor by construction. Its
        # authority is the operator envelope, enforced on every call before
        # the handler runs; MemoryService still decides the namespace.
        if principal.principal_type == HOOK_PRINCIPAL_TYPE:
            enforce_hook_envelope(principal, canonical, arguments)
        # The actor is the one the resource server bound, from operator
        # configuration, to the token's verified (subject, client id) pair
        # (ADR-103). Without that binding there is no actor.
        if (
            handler_name not in _READ_ONLY_HANDLERS
            and principal.auth_method == OAUTH_AUTH_METHOD
            and oauth_hosted_coordinates(principal).actor_ref is None
        ):
            raise AuthorizationError(
                "consequential write requires server-verified actor evidence; "
                "an OAuth client is not an actor"
            )
        # An argument the tool does not advertise is refused, never ignored:
        # a server that silently drops an unknown selector would answer a
        # filtered query with unfiltered results (M-0).
        unknown = sorted(set(arguments) - _TOOL_INPUT_PROPERTIES[canonical])
        if unknown:
            raise UnknownToolArgumentsError(
                f"invalid {canonical} arguments: unknown argument(s) {', '.join(unknown)}; "
                "the tool's input schema forbids additional properties"
            )
        handler = getattr(self, handler_name)
        try:
            if handler_name == "_graph_operation":
                return self._graph_operation(principal, arguments, tool=canonical)
            return handler(principal, arguments)
        except ValidationError as exc:
            raise ValueError(f"invalid {canonical} arguments: {exc}") from exc
        except KeyError as exc:
            # The transport reports a KeyError as a missing argument (-32602).
            # That is true only for a declared input the caller left out; any
            # other KeyError is a server fault and must not blame the caller.
            key = exc.args[0] if exc.args else None
            if key in _TOOL_INPUT_PROPERTIES.get(canonical, frozenset()) and key not in arguments:
                raise
            raise RuntimeError(f"internal error in {canonical}") from exc

    def _ingest(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        request, warnings = self._write_request_and_warnings(principal, args, tool="memory.ingest")
        return _with_tag_warnings(self.service.write(principal, request), warnings)

    def _write_agent(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        # The vocabulary and the agent-lane allowlist both live in
        # contracts.class_vocabulary, so this lane and the CLI resolve a
        # spelling identically. They did not before: "lesson" landed on
        # `insight` here and on `procedural` there, and a class filter written
        # against one lane silently missed everything the other wrote.
        resolved = agent_writable_class(str(args.get("memory_class", "observation")))
        patched_args = {**args, "memory_class": resolved.value}
        request, warnings = self._write_request_and_warnings(
            principal, patched_args, tool=WRITE_AGENT_TOOL
        )
        return _with_tag_warnings(self.service.write(principal, request), warnings)

    def _write_request(
        self,
        principal: MemoryPrincipal,
        args: dict[str, Any],
        *,
        tool: str,
    ) -> MemoryWriteRequest:
        return self._write_request_and_warnings(principal, args, tool=tool)[0]

    def _write_request_and_warnings(
        self,
        principal: MemoryPrincipal,
        args: dict[str, Any],
        *,
        tool: str,
    ) -> tuple[MemoryWriteRequest, tuple[str, ...]]:
        """The typed write request and the tag warnings for its receipt."""

        # ADR-111: refused before anything else is read, with the form asked for.
        repository = (
            _required_repository(args, tool=tool)
            if tool in REPOSITORY_REQUIRED_WRITE_TOOLS
            else (require_repository(str(args["repository"])) if args.get("repository") else None)
        )
        tags, tag_warnings = _write_tags(principal, args)
        subject = args.get("subject")
        predicate = args.get("predicate")
        object_value = args.get("object")
        assertion = None
        if any((subject, predicate, object_value)):
            if not all((subject, predicate, object_value)):
                raise ValueError("subject, predicate, and object must be supplied together")
            assertion = MemoryAssertion(
                subject=str(subject), predicate=str(predicate), object=str(object_value)
            )
        # One vocabulary on every write tool, not only on the agent lane: a
        # caller moving between memory.ingest and memory.write_agent must not
        # find the same spelling accepted by one and rejected by the other.
        memory_class = resolve_memory_class(str(args.get("memory_class", "observation")))
        consent = _consent_from_payload(
            args.get("consent"),
            namespace=str(args["namespace"]),
            memory_class=memory_class,
            principal=principal,
        )
        request = MemoryWriteRequest(
            namespace=str(args["namespace"]),
            memory_class=memory_class,
            content=str(args["content"]),
            assertion=assertion,
            provenance=Provenance(
                source="mcp",
                source_id=str(args.get("source_id")) if args.get("source_id") else None,
                source_agent_id=principal.agent_id,
                repository=repository,
                tool=tool,
                extraction_method="direct-mcp/v1",
                # Omitted means the door's cap; a caller may only lower it, and
                # MemoryService clamps anything above the cap (ADR-044).
                source_trust=(
                    float(args["source_trust"])
                    if args.get("source_trust") is not None
                    else door_trust_cap(principal)
                ),
            ),
            evidence=_evidence_from_args(args, principal, consent),
            confidence=Confidence(score=float(args.get("confidence", 1.0)), evidence_count=1),
            valid_from=_dt(args.get("valid_from")) or datetime.now(timezone.utc),
            valid_to=_dt(args.get("valid_to")),
            tags=tags,
            idempotency_key=str(args.get("idempotency_key"))
            if args.get("idempotency_key")
            else None,
            supersedes=tuple(UUID(str(value)) for value in args.get("supersedes", [])),
            references=tuple(UUID(str(value)) for value in args.get("references", [])),
            consent=consent,
            metadata=_declaration_metadata(args),
            dry_run=bool(args.get("dry_run", False)),
        )
        return request, tag_warnings

    def _write_governed(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        request, warnings = self._write_request_and_warnings(
            principal, args, tool="memory.write_governed"
        )
        receipt = self.service.write_governed(
            principal, request, task_signature=str(args["task_signature"])
        )
        return _with_tag_warnings(receipt, warnings)

    def _search(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        request = MemorySearchRequest(
            query=str(args["query"]),
            namespaces=tuple(str(value) for value in args.get("namespaces", [])),
            memory_classes=tuple(
                MemoryClass(str(value)) for value in args.get("memory_classes", [])
            ),
            valid_at=_dt(args.get("valid_at")) or datetime.now(timezone.utc),
            recorded_before=_dt(args.get("recorded_before")),
            include_superseded=bool(args.get("include_superseded", False)),
            include_archived=bool(args.get("include_archived", False)),
            min_confidence=float(args.get("min_confidence", 0.0)),
            limit=int(args.get("limit", 20)),
            tags=tuple(str(value) for value in args.get("tags", [])),
            as_of=_dt(args.get("as_of")),
            **_repository_selectors(args),
            **_read_selectors(args),
        )
        return self.service.search(principal, request)

    def _list(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        request = MemoryListRequest(
            namespaces=tuple(str(value) for value in args["namespaces"]),
            memory_classes=tuple(
                MemoryClass(str(value)) for value in args.get("memory_classes", [])
            ),
            tags=tuple(str(value) for value in args.get("tags", [])),
            include_superseded=bool(args.get("include_superseded", False)),
            include_archived=bool(args.get("include_archived", False)),
            include_quarantined=bool(args.get("include_quarantined", False)),
            limit=int(args.get("limit", LIST_DEFAULT_LIMIT)),
            cursor=None if args.get("cursor") is None else str(args["cursor"]),
            **_read_selectors(args),
        )
        return self.service.list_page(principal, request)

    def _export(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        request = ExportRequest(
            namespaces=tuple(str(value) for value in args["namespaces"]),
            as_of=None if args.get("as_of") is None else _dt(args["as_of"]),
            memory_classes=tuple(
                MemoryClass(str(value)) for value in args.get("memory_classes", [])
            ),
            tags=tuple(str(value) for value in args.get("tags", [])),
            max_records=int(args.get("max_records", DEFAULT_MAX_RECORDS)),
        )
        return self.service.export_bundle(
            principal, request, signing_key=export_signing_key_from_env()
        )

    def _hydrate(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.hydrate(
            principal,
            HydrationRequest(
                task=str(args["task"]),
                namespaces=tuple(str(value) for value in args.get("namespaces", [])),
                entities=tuple(str(value) for value in args.get("entities", [])),
                topics=tuple(str(value) for value in args.get("topics", [])),
                memory_classes=tuple(
                    MemoryClass(str(value)) for value in args.get("memory_classes", [])
                ),
                token_budget=int(args.get("token_budget", 1_200)),
                max_records=int(args.get("max_records", 40)),
                tags=tuple(str(value) for value in args.get("tags", [])),
                **_read_selectors(args),
                sections=tuple(MemoryClass(str(value)) for value in args.get("sections", [])),
                **_repository_selectors(args),
                deadline_ms=(
                    int(args["deadline_ms"]) if args.get("deadline_ms") is not None else None
                ),
            ),
        )

    def _get(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        record = self.service.get(principal, UUID(str(args["record_id"])))
        return {
            "found": record is not None,
            "record": record.model_dump(mode="json") if record else None,
        }

    def _conflicts(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.conflicts(principal, str(args["namespace"]))

    def _phase_lock(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.phase_lock(
            principal,
            PhaseLockRequest(
                namespace=str(args["namespace"]),
                task_signature=str(args["task_signature"]),
                ttl_seconds=int(args.get("ttl_seconds", 1_800)),
            ),
        )

    def _verify_phase_lock(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.verify_phase_lock(
            principal,
            str(args["namespace"]),
            str(args["task_signature"]),
        )

    def _lineage(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.lineage(
            principal,
            str(args["namespace"]),
            UUID(str(args["record_id"])),
        )

    def _retention(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.apply_retention(
            principal,
            str(args["namespace"]),
            apply=bool(args.get("apply", False)),
        )

    def _delete(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.delete(
            principal,
            DeletionRequest(
                record_id=UUID(str(args["record_id"])),
                reason=str(args["reason"]),
                verification_reference=str(args["verification_reference"]),
                dry_run=bool(args.get("dry_run", False)),
            ),
        )

    def _record_namespace(self, principal: MemoryPrincipal, record_id: UUID) -> str:
        record = self.service.get(principal, record_id)
        if record is None:
            raise ValueError(f"record not found: {record_id}")
        return record.namespace

    def _promote(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.promote(
            principal,
            PromotionRequest(
                record_id=UUID(str(args["record_id"])),
                target_class=MemoryClass(str(args["target_class"])),
                reason=str(args["reason"]),
                explicit_confirmation=bool(args.get("explicit_confirmation", False)),
                governance_approval=bool(args.get("governance_approval", False)),
                test_success_count=int(args.get("test_success_count", 0)),
                supporting_record_ids=tuple(
                    UUID(str(value)) for value in args.get("supporting_record_ids", [])
                ),
                consent=_consent_from_payload(
                    args.get("consent"),
                    namespace=self._record_namespace(principal, UUID(str(args["record_id"]))),
                    memory_class=MemoryClass(str(args["target_class"])),
                    principal=principal,
                ),
            ),
        )

    def _bootstrap(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        if not principal.is_admin:
            raise AuthorizationError("memory.bootstrap requires administrator authority")
        receipts = RepositoryBootstrapper(self.service).bootstrap(
            principal,
            Path(str(args.get("repo_path", "."))),
            namespace=str(args["namespace"]),
            dry_run=bool(args.get("dry_run", False)),
        )
        return {
            "receipt_count": len(receipts),
            "receipts": [item.model_dump(mode="json") for item in receipts],
        }

    def _distill(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        if not principal.is_admin:
            raise AuthorizationError("memory.distill requires administrator authority")
        # D4, ADR-048 amendment 2026-11-22: the tool reads one configured folder, never any server
        # path. Without a folder it serves only a local stdio principal, whose
        # process already holds the filesystem; every other auth method is a
        # remote caller and is refused rather than guessed local.
        root = self.distill_ingest_root
        requested = Path(str(args["path"])).expanduser()
        if root is None:
            if principal.auth_method not in _LOCAL_DISTILL_AUTH_METHODS:
                raise AuthorizationError("memory.distill disabled: no ingest root configured")
            source = requested.resolve()
        else:
            resolved_root = root.expanduser().resolve()
            source = (requested if requested.is_absolute() else resolved_root / requested).resolve()
            if not source.is_relative_to(resolved_root):
                raise AuthorizationError(
                    "memory.distill refused: path outside ingest root (resolved through symlinks)"
                )
        return SourceDistiller(self.service).distill_path(
            principal,
            source,
            namespace=str(args["namespace"]),
            repository=str(args["repository"]) if args.get("repository") else None,
            dry_run=bool(args.get("dry_run", False)),
        )

    def _synthesize_procedures(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        namespace = str(args["namespace"])
        self.service.namespace_policy.require(principal, AuthorizationAction.PROMOTE, namespace)
        synthesizer = PatternProceduralSynthesizer(
            self.service.store,
            minimum_support=int(args.get("minimum_support", 3)),
        )
        return ProceduralSynthesisWorker(self.service, synthesizer).run(
            principal,
            namespace=namespace,
            source_record_ids=tuple(UUID(str(value)) for value in args["source_record_ids"]),
            dry_run=bool(args.get("dry_run", False)),
        )

    def _health(self, _principal: MemoryPrincipal, _args: dict[str, Any]) -> Any:
        return self.service.health()

    def _capabilities(self, _principal: MemoryPrincipal, _args: dict[str, Any]) -> Any:
        return mcp_capabilities()

    def _graph_operation(
        self, principal: MemoryPrincipal, args: dict[str, Any], *, tool: str = ""
    ) -> Any:
        """One typed graph-intelligence operation; scope is never an argument."""

        operation = GRAPH_OPERATION_TOOLS[tool]
        request = GraphIntelligenceRequest.model_validate({**args, "operation": operation.value})
        return self.graph.execute(principal, request)

    def _graph_capabilities(self, _principal: MemoryPrincipal, _args: dict[str, Any]) -> Any:
        return self.graph.capability_report()

    def _close(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        return self.service.close(
            principal,
            CloseRequest(
                namespace=str(args["namespace"]),
                summary=str(args["summary"]),
                session_id=str(args["session_id"]) if args.get("session_id") else None,
                capsule_digest=str(args["capsule_digest"]) if args.get("capsule_digest") else None,
                idempotency_key=(
                    str(args["idempotency_key"]) if args.get("idempotency_key") else None
                ),
                repository=_required_repository(args, tool="memory.close"),
                dry_run=bool(args.get("dry_run", False)),
            ),
        )

    def _ingest_governed_candidate(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        payload = args.get("candidate") if "candidate" in args else args
        if not isinstance(payload, dict):
            raise TypeError("candidate payload must be an object")
        return GeneratedDataService(self.service).ingest_governed_candidate(principal, payload)

    def _record_reuse(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        payload = args.get("event") if "event" in args else args
        if not isinstance(payload, dict):
            raise TypeError("reuse event payload must be an object")
        return GeneratedDataService(self.service).record_reuse(principal, payload)

    def _invalidate_source(self, principal: MemoryPrincipal, args: dict[str, Any]) -> Any:
        payload = args.get("request") if "request" in args else args
        if not isinstance(payload, dict):
            raise TypeError("invalidation request payload must be an object")
        return GeneratedDataService(self.service).invalidate_by_source(principal, payload)

    def _generated_data_capabilities(
        self, _principal: MemoryPrincipal, _args: dict[str, Any]
    ) -> Any:
        return GeneratedDataService.generated_data_capabilities()
