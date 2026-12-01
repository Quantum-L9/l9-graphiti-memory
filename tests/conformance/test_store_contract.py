# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/test_store_contract.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

from __future__ import annotations

from pathlib import Path

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    ProjectionLink,
    Provenance,
)
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_store_adapters_share_write_read_contract(tmp_path: Path, principal, backend: str) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    receipt = service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.SEMANTIC,
            content="Adapter conformance",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    assert service.get(principal, receipt.record_id).content == "Adapter conformance"
    assert store.health()["healthy"]
    store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_store_adapters_commit_archive_with_receipt(
    tmp_path: Path,
    principal,
    admin_principal,
    backend: str,
) -> None:
    from datetime import datetime, timedelta, timezone

    from l9_graphite_memory.contracts import MemoryState

    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    now = datetime.now(timezone.utc)
    write = service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            memory_class=MemoryClass.OBSERVATION,
            content="expired adapter record",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
            valid_from=now - timedelta(days=2),
            valid_to=now - timedelta(days=1),
        ),
    )
    archive = service.prune(admin_principal, "repo-a", apply=True)
    assert archive.archived_record_ids == (write.record_id,)
    assert service.get(admin_principal, write.record_id).state is MemoryState.ARCHIVED
    assert store.stats()["receipts"] == 2
    store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_store_adapters_commit_verified_deletion_with_receipt(
    tmp_path: Path,
    principal,
    admin_principal,
    backend: str,
) -> None:
    from l9_graphite_memory.contracts import (
        DeletionRequest,
        DeletionStatus,
        MemoryState,
    )

    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    write = service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a",
            content="delete me through canonical service",
            provenance=Provenance(source="test"),
            evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        ),
    )
    receipt = service.delete(
        admin_principal,
        DeletionRequest(
            record_id=write.record_id,
            reason="verified deletion conformance",
            verification_reference="test-ticket",
        ),
    )
    tombstone = service.get(admin_principal, write.record_id)

    assert receipt.status is DeletionStatus.COMPLETE
    assert tombstone is not None and tombstone.state is MemoryState.DELETED
    assert "delete me" not in tombstone.content
    store.close()


@pytest.mark.parametrize("store_kind", STORE_BACKENDS)
def test_projection_link_round_trip(store_kind: str, tmp_path) -> None:
    store = make_store(store_kind, tmp_path)
    store.initialize()
    try:
        # Projection links are constrained to canonical records, so create one
        # through the canonical service first.
        principal = MemoryPrincipal(
            principal_id="tester",
            tenant_id="tenant",
            read_namespaces=("repo-a",),
            write_namespaces=("repo-a",),
        )
        service = MemoryService(store, NullProjection())
        receipt = service.write(
            principal,
            MemoryWriteRequest(
                namespace="repo-a",
                content="projection link target",
                provenance=Provenance(source="test"),
            ),
        )
        assert receipt.record_id is not None
        record_id = receipt.record_id
        link = ProjectionLink(
            record_id=record_id,
            namespace="repo-a",
            projection_name="graphiti",
            locator="episode-1",
        )
        store.save_projection_link(link)
        assert store.get_projection_link(record_id, "graphiti") == link
        store.delete_projection_link(record_id, "graphiti")
        assert store.get_projection_link(record_id, "graphiti") is None
    finally:
        store.close()


# ---------------------------------------------------------------------------
# M-C1 read selectors: identical candidate windows on every store
# ---------------------------------------------------------------------------


class _SteppingClock:
    """Each read of the clock is one second later, so ``recorded_at`` is total."""

    def __init__(self) -> None:
        from datetime import datetime, timezone

        self.current = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    def now(self):
        from datetime import timedelta

        self.current += timedelta(seconds=1)
        return self.current


def _selector_scenario(backend: str, tmp_path: Path):
    """Five older records by agent-b, then twenty-five newer by agent-a.

    Returns the store, the service and each record's ``recorded_at`` keyed by
    its idempotency key, which is stable across stores (record ids are not).
    """

    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection(), clock=_SteppingClock())
    service.initialize()
    recorded: dict[str, object] = {}
    plan = [("agent-b", f"b-{index:02d}") for index in range(5)] + [
        ("agent-a", f"a-{index:02d}") for index in range(25)
    ]
    for agent, key in plan:
        writer = MemoryPrincipal(
            principal_id="tester",
            tenant_id="tenant-a",
            agent_id=agent,
            read_namespaces=("repo-a",),
            write_namespaces=("repo-a",),
        )
        receipt = service.write(
            writer,
            MemoryWriteRequest(
                namespace="repo-a",
                content=f"selector conformance record {key}",
                provenance=Provenance(source="test", source_agent_id=agent),
                idempotency_key=key,
            ),
        )
        recorded[key] = store.get_record(receipt.record_id).temporal.recorded_at
    return store, service, recorded


def _window_keys(store, **selectors):
    from datetime import datetime, timezone

    from l9_graphite_memory.contracts import MemorySearchRequest

    request = MemorySearchRequest(
        query="selector conformance",
        namespaces=("repo-a",),
        recorded_before=datetime(2100, 1, 1, tzinfo=timezone.utc),
        **selectors,
    )
    window = store.search_record_window("tenant-a", request, ("repo-a",))
    return [record.idempotency_key for record in window.records], window.truncated


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_author_selector_cuts_the_window_over_its_own_matches(tmp_path: Path, backend: str) -> None:
    """The window is cut after the author predicate: twenty-five newer records
    by another agent can never displace agent-b's five (window 20 at limit 1)."""

    store, _, _ = _selector_scenario(backend, tmp_path)
    try:
        keys, truncated = _window_keys(store, author="agent-b", limit=1)
        assert keys == [f"b-{index:02d}" for index in reversed(range(5))]
        assert truncated is False

        keys, truncated = _window_keys(store, author="agent-a", limit=1)
        assert keys == [f"a-{index:02d}" for index in reversed(range(5, 25))]
        assert truncated is True

        keys, truncated = _window_keys(store, author="nobody", limit=1)
        assert keys == []
        assert truncated is False
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_recorded_after_is_an_exclusive_bound_on_every_store(tmp_path: Path, backend: str) -> None:
    store, _, recorded = _selector_scenario(backend, tmp_path)
    try:
        # Exclusive: the record recorded exactly at the bound is not returned.
        keys, truncated = _window_keys(store, recorded_after=recorded["a-04"], limit=1)
        assert keys == [f"a-{index:02d}" for index in reversed(range(5, 25))]
        assert truncated is False

        keys, truncated = _window_keys(store, recorded_after=recorded["b-04"], limit=1)
        assert keys == [f"a-{index:02d}" for index in reversed(range(5, 25))]
        assert truncated is True

        keys, truncated = _window_keys(store, recorded_after=recorded["a-24"], limit=1)
        assert keys == []
        assert truncated is False
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_author_and_recorded_after_compose_on_every_store(tmp_path: Path, backend: str) -> None:
    store, _, recorded = _selector_scenario(backend, tmp_path)
    try:
        keys, truncated = _window_keys(
            store, author="agent-b", recorded_after=recorded["b-01"], limit=1
        )
        assert keys == ["b-04", "b-03", "b-02"]
        assert truncated is False

        keys, truncated = _window_keys(
            store, author="agent-b", recorded_after=recorded["b-04"], limit=1
        )
        assert keys == []
        assert truncated is False
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_idempotency_key_selector_is_exact_on_every_store(tmp_path: Path, backend: str) -> None:
    store, _, _ = _selector_scenario(backend, tmp_path)
    try:
        assert _window_keys(store, idempotency_key="b-02", limit=1) == (["b-02"], False)
        assert _window_keys(store, idempotency_key="b-0", limit=1) == ([], False)
        assert _window_keys(store, idempotency_key="b-02", author="agent-a", limit=1) == (
            [],
            False,
        )
    finally:
        store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_service_search_serves_selector_matches_past_newer_records(
    tmp_path: Path, backend: str
) -> None:
    """End to end: agent-b's five come back through search although the query
    text matches every record and agent-a's twenty-five are newer."""

    from l9_graphite_memory.contracts import MemorySearchRequest

    store, service, _ = _selector_scenario(backend, tmp_path)
    try:
        reader = MemoryPrincipal(
            principal_id="reader",
            tenant_id="tenant-a",
            read_namespaces=("repo-a",),
        )
        receipt = service.search(
            reader,
            MemorySearchRequest(
                query="selector conformance", namespaces=("repo-a",), author="agent-b", limit=5
            ),
        )
        assert sorted(hit.record.idempotency_key for hit in receipt.hits) == [
            f"b-{index:02d}" for index in range(5)
        ]
        assert receipt.author == "agent-b"
        assert receipt.candidate_window_truncated is False
    finally:
        store.close()
