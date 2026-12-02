# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_export_bundle.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""MEM-STATE-01 M-F: governed export bundles (ADR-053 checkpoint integrity).

The export is a read of a selection as of a transaction time, sealed with the
checkpoint envelope. These tests pin the selection rules (as-of states,
deletion wins over as-of, consent-bound exclusion, recorded-after exclusion),
the digest binding (an edited bundle fails verification), the signed variant,
and the ceiling that refuses rather than truncates.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection
from l9_graphite_memory.contracts import (
    ConsentGrant,
    DeletionRequest,
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.errors import AuthorizationError
from l9_graphite_memory.export_bundle import (
    ExportLimitExceeded,
    ExportRequest,
    build_export_bundle,
    verify_export_bundle,
)
from l9_graphite_memory.services import MemoryService

ADMIN = MemoryPrincipal(
    principal_id="exporter",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
    maintain_namespaces=("repo-a",),
    roles=("admin",),
    is_admin=True,
)
READER = MemoryPrincipal(
    principal_id="reader",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
)
OTHER_TENANT = MemoryPrincipal(
    principal_id="outsider",
    tenant_id="tenant-b",
    read_namespaces=("repo-a",),
)
EVIDENCE = (EvidenceRef(kind=EvidenceKind.EXPLICIT, description="test"),)


def _service() -> MemoryService:
    service = MemoryService(InMemoryRecordStore(), NullProjection())
    service.initialize()
    return service


def _write(service: MemoryService, content: str, **kwargs: object):
    request = MemoryWriteRequest(
        namespace="repo-a",
        memory_class=kwargs.pop("memory_class", MemoryClass.SEMANTIC),
        content=content,
        provenance=Provenance(source="test"),
        evidence=EVIDENCE,
        **kwargs,
    )
    receipt = service.write(ADMIN, request)
    assert receipt.record_id is not None
    return receipt.record_id


def test_bundle_selects_authorized_records_and_verifies() -> None:
    service = _service()
    first = _write(service, "first record", tags=("even",))
    second = _write(service, "second record")
    bundle = service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    assert bundle.record_count == 2
    assert {record.record_id for record in bundle.records} == {first, second}
    assert all(record.state_at_as_of.value == "active" for record in bundle.records)
    assert verify_export_bundle(bundle)


def test_editing_a_record_breaks_the_digest() -> None:
    service = _service()
    _write(service, "first record")
    bundle = service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    tampered_record = bundle.records[0].model_copy(update={"content": "edited"})
    tampered = bundle.model_copy(update={"records": (tampered_record,)})
    assert not verify_export_bundle(tampered)


def test_editing_the_selection_breaks_the_digest() -> None:
    service = _service()
    _write(service, "first record")
    bundle = service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    tampered = bundle.model_copy(update={"namespaces": ("repo-a", "repo-b")})
    assert not verify_export_bundle(tampered)


def test_signed_bundle_requires_its_key() -> None:
    service = _service()
    _write(service, "first record")
    bundle = service.export_bundle(
        READER, ExportRequest(namespaces=("repo-a",)), signing_key=b"operator-key"
    )
    assert bundle.checkpoint.signature is not None
    assert verify_export_bundle(bundle, signing_key=b"operator-key")
    assert not verify_export_bundle(bundle, signing_key=b"other-key")
    assert not verify_export_bundle(bundle)


def test_deletion_wins_over_as_of() -> None:
    service = _service()
    record_id = _write(service, "to be deleted")
    before = datetime.now(timezone.utc)
    service.delete(
        ADMIN,
        DeletionRequest(
            record_id=record_id,
            reason="subject request",
            verification_reference="ticket-1",
        ),
    )
    current = service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    assert current.record_count == 0
    assert current.exclusions.deleted == 1
    # The record was live before deletion, but verified deletion redacted its
    # canonical content; no as-of export reconstructs a tombstone.
    past = service.export_bundle(
        READER, ExportRequest(namespaces=("repo-a",), as_of=before)
    )
    assert past.record_count == 0
    assert past.exclusions.deleted == 1


def test_records_recorded_after_as_of_are_excluded() -> None:
    service = _service()
    _write(service, "too new")
    past = datetime.now(timezone.utc) - timedelta(days=1)
    bundle = service.export_bundle(
        READER, ExportRequest(namespaces=("repo-a",), as_of=past)
    )
    assert bundle.record_count == 0
    assert bundle.exclusions.recorded_after == 1


def test_consent_bound_records_are_excluded_and_counted() -> None:
    service = _service()
    consent = ConsentGrant(
        subject_id="subject-1",
        namespace="repo-a",
        purpose="operator preference",
        evidence=EvidenceRef(kind=EvidenceKind.GOVERNANCE_APPROVAL, description="consent"),
    )
    _write(service, "private preference", memory_class=MemoryClass.PREFERENCE, consent=consent)
    _write(service, "ordinary fact")
    bundle = service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    assert bundle.record_count == 1
    assert bundle.exclusions.consent_bound == 1


def test_selection_filters_by_class_and_tag() -> None:
    service = _service()
    _write(service, "tagged", tags=("keep",))
    _write(service, "untagged")
    _write(service, "other class", memory_class=MemoryClass.PROCEDURAL)
    by_tag = service.export_bundle(
        READER, ExportRequest(namespaces=("repo-a",), tags=("keep",))
    )
    assert [record.content for record in by_tag.records] == ["tagged"]
    by_class = service.export_bundle(
        READER,
        ExportRequest(namespaces=("repo-a",), memory_classes=(MemoryClass.PROCEDURAL,)),
    )
    assert [record.content for record in by_class.records] == ["other class"]


def test_ceiling_refuses_instead_of_truncating() -> None:
    service = _service()
    _write(service, "one")
    _write(service, "two")
    with pytest.raises(ExportLimitExceeded):
        service.export_bundle(
            READER, ExportRequest(namespaces=("repo-a",), max_records=1)
        )


def test_namespace_grant_is_required() -> None:
    service = _service()
    _write(service, "secret")
    with pytest.raises(AuthorizationError):
        service.export_bundle(READER, ExportRequest(namespaces=("repo-b",)))


def test_other_tenant_never_sees_the_records() -> None:
    service = _service()
    _write(service, "tenant a record")
    bundle = build_export_bundle(
        service.store,
        service.namespace_policy,
        OTHER_TENANT,
        ExportRequest(namespaces=("repo-a",)),
    )
    assert bundle.record_count == 0
    assert bundle.tenant_id == "tenant-b"


def test_export_is_pure_read() -> None:
    service = _service()
    record_id = _write(service, "stable")
    before = service.get(ADMIN, record_id)
    service.export_bundle(READER, ExportRequest(namespaces=("repo-a",)))
    after = service.get(ADMIN, record_id)
    assert before == after
