"""L1-002 / CTO-A1-02: an empty idempotency key is refused before persistence."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from l9_graphite_memory.contracts import MemoryWriteRequest, Provenance


def _request(**overrides: object) -> MemoryWriteRequest:
    fields: dict[str, object] = {
        "namespace": "repo-a",
        "content": "the empty key is not an operation identity",
        "provenance": Provenance(source="test"),
    }
    fields.update(overrides)
    return MemoryWriteRequest(**fields)  # type: ignore[arg-type]


def test_empty_idempotency_key_is_rejected_at_the_contract() -> None:
    with pytest.raises(ValidationError, match="idempotency_key"):
        _request(idempotency_key="")


def test_empty_idempotency_key_never_reaches_the_store(memory_service, principal) -> None:
    with pytest.raises(ValidationError):
        memory_service.write(principal, _request(idempotency_key=""))
    assert memory_service.store.list_records(principal.tenant_id, "repo-a") == []


@pytest.mark.parametrize("key", [None, "k", "k" * 300])
def test_absent_or_bounded_keys_still_validate(key: str | None) -> None:
    assert _request(idempotency_key=key).idempotency_key == key


def test_over_long_key_is_still_rejected() -> None:
    with pytest.raises(ValidationError):
        _request(idempotency_key="k" * 301)
