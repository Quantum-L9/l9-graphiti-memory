# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/client_config/__init__.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-07-27

"""Canonical client instantiation control plane for editor MCP configs.

This package owns the full lifecycle for wiring the memory control plane
into MCP clients (Cursor first). Every mutation is atomic, evidence-bearing,
fail-closed, and scoped to the single managed server entry. No module in
this package may talk to record stores or projection providers directly;
proof of local instantiation is obtained only through the generated server
command over the MCP stdio protocol. A native Streamable HTTP entry is
written here too, but its OAuth connection is host-managed by the client and
no probe in this package claims to prove it.
"""

from __future__ import annotations

from .contracts import (
    ClientConfigAction,
    ClientConfigReceipt,
    ClientConfigStatus,
    CursorConfigInspection,
    ManagedServerEntry,
    ManagedTransport,
    ProbeReceipt,
    ProbeStep,
)
from .cursor import (
    CURSOR_NATIVE_CLIENT_ID,
    DEFAULT_TRANSPORT,
    MANAGED_SERVER_KEY,
    MEMORY_OAUTH_SCOPES,
    CursorClientConfigurator,
    default_cursor_config_path,
    managed_server_entry,
    resolve_transport,
)
from .mcp_probe import (
    REQUIRED_TOOL_NAMES,
    probe_generated_server,
    probe_installed_entry,
    remote_entry_not_probed,
)

__all__ = [
    "CURSOR_NATIVE_CLIENT_ID",
    "DEFAULT_TRANSPORT",
    "MANAGED_SERVER_KEY",
    "MEMORY_OAUTH_SCOPES",
    "REQUIRED_TOOL_NAMES",
    "ClientConfigAction",
    "ClientConfigReceipt",
    "ClientConfigStatus",
    "CursorClientConfigurator",
    "CursorConfigInspection",
    "ManagedServerEntry",
    "ManagedTransport",
    "ProbeReceipt",
    "ProbeStep",
    "default_cursor_config_path",
    "managed_server_entry",
    "probe_generated_server",
    "probe_installed_entry",
    "remote_entry_not_probed",
    "resolve_transport",
]
