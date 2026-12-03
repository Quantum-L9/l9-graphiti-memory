# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/runtime.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Composition root for CLI, MCP server, and workers."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from l9_graphite_memory.active.client import ActiveMemoryBinding
from l9_graphite_memory.adapters import (
    NullGraphIntelligence,
    build_active_memory,
    build_graph_intelligence,
    build_store,
)
from l9_graphite_memory.adapters.factory import build_projection_runtime
from l9_graphite_memory.authz import build_local_principal
from l9_graphite_memory.config import MemorySettings, load_settings
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    OperationStatus,
    ReadinessFamily,
    ReadinessReport,
)
from l9_graphite_memory.graph.algorithm_policy import AlgorithmMaturity, AlgorithmPolicy
from l9_graphite_memory.graph.ports import GraphIntelligencePort
from l9_graphite_memory.graph.service import GraphIntelligenceService, GraphServiceConfig
from l9_graphite_memory.group_resolver import GroupResolution, resolve_group
from l9_graphite_memory.observability import configure_logging
from l9_graphite_memory.ports import RecordStore
from l9_graphite_memory.projections.runtime import graph_projection_adapter
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.version import MEMORY_SCHEMA_VERSION, PACKAGE_VERSION

_log = logging.getLogger("l9.memory.runtime")

#: The capability families a full-capability deployment proves independently.
READINESS_FAMILIES: tuple[str, ...] = (
    "canonical",
    "projection",
    "graph",
    "active_store",
    "awareness_bus",
)

#: Probe steps each Redis-backed family must have completed to be healthy:
#: the commands the store and bus actually issue (ADR-097, deployment
#: contract item 6). A probe that ran fewer steps is not proof.
_ACTIVE_FAMILY_CAPABILITIES: dict[str, frozenset[str]] = {
    "active_store": frozenset({"ping", "scalar", "sorted_set"}),
    "awareness_bus": frozenset({"ping", "publish"}),
}


def _probe_proven(enabled: bool, probe: dict[str, object], family: str) -> bool:
    """Is one active-memory family healthy on its own positive evidence?

    Fails closed: the absence of an ``error`` key is not proof. The probe must
    explicitly report healthy connectivity, an authenticated credential and
    every capability step the family needs.
    """

    capabilities = probe.get("capabilities")
    return (
        enabled
        and probe.get("error") is None
        and probe.get("connectivity") == "healthy"
        and probe.get("authentication") == "authenticated"
        and isinstance(capabilities, list | tuple)
        and _ACTIVE_FAMILY_CAPABILITIES[family].issubset(capabilities)
    )


def _full_capability(families: list[ReadinessFamily], *, shared_store: bool) -> bool:
    """The strict verdict a full-capability shared-agent deployment must observe.

    Every family selected and healthy, over the shared PostgreSQL canonical
    store: a process-local SQLite ledger is a valid canonical family for
    ``ready`` but never qualifies the shared deployment (ADR-097).
    """

    return shared_store and all(family.selected and family.healthy for family in families)


def _disabled_active_memory() -> ActiveMemoryBinding:
    return build_active_memory(MemorySettings())


# Teardown tasks scheduled on a running loop. The loop holds tasks weakly, so
# without this strong reference a pending teardown can be garbage-collected.
_PENDING_TEARDOWNS: set[asyncio.Task[Any]] = set()


def _run_sync(coroutine: Coroutine[Any, Any, Any]) -> None:
    """Run adapter teardown from a synchronous close, inside or outside a loop.

    Inside a running loop the teardown is scheduled as a task that is kept
    strongly referenced until it completes; an exception it raises is logged.
    """

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coroutine)
        return
    task = loop.create_task(coroutine)
    _PENDING_TEARDOWNS.add(task)

    def _finished(done: asyncio.Task[Any]) -> None:
        _PENDING_TEARDOWNS.discard(done)
        if done.cancelled():
            return
        error = done.exception()
        if error is not None:
            _log.error("adapter teardown failed", exc_info=error)

    task.add_done_callback(_finished)


@dataclass
class MemoryRuntime:
    settings: MemorySettings
    service: MemoryService
    # Structural graph intelligence is a sibling of the projection adapter,
    # composed here and never reached around MemoryService authority (ADR-086).
    graph_intelligence: GraphIntelligencePort = field(default_factory=NullGraphIntelligence)
    graph_service: GraphIntelligenceService | None = None
    # Ephemeral multi-agent state (presence, leases, context, awareness) is
    # composed beside canonical memory and never inside it (ADR-065..068);
    # active-memory degradation never reaches a canonical read or write.
    active_memory: ActiveMemoryBinding = field(default_factory=_disabled_active_memory)

    async def readiness(self) -> ReadinessReport:
        """Report every capability family on its own evidence (ADR-097).

        Canonical, projection, graph, active store and awareness bus are
        probed independently. A family marked required that is absent or
        unproven fails the aggregate; an optional family only degrades it.
        """

        # Both store and graph probes are blocking I/O. Run them off the event
        # loop (F-004): on the loop, an unreachable optional graph backend's
        # bounded retry window froze every request on the server, so /readyz
        # and MCP calls went unanswered while Neo4j was down (v3.4.4
        # release-container carrier smoke).
        health = await asyncio.to_thread(self.service.health)
        families: list[ReadinessFamily] = []
        reasons: list[str] = []

        store_healthy = bool(health.store.get("healthy"))
        families.append(
            _family(
                "canonical",
                selected=True,
                required=True,
                healthy=store_healthy,
                detail={**health.store, "shared_store": self.settings.is_shared_store},
                reasons=reasons,
            )
        )

        # Only an active target is a retrievable projection. A shadow target
        # delivers but never feeds retrieval and never degrades health, so a
        # shadow-only projection must not read as a selected, healthy family.
        active_targets = self.service.projections.active_targets()
        projection_selected = bool(active_targets)
        projection_healthy = bool(health.projection.get("healthy", True))
        projection_detail = dict(health.projection)
        projection_detail["outbox_backlog"] = health.outbox_backlog
        # Each active target carries its own ``required`` flag (manifest
        # targets declare it; the legacy scalar target takes
        # ``settings.projection_required``). Only a required target that is
        # unproven keeps ``/readyz`` from reporting ready. An optional target
        # that is down degrades the family (healthy=false, backlog in the
        # detail) while events queue and search runs canonical-only (D3).
        required_identities = sorted(
            binding.identity for binding in active_targets if binding.required
        )
        verified = {
            str(target.get("target_identity")): bool(target.get("verified"))
            for target in health.projection.get("targets") or ()
            if isinstance(target, dict)
        }
        unproven_required = [
            identity for identity in required_identities if not verified.get(identity, False)
        ]
        projection_detail["required_targets"] = required_identities
        projection_detail["unproven_required_targets"] = unproven_required
        families.append(
            _family(
                "projection",
                selected=projection_selected,
                required=bool(required_identities),
                healthy=projection_selected and projection_healthy,
                detail=projection_detail,
                reasons=reasons,
                ready=not unproven_required,
            )
        )

        if self.graph_service is not None:
            graph = await asyncio.to_thread(self.graph_service.capability_report, refresh=True)
            graph_detail = graph.model_dump(mode="json")
            graph_selected = bool(graph.backend.get("enabled"))
            graph_healthy = graph_selected and bool(graph.backend.get("healthy"))
            families.append(
                _family(
                    "graph",
                    selected=graph_selected,
                    required=self.settings.graph_intelligence_required,
                    healthy=graph_healthy,
                    detail=graph_detail,
                    reasons=reasons,
                    ready=graph.ready,
                )
            )
        else:
            families.append(
                _family(
                    "graph",
                    selected=False,
                    required=self.settings.graph_intelligence_required,
                    healthy=False,
                    detail={"enabled": False},
                    reasons=reasons,
                )
            )

        active = await self.active_memory.health()
        families.append(
            _family(
                "active_store",
                selected=active.enabled,
                required=self.active_memory.required,
                healthy=_probe_proven(active.enabled, active.store, "active_store"),
                detail={**active.deployment, **active.store},
                reasons=reasons,
            )
        )
        families.append(
            _family(
                "awareness_bus",
                selected=active.enabled,
                required=self.active_memory.required,
                healthy=_probe_proven(active.enabled, active.bus, "awareness_bus"),
                detail={**active.deployment, **active.bus},
                reasons=reasons,
            )
        )

        ready = all(family.ready for family in families)
        if not ready:
            status = OperationStatus.FAILED
        elif any(family.selected and not family.healthy for family in families):
            status = OperationStatus.PARTIAL
        else:
            status = OperationStatus.COMPLETE
        return ReadinessReport(
            status=status,
            ready=ready,
            full_capability=_full_capability(families, shared_store=self.settings.is_shared_store),
            package_version=PACKAGE_VERSION,
            schema_version=MEMORY_SCHEMA_VERSION,
            families=tuple(families),
            degraded_reasons=tuple(reasons),
            checked_at=self.service.clock.now(),
        )

    async def aclose(self) -> None:
        """Release every resource from inside a running event loop.

        The active-memory adapters are async; awaiting their teardown here is
        what makes the release deterministic for an async consumer. A
        synchronous caller uses :meth:`close`, which runs the same teardown on
        a fresh loop.
        """

        try:
            await self.active_memory.close()
        finally:
            try:
                self.graph_intelligence.close()
            finally:
                self.service.store.close()

    def close(self) -> None:
        """Synchronous release; from inside a running loop prefer :meth:`aclose`.

        When a loop is already running the active-memory teardown can only be
        scheduled on it, not awaited, so an async consumer that needs the
        Redis connections released before returning awaits :meth:`aclose`.
        """

        try:
            self.graph_intelligence.close()
        finally:
            try:
                _run_sync(self.active_memory.close())
            finally:
                self.service.store.close()


def _family(
    name: str,
    *,
    selected: bool,
    required: bool,
    healthy: bool,
    detail: dict[str, Any],
    reasons: list[str],
    ready: bool | None = None,
) -> ReadinessFamily:
    family_reasons: list[str] = []
    if required and not selected:
        family_reasons.append(f"{name} is required but not configured")
    elif selected and not healthy:
        family_reasons.append(f"{name} is unhealthy")
    if ready is None:
        ready = (selected and healthy) if required else True
    reasons.extend(family_reasons)
    return ReadinessFamily(
        name=name,
        selected=selected,
        required=required,
        healthy=healthy,
        ready=ready,
        detail=detail,
        reasons=tuple(family_reasons),
    )


def build_runtime(
    config_path: str | Path | None = None,
    *,
    secret_provider: Callable[[str], str] | None = None,
) -> MemoryRuntime:
    """Compose one process from settings.

    ``secret_provider`` is the consumer's ADR-066 callback for the
    ``active_redis_secret_reference`` credential source. The CLI and the MCP
    server compose without one, so that source is usable only by a consumer
    that composes the runtime itself (``python_sdk`` entry mode); selecting it
    on a surface without a provider fails startup with the resolver's reason.
    """

    settings = load_settings(config_path)
    configure_logging(settings.log_level, json_output=settings.json_logs)
    # build_store is the single initialization owner: it initializes the store
    # before the backend-transition guard reads it (ADR-077). The service is
    # not initialized a second time here; MemoryService.initialize() only
    # re-initializes the store, which would re-run every DDL statement,
    # including the outbox ALTERs a live worker contends with (A2-L1-06, F09;
    # ADR-072 amendment 2026-11-22).
    store = build_store(settings)
    graph_intelligence: GraphIntelligencePort | None = None
    active_memory: ActiveMemoryBinding | None = None
    # Everything after the store is acquired is covered: a failure anywhere in
    # composition releases what was already opened, never only the store and
    # never only on some steps (F10).
    try:
        # Legacy settings yield the one scalar adapter as a one-target runtime;
        # manifest settings yield every compiled target. Either way the service
        # receives the runtime, never a raw manifest (ADR-084).
        projections = build_projection_runtime(settings)
        graph_intelligence = build_graph_intelligence(settings)
        active_memory = build_active_memory(settings, secret_provider=secret_provider)
        service = MemoryService(store, projections)
        return MemoryRuntime(
            settings=settings,
            service=service,
            graph_intelligence=graph_intelligence,
            graph_service=build_graph_service(settings, service, graph_intelligence),
            active_memory=active_memory,
        )
    except BaseException:
        _release_partial_runtime(store, graph_intelligence, active_memory)
        raise


def _release_partial_runtime(
    store: RecordStore,
    graph_intelligence: GraphIntelligencePort | None,
    active_memory: ActiveMemoryBinding | None,
) -> None:
    """Close what a failed composition opened, in reverse order, every step.

    A teardown failure is logged and the next resource is still released; the
    composition error the caller re-raises is never replaced by a cleanup one.
    """

    steps: list[tuple[str, Callable[[], None]]] = []
    if active_memory is not None:
        binding = active_memory
        steps.append(("active memory", lambda: _run_sync(binding.close())))
    if graph_intelligence is not None:
        steps.append(("graph intelligence", graph_intelligence.close))
    steps.append(("canonical store", store.close))
    for label, close in steps:
        try:
            close()
        except Exception:  # noqa: BLE001 - release the remaining resources
            _log.warning("failed to release %s after a composition failure", label, exc_info=True)


def build_graph_service(
    settings: MemorySettings,
    service: MemoryService,
    port: GraphIntelligencePort,
) -> GraphIntelligenceService:
    """Compose graph intelligence over the same store and namespace policy (ADR-087)."""

    return GraphIntelligenceService(
        service.store,
        port,
        namespace_policy=service.namespace_policy,
        projection=graph_projection_adapter(service.projections),
        config=GraphServiceConfig(
            max_runtime_ms=settings.graph_query_timeout_ms,
            relationship_allowlist=settings.graph_relationship_allowlist,
            algorithm_policy=AlgorithmPolicy(
                maturity_ceiling=AlgorithmMaturity(settings.graph_algorithm_maturity_ceiling),
                link_prediction_enabled=settings.graph_link_prediction_enabled,
            ),
            required=settings.graph_intelligence_required,
        ),
    )


def _local_namespaces_configured(settings: MemorySettings) -> bool:
    """True when YAML/env supplied explicit local ACL claims (ADR-006)."""

    return any(
        (
            settings.local_read_namespaces,
            settings.local_write_namespaces,
            settings.local_promote_namespaces,
            settings.local_maintain_namespaces,
        )
    )


def local_principal_for_resolution(
    settings: MemorySettings,
    resolution: GroupResolution,
    *,
    include_workspace: bool = True,
) -> MemoryPrincipal:
    """Build the CLI/stdio principal for a resolved group.

    When ``local_*_namespaces`` are configured, those claims are the sole ACL
    source — caller-supplied ``--group-id`` / resolved group must still match
    the grant (ADR-006). Unconfigured local mode stays repository-scoped from
    the resolution only (no implicit administrator).
    """

    if _local_namespaces_configured(settings):
        principal = build_local_principal(
            settings,
            read_namespaces=settings.local_read_namespaces,
            write_namespaces=settings.local_write_namespaces,
            promote_namespaces=settings.local_promote_namespaces,
            maintain_namespaces=settings.local_maintain_namespaces,
        )
    elif not resolution.group_id:
        principal = build_local_principal(
            settings,
            read_namespaces=(),
            write_namespaces=(),
            promote_namespaces=(),
            maintain_namespaces=(),
        )
    else:
        read_values = [resolution.group_id]
        # Records the repository wrote under a former namespace stay readable;
        # they never become a write target.
        read_values.extend(
            legacy for legacy in resolution.legacy_group_ids if legacy not in read_values
        )
        if include_workspace and resolution.group_id != settings.workspace_namespace:
            read_values.append(settings.workspace_namespace)
        write_namespaces = () if resolution.readonly else (resolution.group_id,)
        principal = build_local_principal(
            settings,
            read_namespaces=tuple(read_values),
            write_namespaces=write_namespaces,
            promote_namespaces=write_namespaces,
            maintain_namespaces=write_namespaces,
        )
    return principal.model_copy(
        update={
            "is_admin": settings.local_is_admin,
            "is_global_admin": settings.local_is_global_admin,
        }
    )


def resolve_local_context(
    settings: MemorySettings,
    *,
    cwd: Path | None = None,
    explicit_group: str | None = None,
) -> tuple[GroupResolution, MemoryPrincipal]:
    resolution = resolve_group(cwd, explicit=explicit_group, settings=settings)
    return resolution, local_principal_for_resolution(settings, resolution)
