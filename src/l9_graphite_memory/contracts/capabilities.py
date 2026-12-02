# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/contracts/capabilities.py
#   layer: contract
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-09-05

"""Control-plane capability receipt consumed by memory clients (ADR-082).

A consumer such as Cursor-Governance must not infer compatibility from the
presence of a tool or a subcommand. This receipt names the package, the
schema, the control-plane contract, and every lifecycle operation each
transport exposes, so a runtime binding can be proven exact before the first
lifecycle call is made.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from l9_graphite_memory.contracts.generated_data import SUPPORTED_CLASSES, VISIBILITY_TEMPLATES
from l9_graphite_memory.contracts.requests import SEARCH_SELECTOR_CANONICALIZATION
from l9_graphite_memory.version import (
    CONTROL_PLANE_CONTRACT_VERSION,
    HTTP_MCP_PROTOCOL_VERSIONS,
    MCP_PROTOCOL_VERSION,
    MEMORY_SCHEMA_VERSION,
    PACKAGE_VERSION,
    REMOTE_MCP_CONTRACT_VERSION,
)

#: Lifecycle operations every transport must expose. The CLI subcommand and the
#: MCP tool for one operation converge on the same MemoryService method.
LIFECYCLE_OPERATIONS: tuple[str, ...] = (
    "health",
    "capabilities",
    "hydrate",
    "search",
    "get",
    "ingest",
    "ingest_governed_candidate",
    "close",
    "conflicts",
    "phase_lock",
    "verify_phase_lock",
)

#: Operation name -> CLI subcommand. ``resolve`` is CLI-only: an MCP principal
#: already carries its authorized namespaces, so there is nothing to resolve.
#: ``list`` (M-C2) is offered by both transports but is deliberately not a
#: lifecycle operation: a newer client must not refuse an older server that
#: lacks it, and a client checks the receipt before calling it.
CLI_OPERATION_COMMANDS: dict[str, str] = {
    "resolve": "resolve",
    "health": "health",
    "capabilities": "capabilities",
    "hydrate": "hydrate",
    "search": "search",
    "list": "list",
    "export": "export",
    "get": "get",
    "ingest": "write",
    "ingest_governed_candidate": "ingest-governed-candidate",
    "close": "close",
    "conflicts": "conflicts",
    "phase_lock": "phase-lock",
    "verify_phase_lock": "verify-phase-lock",
}

#: Operation name -> canonical MCP tool.
#:
#: ``write_agent`` and ``write_governed`` are MCP-only, so they are reported
#: here but deliberately absent from :data:`LIFECYCLE_OPERATIONS`: they are the
#: model's two interactive write doors (ADR-0031), and the CLI's ``write`` is
#: the operator form of ``ingest`` rather than a twin of either. They were
#: previously missing from this map altogether, which made the receipt claim
#: less than the transport actually exposes — the one thing a consumer binds to
#: this receipt to avoid (ADR-082).
MCP_OPERATION_TOOLS: dict[str, str] = {
    "write_agent": "memory.write_agent",
    "write_governed": "memory.write_governed",
    "health": "memory.health",
    "capabilities": "memory.capabilities",
    "hydrate": "memory.hydrate",
    "search": "memory.search",
    "list": "memory.list",
    "export": "memory.export",
    "get": "memory.get",
    "ingest": "memory.ingest",
    "ingest_governed_candidate": "memory.ingest_governed_candidate",
    "close": "memory.close",
    "conflicts": "memory.conflicts",
    "phase_lock": "memory.phase_lock",
    "verify_phase_lock": "memory.verify_phase_lock",
    # Graph intelligence (ADR-090) is an MCP + SDK surface, like the two agent
    # write doors: reported here, deliberately not a CLI lifecycle operation.
    "graph.search": "memory.graph.search",
    "graph.semantic_search": "memory.graph.semantic_search",
    "graph.traverse": "memory.graph.traverse",
    "graph.path": "memory.graph.path",
    "graph.neighborhood": "memory.graph.neighborhood",
    "graph.structural_similarity": "memory.graph.structural_similarity",
    "graph.community": "memory.graph.community",
    "graph.centrality": "memory.graph.centrality",
    "graph.link_prediction": "memory.graph.link_prediction",
    "graph.structural_embedding": "memory.graph.structural_embedding",
    "graph.capabilities": "memory.graph.capabilities",
}

#: Exit codes of the integration-facing CLI commands. Zero is reserved for a
#: committed canonical outcome; a dry run is deliberately non-zero because no
#: canonical state was committed (INV-06: provider success is not write success).
CLI_EXIT_CODES: dict[str, int] = {
    "committed": 0,
    "error": 1,
    "failed_or_rejected": 2,
    "dry_run_not_committed": 3,
    "candidate_rejected": 7,
}


class TransportSurface(BaseModel):
    """One transport (CLI or MCP) and the operation names it exposes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    transport: str = Field(min_length=1)
    operations: dict[str, str] = Field(default_factory=dict)


class ControlPlaneCapabilities(BaseModel):
    """Machine-readable capability receipt for the memory control plane."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    package: str = "l9-graphite-memory"
    package_version: str = PACKAGE_VERSION
    schema_version: str = MEMORY_SCHEMA_VERSION
    contract_version: str = CONTROL_PLANE_CONTRACT_VERSION
    # The stdio MCP revision. The HTTP transport negotiates from its own set,
    # reported below with the remote contract it implements (ADR-098); both
    # fields are additive, so a consumer bound to the earlier receipt is
    # unaffected.
    mcp_protocol_version: str = MCP_PROTOCOL_VERSION
    http_mcp_protocol_versions: tuple[str, ...] = HTTP_MCP_PROTOCOL_VERSIONS
    remote_mcp_contract_version: str = REMOTE_MCP_CONTRACT_VERSION
    lifecycle_operations: tuple[str, ...] = LIFECYCLE_OPERATIONS
    transports: tuple[TransportSurface, ...] = ()
    exit_codes: dict[str, int] = Field(default_factory=lambda: dict(CLI_EXIT_CODES))
    generated_data_classes: tuple[str, ...] = ()
    candidate_visibilities: tuple[str, ...] = ()
    # The highest search-selector canonicalization this server applies
    # (M-0/M-C1), so a consumer can bind the selectors it relies on, not only
    # operation names. Each search is answered under the lowest one its
    # selectors need (D27). Additive: a client older than this field drops it.
    search_selector_canonicalization: str = SEARCH_SELECTOR_CANONICALIZATION

    def missing_operations(self) -> dict[str, tuple[str, ...]]:
        """Operations a transport declares but does not expose, by transport."""

        missing: dict[str, tuple[str, ...]] = {}
        for surface in self.transports:
            absent = tuple(
                operation
                for operation in self.lifecycle_operations
                if operation not in surface.operations
            )
            if absent:
                missing[surface.transport] = absent
        return missing


def build_capabilities(
    *,
    cli_commands: Iterable[str],
    mcp_tools: Iterable[str],
) -> ControlPlaneCapabilities:
    """Assemble the receipt from the live CLI and MCP inventories.

    Only operations whose command or tool is actually registered are
    reported, so the receipt cannot claim a surface the transport lacks.
    """

    commands = set(cli_commands)
    tools = set(mcp_tools)
    return ControlPlaneCapabilities(
        transports=(
            TransportSurface(
                transport="cli",
                operations={
                    operation: command
                    for operation, command in CLI_OPERATION_COMMANDS.items()
                    if command in commands
                },
            ),
            TransportSurface(
                transport="mcp",
                operations={
                    operation: tool
                    for operation, tool in MCP_OPERATION_TOOLS.items()
                    if tool in tools
                },
            ),
        ),
        generated_data_classes=tuple(sorted(SUPPORTED_CLASSES)),
        candidate_visibilities=tuple(sorted(VISIBILITY_TEMPLATES)),
    )


__all__ = [
    "CLI_EXIT_CODES",
    "CLI_OPERATION_COMMANDS",
    "LIFECYCLE_OPERATIONS",
    "MCP_OPERATION_TOOLS",
    "ControlPlaneCapabilities",
    "TransportSurface",
    "build_capabilities",
]
