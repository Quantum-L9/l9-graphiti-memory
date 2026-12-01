# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/client_config/contracts.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-07-27

"""Evidence-bearing contracts for client instantiation operations."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from l9_graphite_memory.contracts.temporal import utc_now
from l9_graphite_memory.version import CLIENT_CONFIG_POLICY_VERSION

_SHA256 = r"^[a-f0-9]{64}$"


class ClientConfigAction(str, Enum):
    INSPECT = "inspect"
    INSTALL = "install"
    VERIFY = "verify"
    STATUS = "status"
    UNINSTALL = "uninstall"


class ClientConfigStatus(str, Enum):
    COMPLETE = "complete"
    UNCHANGED = "unchanged"
    DRY_RUN = "dry_run"
    BLOCKED = "blocked"
    FAILED = "failed"


class ManagedTransport(str, Enum):
    """Transport of the managed entry. ``http`` is the hosted door (ADR-100)."""

    STDIO = "stdio"
    HTTP = "http"


class ManagedServerEntry(BaseModel):
    """The exact managed MCP server entry the configurator owns.

    A ``stdio`` entry is an argv (``command`` + ``args``). An ``http`` entry is
    a native Streamable HTTP client: ``url`` plus Cursor's static OAuth
    ``auth`` object naming a *public* PKCE client id and its scopes. Neither
    shape can carry an ``env`` block, ``headers``, a bearer or a client secret:
    the model has no field for them and :meth:`as_config` cannot emit them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    transport: ManagedTransport = ManagedTransport.STDIO
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    client_id: str | None = None
    scopes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _shape_matches_transport(self) -> ManagedServerEntry:
        if self.transport is ManagedTransport.STDIO:
            if not self.command or not self.command.strip():
                raise ValueError("a stdio entry requires a command")
            if self.url or self.client_id or self.scopes:
                raise ValueError("a stdio entry carries no url, client id or scopes")
            return self
        if self.command or self.args:
            raise ValueError("an http entry carries no command or args")
        url = self.url or ""
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("an http entry requires an https url")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("an http entry url carries no userinfo, query or fragment")
        if not self.client_id or not self.client_id.strip():
            raise ValueError("an http entry requires a public OAuth client id")
        if not self.scopes or any(not scope.strip() for scope in self.scopes):
            raise ValueError("an http entry requires its OAuth scopes")
        return self

    @property
    def argv(self) -> tuple[str, ...]:
        """Launch argv for a stdio entry; empty for a remote entry."""
        if self.transport is ManagedTransport.STDIO and self.command:
            return (self.command, *self.args)
        return ()

    def as_config(self) -> dict[str, object]:
        if self.transport is ManagedTransport.HTTP:
            # Cursor static OAuth for a remote server (cursor.com/docs/mcp):
            # ``url`` plus ``auth.CLIENT_ID`` / ``auth.scopes``. A public PKCE
            # client has no CLIENT_SECRET, so the field is never written.
            return {
                "type": "http",
                "url": self.url,
                "auth": {"CLIENT_ID": self.client_id, "scopes": list(self.scopes)},
            }
        return {"command": self.command, "args": list(self.args)}


class CursorConfigInspection(BaseModel):
    """Read-only report of the target config file state."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    inspection_id: UUID = Field(default_factory=uuid4)
    path: str
    exists: bool
    is_regular_file: bool = False
    is_symlink: bool = False
    parent_is_symlink: bool = False
    parseable: bool = False
    root_is_object: bool = False
    servers_is_object: bool = False
    managed_entry_present: bool = False
    managed_entry_current: bool = False
    managed_entry_has_env: bool = False
    #: The managed entry carries ``headers`` or a secret ``auth`` field
    #: (``CLIENT_SECRET``, a token). Both are forbidden in the managed entry.
    managed_entry_has_credential: bool = False
    #: Transport of the entry currently on disk, when one is present and its
    #: shape is recognizable; ``None`` otherwise.
    managed_entry_transport: ManagedTransport | None = None
    unmanaged_server_keys: tuple[str, ...] = ()
    unknown_top_level_keys: tuple[str, ...] = ()
    config_sha256: str | None = Field(default=None, pattern=_SHA256)
    blockers: tuple[str, ...] = ()
    policy_version: str = CLIENT_CONFIG_POLICY_VERSION
    inspected_at: datetime = Field(default_factory=utc_now)


class ClientConfigReceipt(BaseModel):
    """Durable receipt for every install, uninstall, or status operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    action: ClientConfigAction
    status: ClientConfigStatus
    path: str
    changed: bool = False
    managed_entry_present: bool = False
    #: Transport of the entry this operation targets.
    transport: ManagedTransport = ManagedTransport.STDIO
    #: Launch argv of a stdio entry; empty for an http entry.
    command_argv: tuple[str, ...] = ()
    #: Resource URL of an http entry; never carries credentials.
    server_url: str | None = None
    pre_sha256: str | None = Field(default=None, pattern=_SHA256)
    post_sha256: str | None = Field(default=None, pattern=_SHA256)
    backup_path: str | None = None
    backup_sha256: str | None = Field(default=None, pattern=_SHA256)
    preserved_server_keys: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    policy_version: str = CLIENT_CONFIG_POLICY_VERSION
    created_at: datetime = Field(default_factory=utc_now)


class ProbeStep(BaseModel):
    """One observed request/response exchange during a live probe."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str
    ok: bool
    detail: str = ""


class ProbeReceipt(BaseModel):
    """Proof-of-instantiation evidence from the generated server command."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    receipt_id: UUID = Field(default_factory=uuid4)
    status: ClientConfigStatus
    command_argv: tuple[str, ...]
    #: ``generated`` when the probe launched the entry the configurator would
    #: write; ``installed`` when it launched the entry read back from a real
    #: config file, in which case ``config_path`` names that file. Only the
    #: latter proves that what is on disk actually instantiates.
    argv_source: str = "generated"
    config_path: str | None = None
    protocol_version: str | None = None
    server_name: str | None = None
    server_version: str | None = None
    tool_count: int = Field(default=0, ge=0)
    required_tools_present: bool = False
    missing_tools: tuple[str, ...] = ()
    health_status: str | None = None
    steps: tuple[ProbeStep, ...] = ()
    stderr_excerpt: str = ""
    timed_out: bool = False
    exit_code: int | None = None
    reasons: tuple[str, ...] = ()
    policy_version: str = CLIENT_CONFIG_POLICY_VERSION
    created_at: datetime = Field(default_factory=utc_now)
