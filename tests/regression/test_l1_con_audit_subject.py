"""L1-03: every field that stores ``audit_subject`` accepts the longest one.

``MemoryPrincipal`` allows 200-character tenant and principal ids, so
``audit_subject`` (``tenant:principal``) reaches 401 characters. A write by
such a principal used to fail at ``MemoryRecord.created_by`` (300).
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemoryStatusEvent,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.contracts.enums import MemoryState
from l9_graphite_memory.services import MemoryService

#: ``contracts.identity.AUDIT_SUBJECT_MAX_LENGTH``: 200 + 1 + 200.
AUDIT_SUBJECT_MAX_LENGTH = 401

# (tenant length, principal length) -> audit_subject length
SUBJECT_SHAPES = {300: (149, 150), 301: (150, 150), 401: (200, 200)}


def _principal(tenant_len: int, principal_len: int) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="p" * principal_len,
        tenant_id="t" * tenant_len,
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
        maintain_namespaces=("repo-a",),
    )


def test_bound_is_the_longest_subject_a_principal_produces() -> None:
    from l9_graphite_memory.contracts import identity as limits

    assert limits.AUDIT_SUBJECT_MAX_LENGTH == AUDIT_SUBJECT_MAX_LENGTH
    assert len(_principal(200, 200).audit_subject) == AUDIT_SUBJECT_MAX_LENGTH


@pytest.mark.parametrize("length", sorted(SUBJECT_SHAPES))
def test_write_by_long_principal_round_trips_created_by(tmp_path: Path, length: int) -> None:
    principal = _principal(*SUBJECT_SHAPES[length])
    assert len(principal.audit_subject) == length
    store = SQLiteRecordStore(tmp_path / "memory.sqlite3")
    service = MemoryService(store, NullProjection())
    service.initialize()

    receipt = service.write(
        principal,
        MemoryWriteRequest(
            namespace="repo-a", content="long subject", provenance=Provenance(source="test")
        ),
    )

    assert receipt.record_id is not None
    reloaded = SQLiteRecordStore(tmp_path / "memory.sqlite3").get_record(receipt.record_id)
    assert reloaded is not None
    # Neither truncated nor collided: the stored subject is the principal's own.
    assert reloaded.created_by == principal.audit_subject


@pytest.mark.parametrize("length", sorted(SUBJECT_SHAPES))
def test_status_event_actor_round_trips(length: int) -> None:
    principal = _principal(*SUBJECT_SHAPES[length])
    event = MemoryStatusEvent(
        record_id=uuid4(),
        previous_state=MemoryState.ACTIVE,
        new_state=MemoryState.SUPERSEDED,
        reason="superseded",
        actor=principal.audit_subject,
    )
    assert MemoryStatusEvent.model_validate_json(event.model_dump_json()).actor == (
        principal.audit_subject
    )


def test_actor_beyond_any_producible_subject_is_still_rejected() -> None:
    with pytest.raises(ValidationError):
        MemoryStatusEvent(
            record_id=uuid4(),
            new_state=MemoryState.ARCHIVED,
            reason="x",
            actor="a" * (AUDIT_SUBJECT_MAX_LENGTH + 1),
        )
