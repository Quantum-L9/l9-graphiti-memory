"""L1-03 follow-on (CON-2): receipts and maintenance runs store the longest audit subject.

``MemoryPrincipal.audit_subject`` reaches 401 characters (200 + ``:`` + 200).
``LifecycleTransitionReceipt``, ``ConflictLinkReceipt`` and
``MaintenanceRunReceipt`` used to cap ``actor`` at 400, so a lifecycle
transition, conflict link or maintenance run by such a principal raised a
``ValidationError`` after the principal had been authorized.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

from l9_graphite_memory.contracts import (
    AuthorizationAction,
    AuthorizationReceipt,
    MaintenanceRunReceipt,
    MemoryPrincipal,
    MemoryStatusEvent,
)
from l9_graphite_memory.contracts.enums import MemoryState
from l9_graphite_memory.contracts.receipts import ConflictLinkReceipt, LifecycleTransitionReceipt

#: ``contracts.identity.AUDIT_SUBJECT_MAX_LENGTH``: 200 + 1 + 200.
AUDIT_SUBJECT_MAX_LENGTH = 401


def _longest_subject() -> str:
    principal = MemoryPrincipal(principal_id="p" * 200, tenant_id="t" * 200)
    subject = principal.audit_subject
    assert len(subject) == AUDIT_SUBJECT_MAX_LENGTH
    return subject


def _authorization() -> AuthorizationReceipt:
    return AuthorizationReceipt(
        principal_id="p",
        action=AuthorizationAction.MAINTAIN,
        namespace="repo-a",
        allowed=True,
        reasons=("test",),
    )


def _lifecycle(actor: str) -> BaseModel:
    return LifecycleTransitionReceipt(
        namespace="repo-a",
        transitions=(),
        authorization=_authorization(),
        reason="r",
        actor=actor,
    )


def _conflict_link(actor: str) -> BaseModel:
    return ConflictLinkReceipt(
        namespace="repo-a",
        links=(),
        authorization=_authorization(),
        reason="r",
        actor=actor,
    )


def _maintenance_run(actor: str) -> BaseModel:
    return MaintenanceRunReceipt(
        tenant_id="t",
        namespace="repo-a",
        watermark=datetime(2026, 11, 23, tzinfo=timezone.utc),
        authorization=_authorization(),
        actor=actor,
        reason="r",
    )


def _status_event(actor: str) -> BaseModel:
    return MemoryStatusEvent(
        record_id=uuid4(),
        previous_state=MemoryState.ACTIVE,
        new_state=MemoryState.ARCHIVED,
        reason="r",
        actor=actor,
    )


BUILDERS: dict[str, Any] = {
    "lifecycle_transition_receipt": _lifecycle,
    "conflict_link_receipt": _conflict_link,
    "maintenance_run_receipt": _maintenance_run,
    "status_event": _status_event,
}


def test_shared_constant_is_the_longest_subject() -> None:
    from l9_graphite_memory.contracts import identity

    assert identity.AUDIT_SUBJECT_MAX_LENGTH == AUDIT_SUBJECT_MAX_LENGTH
    assert len(_longest_subject()) == AUDIT_SUBJECT_MAX_LENGTH


@pytest.mark.parametrize("kind", sorted(BUILDERS))
def test_longest_audit_subject_round_trips(kind: str) -> None:
    subject = _longest_subject()
    model = BUILDERS[kind](subject)
    reloaded = type(model).model_validate_json(model.model_dump_json())
    assert reloaded == model
    assert reloaded.actor == subject  # type: ignore[attr-defined]


@pytest.mark.parametrize("kind", sorted(BUILDERS))
def test_actor_beyond_any_producible_subject_is_rejected(kind: str) -> None:
    with pytest.raises(ValidationError):
        BUILDERS[kind]("a" * (AUDIT_SUBJECT_MAX_LENGTH + 1))
