# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_projection_lifecycle_fidelity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-06

"""Projection lifecycle fidelity (SCU-2026-12-MEMORY M2).

Pin the observable progression a canonical record walks through the projection
derivation:

    commit -> delivery -> provider acceptance -> materialization -> retrievability

A provider reply that only *queued* a write (Graphiti ``add_memory`` answers
``Episode '<name>' queued for processing ...`` with no episode uuid) is provider
acceptance but not materialization: the copy is located by name and ``pending_ingest``
is set, so it is never reported as materialized until the provider lists the
episode. The suite also covers outbox settlement, ambiguous-outcome recovery,
supersession (retirement) versus verified erasure, and a projection outage during
which canonical Memory stays usable.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import GraphitiProjection, InMemoryRecordStore
from l9_graphite_memory.adapters.graphiti_projection import parse_episode_name_locator
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import (
    DeletionRequest,
    MemoryClass,
    MemoryPrincipal,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryWriteRequest,
    OperationStatus,
    OutboxStatus,
    Provenance,
)
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.outbox_worker import OutboxWorker

NAMESPACE = "repo-a"
TENANT = "tenant-a"

WRITER = MemoryPrincipal(
    principal_id="writer",
    tenant_id=TENANT,
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)
ADMIN = MemoryPrincipal(
    principal_id="admin",
    tenant_id=TENANT,
    read_namespaces=("*",),
    write_namespaces=("*",),
    promote_namespaces=("*",),
    maintain_namespaces=("*",),
    is_admin=True,
)

TOOLS = ["add_memory", "get_episodes", "delete_episode", "search_memory_facts", "search_nodes"]


class Clock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float = 3_600) -> None:
        self.current += timedelta(seconds=seconds)


class FakeGraphiti:
    """A controllable Graphiti MCP transport.

    ``queued=True`` models the official server: ``add_memory`` answers with the
    queued-success text and no uuid, and the episode becomes visible to
    ``get_episodes`` only once ingestion has run (``materialize``). ``queued=False``
    returns a provider-issued episode uuid immediately, so the write is already
    materialized.
    """

    name = "fake-graphiti"

    def __init__(self, *, queued: bool) -> None:
        self.queued = queued
        self.episodes: dict[str, dict[str, Any]] = {}
        self.visible: dict[str, dict[str, Any]] = {}
        self.deleted: list[str] = []
        self.write_error: BaseException | None = None
        self.search_error: BaseException | None = None

    def health(self) -> dict[str, Any]:
        return {"healthy": True}

    def list_tools(self) -> list[str]:
        return list(TOOLS)

    def write(self, body: str, group_id: str, kind: str = "observation", **kwargs: Any) -> Any:
        if self.write_error is not None:
            raise self.write_error
        name = str(kwargs["name"])
        uuid = str(uuid4())
        episode = {"uuid": uuid, "name": name, "group_id": group_id, "body": body}
        self.episodes[uuid] = episode
        if self.queued:
            # The provider accepted the write and will create the episode
            # asynchronously; it is not listed (materialized) yet.
            return {"message": f"Episode '{name}' queued for processing in group '{group_id}'"}
        self.visible[uuid] = episode
        return {"episode_uuid": uuid}

    def materialize(self) -> None:
        """Complete pending ingestion: every queued episode becomes listed."""

        self.visible.update(self.episodes)

    def held(self, record_id: UUID) -> list[str]:
        """Episodes currently listed for a canonical record (materialized copies)."""

        return [u for u, e in self.visible.items() if e["name"] == f"memory:{record_id}"]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = arguments or {}
        if name == "get_episodes":
            groups = set(arguments.get("group_ids", []))
            return {"episodes": [e for e in self.visible.values() if e["group_id"] in groups]}
        if name == "delete_episode":
            uuid = str(arguments["uuid"])
            self.visible.pop(uuid, None)
            self.episodes.pop(uuid, None)
            self.deleted.append(uuid)
            return {"message": "deleted"}
        if name in {"search_memory_facts", "search_nodes"}:
            if self.search_error is not None:
                raise self.search_error
            if name == "search_memory_facts":
                facts = [
                    {
                        "fact": str(e["body"])[:80],
                        "record_id": e["name"].removeprefix("memory:"),
                        "group_id": e["group_id"],
                    }
                    for e in self.visible.values()
                    if e["name"].startswith("memory:")
                ]
                return {"facts": facts}
            return {"nodes": []}
        raise KeyError(name)


class Stack:
    def __init__(self, transport: FakeGraphiti, *, max_attempts: int = 3) -> None:
        self.store = InMemoryRecordStore()
        self.transport = transport
        self.clock = Clock()
        projection = GraphitiProjection(transport)
        self.service = MemoryService(self.store, projection, clock=self.clock)
        self.service.initialize()
        self.worker = OutboxWorker(
            self.store,
            projection,
            MemorySettings(outbox_max_attempts=max_attempts),
            clock=self.clock,
            worker_id="m2-fidelity",
            service=self.service,
        )

    def write(self, *, principal: MemoryPrincipal = WRITER, **kwargs: Any) -> UUID:
        request = MemoryWriteRequest(
            namespace=kwargs.pop("namespace", NAMESPACE),
            content=kwargs.pop("content", "falcon migration plan"),
            provenance=kwargs.pop("provenance", Provenance(source="m2-fidelity")),
            **kwargs,
        )
        receipt = self.service.write(principal, request)
        assert receipt.record_id is not None
        return receipt.record_id

    def run(self) -> dict[str, int]:
        result = self.worker.run_once()
        self.clock.advance()
        return result

    def state(self, record_id: UUID) -> MemoryState:
        record = self.store.get_record(record_id)
        assert record is not None
        return record.state


def _record() -> MemoryRecord:
    return MemoryRecord(
        tenant_id=TENANT,
        namespace=NAMESPACE,
        memory_class=MemoryClass.OBSERVATION,
        content="falcon migration plan",
        provenance=Provenance(source="m2-fidelity"),
        normalized_digest="0" * 64,
        original_digest="0" * 64,
        idempotency_key=f"key-{uuid4()}",
        created_by=f"{TENANT}:writer",
    )


# --- provider acceptance: pending vs materialized ---------------------------


def test_queued_provider_response_is_pending_never_materialized() -> None:
    """``_settle_write`` turns a queued reply into a name locator, not a copy.

    The official queued-success message carries no episode uuid, so there is no
    provider-issued locator to report: ``pending_ingest`` is set and the copy is
    located by its canonical episode name. That is not materialization.
    """

    transport = FakeGraphiti(queued=True)
    adapter = GraphitiProjection(transport)
    result = adapter.project(_record())

    assert result["pending_ingest"] is True
    # A name locator, not a provider uuid: nothing about it claims the episode
    # actually exists in the graph yet.
    assert parse_episode_name_locator(str(result["locator"])) is not None
    try:
        UUID(str(result["locator"]))
    except ValueError:
        pass
    else:
        raise AssertionError("a pending locator must not be a provider-issued uuid")


def test_real_locator_is_materialized_not_pending() -> None:
    """A provider-issued episode uuid is materialization, not a queued copy."""

    transport = FakeGraphiti(queued=False)
    adapter = GraphitiProjection(transport)
    result = adapter.project(_record())

    assert result["pending_ingest"] is False
    locator = str(result["locator"])
    assert parse_episode_name_locator(locator) is None
    UUID(locator)  # the provider's own uuid


def test_error_beside_a_locator_is_refused_not_materialized() -> None:
    """An error carrying a locator is not provider acceptance (F-001)."""

    class _Erroneous(FakeGraphiti):
        def write(
            self, body: str, group_id: str, kind: str = "observation", **kwargs: Any
        ) -> Any:
            return {"locator": "episode-1", "error": "graph unavailable"}

    adapter = GraphitiProjection(_Erroneous(queued=False))
    with pytest.raises(ProjectionError):
        adapter.project(_record())


# --- the observable progression ---------------------------------------------


def test_commit_delivery_acceptance_materialization_retrievability() -> None:
    """A record walks commit -> delivery -> acceptance -> materialization -> retrieval."""

    stack = Stack(FakeGraphiti(queued=False))
    record_id = stack.write()

    # commit: the canonical record and its project intent committed together.
    assert stack.state(record_id) is MemoryState.ACTIVE
    assert stack.store.outbox_backlog() == 1

    # delivery + acceptance: the worker settles the intent, the provider
    # accepted a real locator, and the link records that acceptance.
    result = stack.run()
    assert result["delivered"] == 1
    assert stack.store.outbox_backlog() == 0
    link = stack.store.get_projection_link(record_id, "graphiti")
    assert link is not None
    assert link.metadata["transport_result"]["pending_ingest"] is False
    assert parse_episode_name_locator(link.locator) is None

    # materialization + retrievability: the provider lists the episode and it
    # surfaces through the projection strategy.
    assert stack.transport.held(record_id) != []
    adapter = GraphitiProjection(stack.transport)
    assert record_id in adapter.confirmed_records(TENANT, NAMESPACE)
    receipt = stack.service.search(
        WRITER,
        MemorySearchRequest(query="find the falcon plan", namespaces=(NAMESPACE,)),
    )
    assert receipt.status is OperationStatus.COMPLETE
    hits = {hit.record.record_id: hit for hit in receipt.hits}
    assert record_id in hits
    assert "projection" in hits[record_id].matched_by
    assert hits[record_id].factors.projection > 0


def test_queued_response_is_never_reported_materialized_in_lifecycle() -> None:
    """A queued projection is accepted but not materialized until listed."""

    stack = Stack(FakeGraphiti(queued=True))
    record_id = stack.write()
    stack.run()

    link = stack.store.get_projection_link(record_id, "graphiti")
    assert link is not None
    assert link.metadata["transport_result"]["pending_ingest"] is True
    assert parse_episode_name_locator(link.locator) is not None

    # Not listed yet: the queued copy is not materialized and not retrievable.
    adapter = GraphitiProjection(stack.transport)
    assert stack.transport.held(record_id) == []
    assert record_id not in adapter.confirmed_records(TENANT, NAMESPACE)

    # Once ingestion completes, the same link's name locator resolves.
    stack.transport.materialize()
    assert stack.transport.held(record_id) != []
    assert record_id in adapter.confirmed_records(TENANT, NAMESPACE)


# --- outbox settlement and ambiguous-outcome recovery ------------------------


def test_failed_delivery_retries_then_settles() -> None:
    """A provider failure leaves the intent retryable, then it settles."""

    stack = Stack(FakeGraphiti(queued=False))
    record_id = stack.write()
    stack.transport.write_error = ProjectionError("graph unavailable")

    first = stack.run()
    assert first["retried"] == 1
    assert first["delivered"] == 0
    assert stack.store.outbox_backlog() == 1
    assert stack.store.get_projection_link(record_id, "graphiti") is None

    stack.transport.write_error = None
    second = stack.run()
    assert second["delivered"] == 1
    assert stack.store.outbox_backlog() == 0
    assert stack.store.get_projection_link(record_id, "graphiti") is not None


def test_ambiguous_outcome_is_recovered_after_lease_expiry() -> None:
    """A worker that dies mid-delivery is recovered by the next claimer."""

    stack = Stack(FakeGraphiti(queued=False))
    record_id = stack.write()

    now = stack.clock.now()
    claimed = stack.store.claim_outbox(limit=1, now=now, lease_seconds=60, lease_owner="worker-a")
    assert len(claimed) == 1
    assert claimed[0].status is OutboxStatus.PROCESSING

    # worker-a crashed before settling; its lease lapses and the event is
    # recovered and delivered by a different worker.
    stack.clock.advance(61)
    result = stack.worker.run_once()
    assert result["delivered"] == 1
    assert stack.store.outbox_backlog() == 0
    assert stack.store.get_projection_link(record_id, "graphiti") is not None


# --- supersession (retirement) versus verified erasure ----------------------


def test_supersession_retires_and_verified_erasure_deletes() -> None:
    """Retirement preserves canonical truth; erasure destroys it under a receipt."""

    stack = Stack(FakeGraphiti(queued=False))
    original = stack.write(content="falcon migration plan v1")
    stack.run()
    assert stack.store.get_projection_link(original, "graphiti") is not None

    # Supersession retires the superseded projection, not erases it.
    successor = stack.write(
        principal=ADMIN,
        content="falcon migration plan v2",
        supersedes=(original,),
    )
    stack.run()

    superseded = stack.store.get_record(original)
    assert superseded is not None
    assert superseded.state is MemoryState.SUPERSEDED
    assert superseded.content == "falcon migration plan v1"
    assert stack.store.get_projection_link(original, "graphiti") is None
    assert stack.transport.held(original) == []

    # Verified erasure of the successor tombstones and completes through the
    # outbox once every projection copy is erased.
    stack.service.delete(
        ADMIN,
        DeletionRequest(
            record_id=successor,
            reason="subject request",
            verification_reference="ref-1",
        ),
    )
    assert stack.state(successor) is MemoryState.DELETION_PENDING
    stack.run()

    deleted = stack.store.get_record(successor)
    assert deleted is not None
    assert deleted.state is MemoryState.DELETED
    assert deleted.content.startswith("[deleted:")
    assert stack.store.get_projection_link(successor, "graphiti") is None
    assert stack.store.outbox_backlog() == 0


# --- outage: canonical Memory stays usable ----------------------------------


def test_projection_outage_leaves_canonical_memory_usable() -> None:
    """A down provider degrades retrieval but never the canonical control plane."""

    stack = Stack(FakeGraphiti(queued=False))
    record_id = stack.write()
    stack.run()

    # The provider goes down for both delivery and search.
    stack.transport.write_error = ProjectionError("graph unavailable")
    stack.transport.search_error = ProjectionError("graph unavailable")

    # A canonical write still commits while the provider is down.
    second = stack.write(content="quarantine policy draft")
    assert stack.store.get_record(second) is not None
    assert stack.state(second) is MemoryState.ACTIVE

    # The worker survives the outage: it retries, it never crashes.
    outcome = stack.run()
    assert outcome["retried"] >= 1
    assert outcome["dead"] == 0

    # Canonical search still serves the record; the projection strategy is
    # reported failed rather than faked as an empty success.
    receipt = stack.service.search(
        WRITER,
        MemorySearchRequest(query="find the falcon plan", namespaces=(NAMESPACE,)),
    )
    assert receipt.status is OperationStatus.PARTIAL
    assert record_id in {hit.record.record_id for hit in receipt.hits}
    assert "graphiti:semantic-search" in receipt.stores_failed

    # Recovery: once the provider returns, the queued intent settles.
    stack.transport.write_error = None
    stack.transport.search_error = None
    stack.run()
    assert stack.store.outbox_backlog() == 0
