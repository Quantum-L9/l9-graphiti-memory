"""Same-digest lookup behind the write-receipt hint (MEM-STATE-01 M-H2).

``find_by_digest`` is advisory: it names an existing active record with the
same normalized digest and never governs admission (ADR-071). Each store
answers it from ``idx_records_digest`` (or the in-memory equivalent).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.contracts.enums import WriteStatus
from l9_graphite_memory.services import MemoryService
from tests.conftest import STORE_BACKENDS, make_store


def _request(content: str, namespace: str = "repo-a", **extra) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=namespace,
        memory_class=MemoryClass.OBSERVATION,
        content=content,
        provenance=Provenance(source="test"),
        evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),),
        **extra,
    )


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_find_by_digest_returns_the_oldest_active_match(
    tmp_path: Path, principal, backend: str
) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    first = service.write(principal, _request("The same observed fact"))
    second = service.write(principal, _request("The same observed fact"))
    # Identical content under distinct operations is admitted twice (ADR-071).
    assert first.status is WriteStatus.ADMITTED and second.status is WriteStatus.ADMITTED
    assert first.record_id != second.record_id
    assert first.normalized_digest == second.normalized_digest
    tenant = service.get(principal, first.record_id).tenant_id

    found = store.find_by_digest(tenant, "repo-a", first.normalized_digest)
    assert found is not None and found.record_id == first.record_id

    assert store.find_by_digest(tenant, "repo-b", first.normalized_digest) is None
    assert store.find_by_digest("another-tenant", "repo-a", first.normalized_digest) is None
    assert store.find_by_digest(tenant, "repo-a", "0" * 64) is None
    store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_find_by_digest_ignores_records_that_are_not_active(
    tmp_path: Path, principal, admin_principal, backend: str
) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    now = datetime.now(timezone.utc)
    expired = service.write(
        principal,
        _request(
            "An expired observation",
            valid_from=now - timedelta(days=2),
            valid_to=now - timedelta(days=1),
        ),
    )
    tenant = service.get(principal, expired.record_id).tenant_id
    assert store.find_by_digest(tenant, "repo-a", expired.normalized_digest) is not None

    service.prune(admin_principal, "repo-a", apply=True)
    assert store.find_by_digest(tenant, "repo-a", expired.normalized_digest) is None
    store.close()


HINT = "same_digest_active_record:"


def _hints(receipt) -> list[str]:
    return [warning for warning in receipt.warnings if warning.startswith(HINT)]


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_write_receipt_names_the_same_digest_record(
    tmp_path: Path, principal, backend: str
) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    first = service.write(principal, _request("Hinted fact"))
    second = service.write(principal, _request("Hinted fact"))
    third = service.write(principal, _request("Hinted fact"))
    other = service.write(principal, _request("A different fact"))

    assert _hints(first) == [] and _hints(other) == []
    expected = (
        f"{HINT} record {first.record_id} in this namespace has the same normalized "
        "digest (advisory; admission unchanged)"
    )
    # The oldest active match is named, every time.
    assert _hints(second) == [expected]
    assert _hints(third) == [expected]
    assert {second.status, third.status} == {WriteStatus.ADMITTED}
    store.close()


@pytest.mark.parametrize("backend", STORE_BACKENDS)
def test_no_hint_for_a_writer_that_cannot_read_or_a_superseded_record(
    tmp_path: Path, principal, admin_principal, backend: str
) -> None:
    store = make_store(backend, tmp_path)
    service = MemoryService(store, NullProjection())
    service.initialize()
    first = service.write(principal, _request("Guarded fact"))

    write_only = MemoryPrincipal(
        principal_id="writer-only",
        tenant_id=principal.tenant_id,
        read_namespaces=(),
        write_namespaces=("repo-a",),
    )
    blind = service.write(write_only, _request("Guarded fact"))
    assert blind.status is WriteStatus.ADMITTED and _hints(blind) == []

    # Superseding needs more than plain write authority; the admin fixture has it.
    successor = service.write(
        admin_principal, _request("Guarded fact", supersedes=(first.record_id,))
    )
    assert successor.status is WriteStatus.SUPERSEDED
    assert all(str(first.record_id) not in hint for hint in _hints(successor))
    store.close()


def test_write_receipt_gained_no_field() -> None:
    """The hint is a warning string only (ADR-071 advisory); the model is unchanged."""

    from l9_graphite_memory.contracts.receipts import WriteReceipt

    assert set(WriteReceipt.model_fields) == {
        "receipt_id",
        "status",
        "record_id",
        "namespace",
        "schema_version",
        "normalized_digest",
        "original_digest",
        "idempotency_key",
        "idempotency_key_supplied",
        "admission",
        "authorization",
        "outbox_event_ids",
        "superseded_record_ids",
        "warnings",
        "created_at",
    }
