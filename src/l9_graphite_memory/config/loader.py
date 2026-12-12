# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/config/loader.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Load settings from one optional YAML file and environment overrides."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from l9_graphite_memory.errors import ConfigurationError

from .models import MemorySettings, TokenPrincipalConfig

_ENV_TO_FIELD = {
    "L9_MEMORY_DATA_DIR": "data_dir",
    "L9_MEMORY_STATE_DIR": "state_dir",
    "L9_MEMORY_STORE_BACKEND": "store_backend",
    "L9_MEMORY_DATABASE_PATH": "database_path",
    "L9_MEMORY_POSTGRES_DSN": "postgres_dsn",
    "L9_MEMORY_POSTGRES_STATEMENT_TIMEOUT_MS": "postgres_statement_timeout_ms",
    "L9_MEMORY_POSTGRES_CONNECT_TIMEOUT_S": "postgres_connect_timeout_s",
    "L9_MEMORY_POSTGRES_LOCK_TIMEOUT_MS": "postgres_lock_timeout_ms",
    "L9_MEMORY_POSTGRES_SEARCH_STATEMENT_TIMEOUT_MS": "postgres_search_statement_timeout_ms",
    "L9_MEMORY_POSTGRES_STARTUP_LOCK_TIMEOUT_MS": "postgres_startup_lock_timeout_ms",
    "L9_MEMORY_ACKNOWLEDGE_BACKEND_TRANSITION": "acknowledge_backend_transition",
    "L9_MEMORY_REGISTRY_PATH": "registry_path",
    "L9_MEMORY_WORKSPACE_NAMESPACE": "workspace_namespace",
    "L9_MEMORY_DISTILL_INGEST_ROOT": "distill_ingest_root",
    "L9_MEMORY_ENABLED": "memory_enabled",
    "L9_MEMORY_WRITE_GATES": "write_gates_enabled",
    "L9_MEMORY_GATE_TTL_MINUTES": "gate_ttl_minutes",
    "L9_MEMORY_PROJECTION_RUNTIME": "projection_runtime",
    "L9_MEMORY_PROJECTION_MANIFEST": "projection_manifest",
    "L9_MEMORY_PROJECTION_MANIFEST_HISTORY": "projection_manifest_history",
    "L9_MEMORY_PROJECTION_BACKEND": "projection_backend",
    "L9_MEMORY_QUARANTINE_REVIEW_PROVIDER": "quarantine_review_provider",
    "GRAPHITI_MCP_URL": "graphiti_mcp_url",
    "GRAPHITI_MCP_TOKEN": "graphiti_mcp_token",
    "L9_MEMORY_GRAPHITI_EPISODE_LOOKUP_LIMIT": "graphiti_episode_lookup_limit",
    "ZEP_API_KEY": "zep_api_key",
    "ZEP_API_URL": "zep_api_url",
    "L9_MEMORY_PROJECTION_REQUIRED": "projection_required",
    "L9_MEMORY_GRAPH_BACKEND": "graph_intelligence_backend",
    "L9_MEMORY_GRAPH_REQUIRED": "graph_intelligence_required",
    "L9_MEMORY_GRAPH_NEO4J_URI": "graph_neo4j_uri",
    "L9_MEMORY_GRAPH_NEO4J_DATABASE": "graph_neo4j_database",
    "L9_MEMORY_GRAPH_NEO4J_USER": "graph_neo4j_user",
    "L9_MEMORY_GRAPH_NEO4J_PASSWORD": "graph_neo4j_password",
    "L9_MEMORY_GRAPH_QUERY_TIMEOUT_MS": "graph_query_timeout_ms",
    "L9_MEMORY_GRAPH_GDS_MAX_NODES": "graph_gds_max_nodes",
    "L9_MEMORY_GRAPH_RELATIONSHIP_ALLOWLIST": "graph_relationship_allowlist",
    "L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT": "graph_expected_schema_fingerprint",
    "L9_MEMORY_GRAPH_LINK_PREDICTION": "graph_link_prediction_enabled",
    "L9_MEMORY_GRAPH_MATURITY_CEILING": "graph_algorithm_maturity_ceiling",
    "L9_MEMORY_ACTIVE_BACKEND": "active_memory_backend",
    "L9_MEMORY_ACTIVE_REQUIRED": "active_memory_required",
    "L9_MEMORY_ACTIVE_DEPLOYMENT_ID": "active_deployment_id",
    "L9_MEMORY_ACTIVE_TRUST_DOMAIN": "active_trust_domain",
    "L9_MEMORY_ACTIVE_ENVIRONMENT": "active_environment",
    "L9_MEMORY_ACTIVE_REDIS_URL_ENV": "active_redis_url_env",
    "L9_MEMORY_ACTIVE_REDIS_URL_FILE": "active_redis_url_file",
    "L9_MEMORY_ACTIVE_REDIS_PASSWORD_FILE": "active_redis_password_file",
    "L9_MEMORY_ACTIVE_REDIS_SECRET_REFERENCE": "active_redis_secret_reference",
    "L9_MEMORY_ACTIVE_REDIS_HOST": "active_redis_host",
    "L9_MEMORY_ACTIVE_REDIS_PORT": "active_redis_port",
    "L9_MEMORY_ACTIVE_REDIS_DATABASE": "active_redis_database",
    "L9_MEMORY_ACTIVE_REDIS_TLS": "active_redis_tls",
    "L9_MEMORY_ACTIVE_REDIS_USERNAME": "active_redis_username",
    "L9_MEMORY_ACTIVE_KEY_PREFIX": "active_key_prefix",
    "L9_MEMORY_ACTIVE_CONTEXT_TTL_SECONDS": "active_context_ttl_seconds",
    "L9_MEMORY_ACTIVE_PRESENCE_TTL_SECONDS": "active_presence_ttl_seconds",
    "L9_MEMORY_ACTIVE_HEARTBEAT_INTERVAL_SECONDS": "active_heartbeat_interval_seconds",
    "L9_MEMORY_ACTIVE_LEASE_TTL_SECONDS": "active_lease_ttl_seconds",
    "L9_MEMORY_ACTIVE_HEARTBEAT_FAILURE_THRESHOLD": "active_heartbeat_failure_threshold",
    "L9_MEMORY_HTTP_AUTH_REQUIRED": "http_auth_required",
    "L9_MEMORY_HTTP_AUTH_MODE": "http_auth_mode",
    "L9_MEMORY_HTTP_OAUTH_ISSUER": "http_oauth_issuer",
    "L9_MEMORY_HTTP_ALLOWED_ORIGINS": "http_allowed_origins",
    "L9_MEMORY_HTTP_AGENT_ASSERTION_MAX_TTL_SECONDS": "http_agent_assertion_max_ttl_seconds",
    "L9_MEMORY_LOCAL_PRINCIPAL_ID": "local_principal_id",
    "L9_MEMORY_LOCAL_TENANT_ID": "local_tenant_id",
    "L9_MEMORY_LOCAL_ORGANIZATION_ID": "local_organization_id",
    "L9_MEMORY_LOCAL_WORKSPACE_ID": "local_workspace_id",
    "L9_MEMORY_LOCAL_USER_ID": "local_user_id",
    "L9_MEMORY_LOCAL_AGENT_ID": "local_agent_id",
    "L9_MEMORY_LOCAL_READ_NAMESPACES": "local_read_namespaces",
    "L9_MEMORY_LOCAL_WRITE_NAMESPACES": "local_write_namespaces",
    "L9_MEMORY_LOCAL_PROMOTE_NAMESPACES": "local_promote_namespaces",
    "L9_MEMORY_LOCAL_MAINTAIN_NAMESPACES": "local_maintain_namespaces",
    "L9_MEMORY_LOCAL_IS_ADMIN": "local_is_admin",
    "L9_MEMORY_LOCAL_IS_GLOBAL_ADMIN": "local_is_global_admin",
    "L9_MEMORY_OUTBOX_BATCH_SIZE": "outbox_batch_size",
    "L9_MEMORY_OUTBOX_MAX_ATTEMPTS": "outbox_max_attempts",
    "L9_MEMORY_OUTBOX_BASE_DELAY_SECONDS": "outbox_base_delay_seconds",
    "L9_MEMORY_OUTBOX_LEASE_SECONDS": "outbox_lease_seconds",
    "L9_MEMORY_DEFAULT_SEARCH_LIMIT": "default_search_limit",
    "L9_MEMORY_DEFAULT_TOKEN_BUDGET": "default_token_budget",
    "L9_MEMORY_LOG_LEVEL": "log_level",
    "L9_MEMORY_JSON_LOGS": "json_logs",
}

_BOOL_FIELDS = {
    "acknowledge_backend_transition",
    "memory_enabled",
    "write_gates_enabled",
    "projection_required",
    "graph_intelligence_required",
    "graph_link_prediction_enabled",
    "active_memory_required",
    "active_redis_tls",
    "http_auth_required",
    "json_logs",
    "local_is_admin",
    "local_is_global_admin",
}
_LIST_FIELDS = {
    "graph_relationship_allowlist",
    "http_allowed_origins",
    "projection_manifest_history",
    "local_read_namespaces",
    "local_write_namespaces",
    "local_promote_namespaces",
    "local_maintain_namespaces",
}


_INT_FIELDS = {
    "graphiti_episode_lookup_limit",
    "graph_query_timeout_ms",
    "graph_gds_max_nodes",
    "postgres_statement_timeout_ms",
    "postgres_connect_timeout_s",
    "postgres_lock_timeout_ms",
    "postgres_search_statement_timeout_ms",
    "postgres_startup_lock_timeout_ms",
    "http_agent_assertion_max_ttl_seconds",
    "active_redis_port",
    "active_redis_database",
    "active_context_ttl_seconds",
    "active_presence_ttl_seconds",
    "active_heartbeat_interval_seconds",
    "active_lease_ttl_seconds",
    "active_heartbeat_failure_threshold",
    "gate_ttl_minutes",
    "outbox_batch_size",
    "outbox_max_attempts",
    "outbox_base_delay_seconds",
    "outbox_lease_seconds",
    "default_search_limit",
    "default_token_budget",
}


def _parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"invalid boolean value: {value!r}")


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigurationError(f"configuration file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigurationError("configuration root must be a mapping")
    return dict(raw)


def _load_auth_tokens() -> dict[str, TokenPrincipalConfig]:
    raw_json = os.environ.get("L9_MEMORY_AUTH_TOKENS_JSON", "").strip()
    path_value = os.environ.get("L9_MEMORY_AUTH_TOKENS_FILE", "").strip()
    if raw_json and path_value:
        raise ConfigurationError(
            "set only one of L9_MEMORY_AUTH_TOKENS_JSON or L9_MEMORY_AUTH_TOKENS_FILE"
        )
    if path_value:
        path = Path(path_value).expanduser()
        if not path.is_file():
            raise ConfigurationError(f"auth token file not found: {path}")
        raw_json = path.read_text(encoding="utf-8")
    if not raw_json:
        return {}
    try:
        decoded = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"invalid token configuration JSON: {exc}") from exc
    if not isinstance(decoded, dict):
        raise ConfigurationError("auth token configuration must be a token-to-principal mapping")
    return {
        str(token): TokenPrincipalConfig.model_validate(claims) for token, claims in decoded.items()
    }


def load_settings(config_path: str | Path | None = None) -> MemorySettings:
    """Resolve canonical settings: defaults -> YAML -> environment."""

    selected = config_path or os.environ.get("L9_MEMORY_CONFIG")
    data: dict[str, Any] = {}
    source = "defaults"
    if selected:
        path = Path(selected).expanduser()
        data.update(_load_yaml(path))
        source = str(path)

    for env_name, field_name in _ENV_TO_FIELD.items():
        raw = os.environ.get(env_name)
        if raw is None:
            continue
        if field_name in _BOOL_FIELDS:
            value: Any = _parse_bool(raw)
        elif field_name in _LIST_FIELDS:
            value = tuple(item.strip() for item in raw.split(",") if item.strip())
        elif field_name in _INT_FIELDS:
            try:
                value = int(raw)
            except ValueError as exc:
                raise ConfigurationError(f"{env_name} must be an integer") from exc
        else:
            value = raw
        data[field_name] = value

    auth_tokens = _load_auth_tokens()
    if auth_tokens:
        data["auth_tokens"] = auth_tokens
    data["config_source"] = source

    try:
        settings = MemorySettings.model_validate(data)
    except Exception as exc:
        raise ConfigurationError(f"invalid memory settings: {exc}") from exc

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_database_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
