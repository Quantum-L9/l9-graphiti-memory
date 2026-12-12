# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/config/models.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Typed configuration. Defaults live here and nowhere else."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from l9_graphite_memory.graph.ports import DEFAULT_RELATIONSHIP_ALLOWLIST

_RELATIONSHIP_TYPE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


class TokenPrincipalConfig(BaseModel):
    """Principal claims associated with one server-side bearer token."""

    model_config = ConfigDict(extra="forbid")

    principal_id: str = Field(min_length=1, max_length=200)
    tenant_id: str = Field(min_length=1, max_length=200)
    organization_id: str = "default"
    workspace_id: str = "default"
    user_id: str | None = None
    agent_id: str | None = None
    roles: tuple[str, ...] = ()
    read_namespaces: tuple[str, ...] = ()
    write_namespaces: tuple[str, ...] = ()
    promote_namespaces: tuple[str, ...] = ()
    maintain_namespaces: tuple[str, ...] = ()
    is_admin: bool = False
    is_global_admin: bool = False

    @field_validator(
        "read_namespaces",
        "write_namespaces",
        "promote_namespaces",
        "maintain_namespaces",
        mode="after",
    )
    @classmethod
    def _expand_derived_grants(
        cls, value: tuple[str, ...], info: ValidationInfo
    ) -> tuple[str, ...]:
        # ADR-107: `@l9-repositories` expands here, once, at grant load.
        from l9_graphite_memory.authz.derived_grants import expand_grant_field

        return expand_grant_field(str(info.field_name), value)


class MemorySettings(BaseModel):
    """Resolved process settings with explicit security and degradation behavior."""

    # Every field that carries a credential, a connection coordinate (host,
    # user, URL, DSN) or an unstructured bag is ``repr=False``: a repr or a log
    # of settings must not print it (U-011). ``model_dump`` is unchanged, since
    # callers need the values. tests/unit/test_secret_disclosure.py fails when
    # a new secret-shaped field is repr-visible.

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    data_dir: Path = Field(default_factory=lambda: Path("~/.local/share/l9-memory").expanduser())
    state_dir: Path = Field(default_factory=lambda: Path("~/.local/state/l9-memory").expanduser())
    # "sqlite" is a local/single-process ledger and is not a distributed
    # authority. Shared multi-agent deployments must select "postgres" so every
    # agent and worker reads and writes one canonical store (ADR-072).
    store_backend: Literal["sqlite", "postgres"] = "sqlite"
    database_path: Path | None = None
    postgres_dsn: str | None = Field(default=None, repr=False)
    postgres_statement_timeout_ms: int = Field(default=30_000, ge=1_000, le=600_000)
    # PostgreSQL waits bounded by MEM-PG-PREFILTER / MEM-FIX-CARRY (ADR-039).
    # Defaults equal the store's DEFAULT_* constants; zero, which PostgreSQL and
    # libpq read as "no limit", is refused like every value below the floor.
    postgres_connect_timeout_s: int = Field(default=10, ge=1, le=300)
    postgres_lock_timeout_ms: int = Field(default=10_000, ge=100, le=600_000)
    postgres_search_statement_timeout_ms: int = Field(default=10_000, ge=1_000, le=600_000)
    # Each startup advisory-lock wait (MEM-CONV-335 F02): long, so a concurrent
    # migration finishes; finite, so a holder that never releases fails startup.
    postgres_startup_lock_timeout_ms: int = Field(default=600_000, ge=1_000, le=3_600_000)
    # Selecting a different backend points at a different canonical store.
    # Startup refuses when the configured store is empty while a prior ledger
    # still holds records, unless the operator says that is intended (ADR-077).
    acknowledge_backend_transition: bool = False
    registry_path: Path | None = None
    workspace_namespace: str = "l9-workspace"
    # The one folder ``memory.distill`` may read (ADR-048 amendment 2026-11-22, D4). Every MCP
    # distill path is resolved, symlinks included, and refused unless it lies
    # inside this folder. Unset disables ``memory.distill`` for remote (HTTP)
    # principals; the local ``l9-memory distill`` CLI does not read it.
    distill_ingest_root: Path | None = None

    memory_enabled: bool = True
    write_gates_enabled: bool = False
    gate_ttl_minutes: int = Field(default=30, ge=1, le=1_440)

    # "legacy" builds the one scalar ``projection_backend``; "manifest" builds
    # every target of the compiled ``projection_manifest``. The two are
    # mutually exclusive and never auto-detected (ADR-084).
    projection_runtime: Literal["legacy", "manifest"] = "legacy"
    projection_manifest: Path | None = None
    # Earlier revisions of ``projection_manifest`` whose targets may still hold
    # copies or own queued lifecycle events. Their targets stay addressable for
    # retirement and erasure only; a runtime that cannot address a persisted
    # identity refuses to start (ADR-084).
    projection_manifest_history: tuple[Path, ...] = ()
    projection_backend: Literal["none", "http", "zep"] = "none"
    # ``package.module:factory`` returning a StructuredReviewProvider; the
    # model binding stays outside this package (ADR-080). Unset means every
    # quarantined record is reported as unreviewed by scheduled maintenance.
    quarantine_review_provider: str | None = None
    graphiti_mcp_url: str | None = Field(default=None, repr=False)
    graphiti_mcp_token: str | None = Field(default=None, repr=False)
    # Bounded name lookup for Graphiti episodes without a provider uuid
    # (ADR-091); raise it for groups holding more episodes.
    graphiti_episode_lookup_limit: int = Field(default=1_000, ge=1, le=100_000)
    zep_api_key: str | None = Field(default=None, repr=False)
    zep_api_url: str | None = Field(default=None, repr=False)
    projection_required: bool = False

    # Structural graph intelligence over the Graphiti projection (ADR-086).
    # A separate least-privilege reader credential; never Graphiti's writer.
    graph_intelligence_backend: Literal["none", "neo4j"] = "none"
    graph_intelligence_required: bool = False
    graph_neo4j_uri: str | None = Field(default=None, repr=False)
    graph_neo4j_database: str = "neo4j"
    graph_neo4j_user: str | None = Field(default=None, repr=False)
    graph_neo4j_password: str | None = Field(default=None, repr=False)
    graph_query_timeout_ms: int = Field(default=3_000, ge=10, le=30_000)
    graph_gds_max_nodes: int = Field(default=50_000, ge=1, le=5_000_000)
    graph_relationship_allowlist: tuple[str, ...] = DEFAULT_RELATIONSHIP_ALLOWLIST
    graph_expected_schema_fingerprint: str | None = None
    graph_link_prediction_enabled: bool = False
    graph_algorithm_maturity_ceiling: Literal["production", "beta", "alpha"] = "production"

    # Active memory: ephemeral presence, leases, context and awareness shared by
    # concurrently running agents (ADR-065 .. ADR-068). ``none`` binds the null
    # adapters, which refuse every operation explicitly; ``redis`` binds the
    # Redis store and the Redis awareness bus to one deployment identity. The
    # credential is never a settings value: exactly one ADR-066 source names
    # where it is read at runtime.
    active_memory_backend: Literal["none", "redis"] = "none"
    active_memory_required: bool = False
    active_deployment_id: str | None = None
    active_trust_domain: str | None = None
    active_environment: Literal["development", "test", "staging", "production"] = "development"
    active_redis_url_env: str | None = Field(default=None, repr=False)
    active_redis_url_file: Path | None = Field(default=None, repr=False)
    active_redis_password_file: Path | None = Field(default=None, repr=False)
    active_redis_secret_reference: str | None = Field(default=None, repr=False)
    active_redis_host: str | None = Field(default=None, repr=False)
    active_redis_port: int = Field(default=6379, ge=1, le=65_535)
    active_redis_database: int = Field(default=0, ge=0, le=15)
    active_redis_tls: bool = True
    active_redis_username: str | None = Field(default=None, repr=False)
    active_key_prefix: str = "l9gm:active"
    active_context_ttl_seconds: int = Field(default=60, ge=1, le=86_400)
    active_presence_ttl_seconds: int = Field(default=30, ge=1, le=86_400)
    active_heartbeat_interval_seconds: int = Field(default=10, ge=1, le=3_600)
    active_lease_ttl_seconds: int = Field(default=30, ge=2, le=86_400)
    active_heartbeat_failure_threshold: int = Field(default=3, ge=1, le=100)

    http_auth_required: bool = True
    # Which credential the HTTP transport verifies (ADR-098). "bearer" maps a
    # static server-side token to configured principal claims (service
    # principals). "signed-agent" verifies, on every request, the same signed
    # agent assertion and canonical identity assertion the stdio agent door
    # verifies, then loads that agent's server-side grant. Only "signed-agent"
    # establishes a remote agent identity. "oauth" is the resource server of
    # ADR-100 and ADR-102: every request carries an access token issued by
    # ``http_oauth_issuer`` for the Memory resource, validated against that
    # issuer's published keys. An OAuth principal is a subject, never an actor.
    http_auth_mode: Literal["bearer", "signed-agent", "oauth"] = "bearer"
    # The authorization server whose access tokens "oauth" mode admits: an
    # https URL, compared with the token's ``iss`` claim character for
    # character. It has no default and is never derived; "oauth" mode refuses
    # to start without it.
    http_oauth_issuer: str | None = None
    # Browser origins allowed to reach /mcp. A request carrying any other
    # Origin header is refused with 403 (DNS-rebinding defence); a request
    # without one (a non-browser MCP client) is unaffected.
    http_allowed_origins: tuple[str, ...] = ()
    # Ceiling on a signed agent assertion's remaining lifetime over HTTP. The
    # token is reusable until it expires, so its lifetime bounds replay.
    http_agent_assertion_max_ttl_seconds: int = Field(default=3600, ge=60, le=86_400)
    auth_tokens: dict[str, TokenPrincipalConfig] = Field(default_factory=dict, repr=False)
    local_principal_id: str = "local-operator"
    local_tenant_id: str = "local"
    local_organization_id: str = "local"
    local_workspace_id: str = "local"
    local_user_id: str | None = None
    local_agent_id: str | None = "l9-memory-cli"
    local_read_namespaces: tuple[str, ...] = ()
    local_write_namespaces: tuple[str, ...] = ()
    local_promote_namespaces: tuple[str, ...] = ()
    local_maintain_namespaces: tuple[str, ...] = ()

    @field_validator(
        "local_read_namespaces",
        "local_write_namespaces",
        "local_promote_namespaces",
        "local_maintain_namespaces",
        mode="after",
    )
    @classmethod
    def _expand_derived_grants(
        cls, value: tuple[str, ...], info: ValidationInfo
    ) -> tuple[str, ...]:
        # ADR-107: `@l9-repositories` expands here, once, at grant load.
        from l9_graphite_memory.authz.derived_grants import expand_grant_field

        return expand_grant_field(str(info.field_name), value)

    local_is_admin: bool = False
    local_is_global_admin: bool = False

    outbox_batch_size: int = Field(default=50, ge=1, le=1_000)
    outbox_max_attempts: int = Field(default=8, ge=1, le=100)
    outbox_base_delay_seconds: int = Field(default=5, ge=1, le=3_600)
    # How long a claimed outbox event stays owned before another worker may
    # recover it. Must exceed the slowest expected projection call.
    outbox_lease_seconds: int = Field(default=300, ge=5, le=86_400)

    default_search_limit: int = Field(default=20, ge=1, le=200)
    default_token_budget: int = Field(default=1_200, ge=128, le=64_000)
    log_level: str = "INFO"
    json_logs: bool = True

    config_source: str = "defaults"
    extra: dict[str, Any] = Field(default_factory=dict, repr=False)

    @field_validator(
        "data_dir",
        "state_dir",
        "database_path",
        "registry_path",
        "distill_ingest_root",
        "projection_manifest",
        "active_redis_url_file",
        "active_redis_password_file",
        mode="before",
    )
    @classmethod
    def expand_path(cls, value: object) -> object:
        if isinstance(value, str):
            return Path(value).expanduser()
        return value

    @field_validator("projection_manifest_history", mode="before")
    @classmethod
    def expand_history_paths(cls, value: object) -> object:
        if isinstance(value, str):
            value = [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list | tuple):
            return tuple(
                Path(item).expanduser() if isinstance(item, str) else item for item in value
            )
        return value

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            raise ValueError(f"unsupported log level: {value}")
        return normalized

    @field_validator("graph_relationship_allowlist")
    @classmethod
    def validate_relationship_allowlist(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for relationship in value:
            if not _RELATIONSHIP_TYPE.fullmatch(relationship):
                raise ValueError(f"invalid graph relationship type: {relationship!r}")
        return value

    @model_validator(mode="after")
    def validate_graph_intelligence(self) -> MemorySettings:
        if self.graph_intelligence_backend == "neo4j" and not (self.graph_neo4j_uri or "").strip():
            raise ValueError(
                "graph_intelligence_backend 'neo4j' requires graph_neo4j_uri "
                "(set L9_MEMORY_GRAPH_NEO4J_URI)"
            )
        return self

    @property
    def active_redis_credential_sources(self) -> tuple[str, ...]:
        """The ADR-066 credential sources this configuration names."""

        return tuple(
            name
            for name, value in (
                ("url_file", self.active_redis_url_file),
                ("password_file", self.active_redis_password_file),
                ("secret_provider_reference", self.active_redis_secret_reference),
                ("url_env", self.active_redis_url_env),
            )
            if value
        )

    @model_validator(mode="after")
    def validate_active_memory(self) -> MemorySettings:
        if self.active_memory_backend != "redis":
            return self
        missing = [
            name
            for name, value in (
                (
                    "active_deployment_id (L9_MEMORY_ACTIVE_DEPLOYMENT_ID)",
                    self.active_deployment_id,
                ),
                ("active_trust_domain (L9_MEMORY_ACTIVE_TRUST_DOMAIN)", self.active_trust_domain),
            )
            if not (value or "").strip()
        ]
        if missing:
            raise ValueError(
                "active_memory_backend 'redis' requires a deployment identity: "
                + ", ".join(missing)
            )
        sources = self.active_redis_credential_sources
        if len(sources) != 1:
            raise ValueError(
                "active_memory_backend 'redis' requires exactly one credential source "
                "(active_redis_url_file, active_redis_password_file with active_redis_host, "
                f"active_redis_secret_reference, or active_redis_url_env); found {list(sources)}"
            )
        if sources == ("password_file",) and not (self.active_redis_host or "").strip():
            raise ValueError("active_redis_password_file requires active_redis_host")
        if self.active_lease_ttl_seconds <= self.active_heartbeat_interval_seconds:
            raise ValueError(
                "active_lease_ttl_seconds must exceed active_heartbeat_interval_seconds, "
                "or every heartbeat would find its lease already lapsed"
            )
        if self.active_presence_ttl_seconds <= self.active_heartbeat_interval_seconds:
            raise ValueError(
                "active_presence_ttl_seconds must exceed active_heartbeat_interval_seconds, "
                "or every session would drop out of presence between two heartbeats"
            )
        if self.active_context_ttl_seconds < self.active_presence_ttl_seconds:
            raise ValueError(
                "active_context_ttl_seconds must be at least active_presence_ttl_seconds, "
                "or a session could stay present after its context expired"
            )
        return self

    @model_validator(mode="after")
    def validate_store_backend(self) -> MemorySettings:
        if self.store_backend == "postgres" and not (self.postgres_dsn or "").strip():
            raise ValueError(
                "store_backend 'postgres' requires postgres_dsn (set L9_MEMORY_POSTGRES_DSN)"
            )
        return self

    @model_validator(mode="after")
    def validate_projection_runtime(self) -> MemorySettings:
        if self.projection_runtime == "legacy":
            if self.projection_manifest is not None:
                raise ValueError(
                    "projection_manifest is only valid with projection_runtime 'manifest'"
                )
            if self.projection_manifest_history:
                raise ValueError(
                    "projection_manifest_history is only valid with projection_runtime 'manifest'"
                )
            return self
        if self.projection_manifest in self.projection_manifest_history:
            raise ValueError(
                "projection_manifest_history lists the current projection_manifest; "
                "history holds earlier revisions only"
            )
        if self.projection_manifest is None:
            raise ValueError(
                "projection_runtime 'manifest' requires projection_manifest "
                "(set L9_MEMORY_PROJECTION_MANIFEST)"
            )
        if self.projection_backend != "none":
            raise ValueError(
                "projection_runtime 'manifest' is mutually exclusive with the scalar "
                f"projection_backend {self.projection_backend!r}; set it to 'none'"
            )
        if self.projection_required:
            raise ValueError(
                "projection_required is a legacy scalar policy; in manifest mode a target "
                "declares required itself"
            )
        return self

    @property
    def resolved_database_path(self) -> Path:
        return (self.database_path or self.data_dir / "memory.sqlite3").expanduser()

    @property
    def is_shared_store(self) -> bool:
        """True when canonical state is shared rather than process-local."""

        return self.store_backend == "postgres"
