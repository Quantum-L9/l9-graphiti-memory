"""Correction records at admission (MEM-STATE-01 M-E, R3 = AUTHORITY).

A correction is a write whose ``references`` name the corrected record and that
carries ``corrects:<record_id>``. It needs only WRITE and retires nothing. A
malformed correction is refused before anything is stored. Runs on every store
backend in ``STORE_BACKENDS``.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import NullProjection
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryClass,
    MemoryPrincipal,
    MemoryState,
    MemoryWriteRequest,
    Provenance,
    WriteStatus,
)
from l9_graphite_memory.errors import AdmissionError
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import (
    CORRECTS_TAG_PREFIX,
    corrected_record_ids,
    corrects_tag,
    pending_corrections,
    validate_correction,
)
from tests.conftest import STORE_BACKENDS, make_store


@pytest.fixture(params=STORE_BACKENDS)
def store(request, tmp_path):
    store = make_store(request.param, tmp_path)
    store.initialize()
    yield store
    store.close()


@pytest.fixture
def service(store) -> MemoryService:
    return MemoryService(store, NullProjection())


def _writer(namespaces: tuple[str, ...] = ("repo-a",)) -> MemoryPrincipal:
    return MemoryPrincipal(
        principal_id="writer",
        tenant_id="tenant-a",
        read_namespaces=namespaces,
        write_namespaces=namespaces,
    )


def _request(content: str, **kwargs: Any) -> MemoryWriteRequest:
    return MemoryWriteRequest(
        namespace=kwargs.pop("namespace", "repo-a"),
        memory_class=kwargs.pop("memory_class", MemoryClass.DECISION),
        content=content,
        provenance=Provenance(
            source="correction-test",
            source_id="case",
            extraction_method="correction-test/v1",
        ),
        evidence=(
            EvidenceRef(
                kind=EvidenceKind.OBSERVATION,
                description="observed in the correction suite",
                source_id="case",
            ),
        ),
        **kwargs,
    )


def _correction(target: UUID, content: str = "the corrected value", **kwargs: Any):
    return _request(
        content,
        references=kwargs.pop("references", (target,)),
        tags=kwargs.pop("tags", (corrects_tag(target),)),
        **kwargs,
    )


def _write(service: MemoryService, request: MemoryWriteRequest, principal=None) -> UUID:
    receipt = service.write(principal or _writer(), request)
    assert receipt.status is WriteStatus.ADMITTED, receipt
    assert receipt.record_id is not None
    return receipt.record_id


# -- a well-formed correction --------------------------------------------------


def test_write_only_principal_corrects_without_retiring(service, store) -> None:
    original = _write(service, _request("deploys run on friday"))

    receipt = service.write(_writer(), _correction(original, "deploys run on monday"))

    assert receipt.status is WriteStatus.ADMITTED
    assert receipt.superseded_record_ids == ()
    correction = store.get_record(receipt.record_id)
    assert correction is not None
    assert correction.references == (original,)
    assert corrects_tag(original) in correction.tags
    prior = store.get_record(original)
    assert prior is not None and prior.state is MemoryState.ACTIVE


def test_correction_may_carry_other_references_and_tags(service, store) -> None:
    original = _write(service, _request("the cache ttl is 60s"))
    context = _write(service, _request("the cache sits in front of postgres"))

    receipt = service.write(
        _writer(),
        _correction(
            original,
            "the cache ttl is 300s",
            references=(context, original),
            tags=("decision:cache-ttl", corrects_tag(original)),
        ),
    )

    assert receipt.status is WriteStatus.ADMITTED


def test_reference_without_corrects_tag_is_not_a_correction(service, store) -> None:
    original = _write(service, _request("a plain fact"))
    receipt = service.write(_writer(), _request("a related fact", references=(original,)))
    assert receipt.status is WriteStatus.ADMITTED


def test_dry_run_correction_is_checked_and_stores_nothing(service, store) -> None:
    original = _write(service, _request("dry-run target"))
    before = int(store.stats()["records"])
    receipt = service.write(_writer(), _correction(original, dry_run=True))
    assert receipt.status is WriteStatus.ADMITTED
    assert int(store.stats()["records"]) == before

    with pytest.raises(AdmissionError, match="listed in references"):
        service.write(_writer(), _correction(original, references=(), dry_run=True))


# -- malformed corrections are refused before anything is stored -------------


def test_corrects_tag_must_name_a_referenced_id(service, store) -> None:
    original = _write(service, _request("unreferenced target"))
    before = int(store.stats()["records"])
    with pytest.raises(AdmissionError, match="must name a record id listed in references"):
        service.write(_writer(), _correction(original, references=()))
    assert int(store.stats()["records"]) == before


@pytest.mark.parametrize("raw", ["not-a-uuid", "", "12345"])
def test_corrects_tag_must_carry_a_record_id(service, raw: str) -> None:
    with pytest.raises(AdmissionError, match="does not name a record id"):
        service.write(
            _writer(), _request("bad tag", tags=(f"{CORRECTS_TAG_PREFIX}{raw}",), references=())
        )


def test_corrects_tag_must_be_canonical(service, store) -> None:
    original = _write(service, _request("canonical target"))
    shouted = f"{CORRECTS_TAG_PREFIX}{str(original).upper()}"
    with pytest.raises(AdmissionError, match="canonical lowercase record id"):
        service.write(_writer(), _correction(original, tags=(shouted,)))


def test_missing_and_foreign_targets_are_refused_alike(service, store) -> None:
    both = _writer(("repo-a", "repo-b"))
    foreign = _write(service, _request("in another namespace", namespace="repo-b"), both)
    absent = uuid4()

    messages = []
    for target in (foreign, absent):
        with pytest.raises(AdmissionError) as refused:
            service.write(both, _correction(target))
        messages.append(str(refused.value).replace(str(target), "<id>"))

    assert messages[0] == messages[1] == "corrected record <id> is not a record in namespace repo-a"


def test_other_tenant_target_is_refused(service, store) -> None:
    other = MemoryPrincipal(
        principal_id="other",
        tenant_id="tenant-b",
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
    )
    theirs = _write(service, _request("another tenant's record"), other)
    with pytest.raises(AdmissionError, match="is not a record in namespace repo-a"):
        service.write(_writer(), _correction(theirs))


def test_denied_writer_causes_no_correction_lookup(store) -> None:
    """F12: authorization is decided before the corrected record is read."""

    lookups: list[UUID] = []
    real = store.get_record_for_tenant

    def probe(tenant_id: str, record_id: UUID):
        lookups.append(record_id)
        return real(tenant_id, record_id)

    store.get_record_for_tenant = probe  # type: ignore[method-assign]
    service = MemoryService(store, NullProjection())
    outsider = _writer(("repo-z",))
    target = uuid4()

    receipt = service.write(outsider, _correction(target))

    assert receipt.status is WriteStatus.REJECTED
    assert lookups == []


# -- the pure helper ----------------------------------------------------------


def test_helper_returns_empty_without_lookup_for_a_plain_write() -> None:
    def lookup(*_: object) -> None:
        raise AssertionError("a plain write must not look anything up")

    assert (
        validate_correction(
            tenant_id="t", namespace="n", tags=("decision:x",), references=(), lookup=lookup
        )
        == ()
    )


def test_corrected_ids_are_deduplicated_in_order() -> None:
    a, b = str(uuid4()), str(uuid4())
    tags = (f"corrects:{a}", "other", f"corrects:{b}", f"corrects:{a}")
    assert corrected_record_ids(tags) == (a, b)


# -- read side: ranking overrides relevance and recency -----------------------


def test_correction_ranks_above_a_more_relevant_corrected_record(service, store) -> None:
    from l9_graphite_memory.contracts import MemorySearchRequest

    original = _write(service, _request("release freeze starts friday at noon friday release"))
    correction = service.write(_writer(), _correction(original, "the freeze moved"))
    assert correction.status is WriteStatus.ADMITTED
    request = MemorySearchRequest(query="release freeze friday", namespaces=("repo-a",))

    # Without M-E ranking the corrected record leads on relevance.
    unranked = service.retrieval.search("tenant-a", request, ("repo-a",), now=service.clock.now())
    assert next(hit.record.record_id for hit in unranked.hits) == original

    ranked = service.search(_writer(), request)
    ids = [hit.record.record_id for hit in ranked.hits]
    assert ids.index(correction.record_id) < ids.index(original)
    pending = {hit.record.record_id: pending_corrections(hit.matched_by) for hit in ranked.hits}
    assert pending[original] == (correction.record_id,)
    assert pending[correction.record_id] == ()
    # Scores are not rewritten: ranking moves position only. The two searches
    # run a moment apart and the recency factor reads the clock, hence approx.
    scores = {hit.record.record_id: hit.score for hit in unranked.hits}
    for hit in ranked.hits:
        assert hit.score == pytest.approx(scores[hit.record.record_id], rel=1e-6)


def test_a_retired_correction_no_longer_marks_its_target(service, store) -> None:
    from l9_graphite_memory.contracts import MemorySearchRequest

    maintainer = MemoryPrincipal(
        principal_id="maintainer",
        tenant_id="tenant-a",
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
        maintain_namespaces=("repo-a",),
    )
    original = _write(service, _request("the region is eu-west"))
    correction = _write(service, _correction(original, "the region is us-east"))
    retired = service.write(
        maintainer, _request("the region question is open again", supersedes=(correction,))
    )
    assert retired.superseded_record_ids == (correction,)

    receipt = service.search(_writer(), MemorySearchRequest(query="region", namespaces=("repo-a",)))
    pending = {hit.record.record_id: pending_corrections(hit.matched_by) for hit in receipt.hits}
    assert pending[original] == ()


def test_correction_in_another_namespace_marks_nothing(service, store) -> None:
    """A reader of repo-a never sees a mark it could not read the reason for."""

    from l9_graphite_memory.contracts import MemorySearchRequest

    both = _writer(("repo-a", "repo-b"))
    original = _write(service, _request("the cache ttl is 60s"), both)
    # A plain reference from repo-b is not a correction (admission refuses a
    # cross-namespace corrects: tag), so nothing in repo-b can mark repo-a.
    _write(
        service, _request("see the ttl decision", namespace="repo-b", references=(original,)), both
    )
    receipt = service.search(
        _writer(), MemorySearchRequest(query="cache ttl", namespaces=("repo-a",))
    )
    assert all(pending_corrections(hit.matched_by) == () for hit in receipt.hits)


# -- compatibility: the M-E marks add no response field ----------------------

#: ``SearchHit`` as released in v3.0.1 and v3.1.0 (identical in both;
#: ``git show v3.0.1:src/l9_graphite_memory/contracts/receipts.py``). Those
#: clients validate it with ``extra="forbid"`` and, before M-0, drop nothing,
#: so a new field breaks them (D22). The M-E search mark must fit inside it.
PINNED_SEARCH_HIT_FIELDS = ("record", "score", "factors", "matched_by")


def _pinned_search_hit():
    from typing import Any as _Any

    from pydantic import ConfigDict, create_model

    fields: dict[str, Any] = {field: (_Any, ...) for field in PINNED_SEARCH_HIT_FIELDS}
    return create_model("PinnedSearchHit", __config__=ConfigDict(extra="forbid"), **fields)


def _keys(value: Any) -> set[str]:
    """Every key path in a JSON value, so two responses compare by shape."""

    if isinstance(value, dict):
        return {f"{key}.{inner}" for key, item in value.items() for inner in _keys(item)} | set(
            value
        )
    if isinstance(value, list):
        return {inner for item in value for inner in _keys(item)}
    return set()


def test_marked_search_hit_parses_under_a_pinned_client_model(service, store) -> None:
    from l9_graphite_memory.contracts import MemorySearchRequest

    original = _write(service, _request("the build runs on node 18"))
    correction = _write(service, _correction(original, "the build runs on node 22"))
    search = service.search(
        _writer(), MemorySearchRequest(query="build node", namespaces=("repo-a",))
    ).model_dump(mode="json")
    marked = [hit for hit in search["hits"] if hit["record"]["record_id"] == str(original)]
    assert marked and f"superseded-pending:{correction}" in marked[0]["matched_by"]
    for hit in search["hits"]:
        _pinned_search_hit().model_validate(hit)


def test_marked_hydrate_has_the_shape_of_an_unmarked_one(service, store) -> None:
    """The hydrate mark is carried in ``warnings``; no key appears because of it."""

    from l9_graphite_memory.contracts import HydrationRequest

    plain = _write(service, _request("the build runs on node 18"))
    request = HydrationRequest(task="build node", namespaces=("repo-a",))
    unmarked = service.hydrate(_writer(), request).model_dump(mode="json")

    _write(service, _correction(plain, "the build runs on node 22"))
    marked = service.hydrate(_writer(), request).model_dump(mode="json")

    assert _keys(marked) == _keys(unmarked)
    assert any(
        warning.startswith(f"superseded-pending: record {plain} ") for warning in marked["warnings"]
    )
    assert not any(warning.startswith("superseded-pending:") for warning in unmarked["warnings"])


def test_search_hit_carries_no_field_beyond_the_pinned_clients() -> None:
    from l9_graphite_memory.contracts.receipts import SearchHit

    assert tuple(SearchHit.model_fields) == PINNED_SEARCH_HIT_FIELDS


# -- as_of canonicalization is request-driven (D27, D41) ----------------------


def test_as_of_alone_moves_a_request_to_v3() -> None:
    from datetime import UTC, datetime

    from l9_graphite_memory.contracts import (
        SEARCH_SELECTOR_CANONICALIZATION_V1,
        SEARCH_SELECTOR_CANONICALIZATION_V3,
        MemorySearchRequest,
    )

    plain = MemorySearchRequest(query="q", namespaces=("repo-a",))
    assert plain.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1
    assert "as_of" not in plain.selector_identity()

    at = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    dated = plain.model_copy(update={"as_of": at})
    assert dated.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V3
    identity = dated.selector_identity()
    assert identity["canonicalization"] == "memory.search-selectors/v3"
    assert identity["as_of"] == at.isoformat()


def test_search_receipt_reports_the_request_canonicalization(service, store) -> None:
    from l9_graphite_memory.contracts import MemorySearchRequest

    _write(service, _request("a fact"))
    plain = service.search(_writer(), MemorySearchRequest(query="fact", namespaces=("repo-a",)))
    dated = service.search(
        _writer(),
        MemorySearchRequest(query="fact", namespaces=("repo-a",), as_of=service.clock.now()),
    )
    assert plain.selector_canonicalization == "memory.search-selectors/v1"
    assert dated.selector_canonicalization == "memory.search-selectors/v3"


def test_the_capability_advertises_v3_and_a_strict_3_1_0_client_still_binds_it() -> None:
    """The server answers ``as_of`` under v3, so it advertises v3 (D41 nit).

    A 3.1.0 client's capability model has no ``search_selector_canonicalization``
    and forbids extra fields; its M-0 response parsing drops the field it does
    not know, so advertising v3 cannot break it.
    """

    from pydantic import ConfigDict, create_model

    from l9_graphite_memory.contracts import ControlPlaneCapabilities
    from l9_graphite_memory.remote_client import RemoteMemoryClient

    advertised = ControlPlaneCapabilities().model_dump(mode="json")
    # v4 since the ADR-111 repository selectors; the 3.1.0 binding below is unchanged.
    assert advertised["search_selector_canonicalization"] == "memory.search-selectors/v4"

    fields: dict[str, Any] = {
        name: (info.annotation, info)
        for name, info in ControlPlaneCapabilities.model_fields.items()
        if name != "search_selector_canonicalization"
    }
    shaped_3_1_0 = create_model(  # type: ignore[call-overload]
        "ControlPlaneCapabilities",
        __config__=ConfigDict(frozen=True, extra="forbid"),
        **fields,
    )
    bound = RemoteMemoryClient._typed(shaped_3_1_0, advertised)
    assert not hasattr(bound, "search_selector_canonicalization")
