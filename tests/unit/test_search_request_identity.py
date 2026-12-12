# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_search_request_identity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-09-07

"""A search receipt must identify the search it answers (MEM-P2-01).

Finding MEM-P2-01: ``SearchReceipt`` bound the query and the namespaces memory
authorized, and nothing about the **tag selector** — which materially changes
the result set. Two searches differing only in their tags produced receipts a
consumer could not tell apart, so "these hits answer my request" was an
assumption rather than a proof, and a receipt for a *different* request could
be accepted as an answer to this one.

Memory owns the semantics, so the fix is memory-side and total: every selector
the planner actually filters on is bound into the receipt, plus a digest over
the whole normalized set. The consumer (Cursor `ops/memory/search_identity.py`)
compares field by field and reports memory's digest without recomputing it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from l9_graphite_memory.admission.normalization import canonical_json, sha256_text
from l9_graphite_memory.contracts import (
    SEARCH_SELECTOR_CANONICALIZATION,
    SEARCH_SELECTOR_CANONICALIZATION_V1,
    SEARCH_SELECTOR_CANONICALIZATION_V2,
    SEARCH_SELECTOR_CANONICALIZATION_V3,
    MemoryClass,
    MemorySearchRequest,
    MemoryWriteRequest,
    Provenance,
)

#: Every result-affecting selector the receipt is required to echo. `limit` and
#: the temporal coordinates are here for the same reason `tags` is: each one
#: alone changes which records come back.
BOUND_SELECTORS = (
    "tags",
    "memory_classes",
    "limit",
    "valid_at",
    "recorded_before",
    "include_superseded",
    "include_archived",
    "min_confidence",
    # M-C1 (canonicalization v2).
    "author",
    "recorded_after",
    "idempotency_key",
)


def _write(service, principal, content: str, **kwargs):
    return service.write(
        principal,
        MemoryWriteRequest(
            namespace=kwargs.pop("namespace", "repo-a"),
            memory_class=kwargs.pop("memory_class", MemoryClass.SEMANTIC),
            content=content,
            provenance=Provenance(source="test", source_id="x", source_agent_id="tester"),
            **kwargs,
        ),
    )


# ---------------------------------------------------------------------------
# The selector identity itself
# ---------------------------------------------------------------------------


def test_the_identity_covers_every_selector_the_planner_filters_on() -> None:
    # A v2 request: the identity shape that carries every selector.
    identity = MemorySearchRequest(query="task", author="agent-a").selector_identity()
    for selector in BOUND_SELECTORS:
        assert selector in identity, f"{selector} changes the result set and must be bound"
    assert identity["query"] == "task"
    assert identity["canonicalization"] == SEARCH_SELECTOR_CANONICALIZATION_V2
    # The highest served is v4 since the ADR-111 repository selectors; a v2
    # request is still v2 above.
    assert SEARCH_SELECTOR_CANONICALIZATION == "memory.search-selectors/v4"
    assert SEARCH_SELECTOR_CANONICALIZATION != SEARCH_SELECTOR_CANONICALIZATION_V3


def test_as_of_binds_under_v3_and_leaves_v1_v2_identities_unchanged() -> None:
    """M-E (D41/D45): ``as_of`` moves a request to v3; v3 is the v2 shape plus ``as_of``."""

    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    plain = MemorySearchRequest(query="task")
    selected = MemorySearchRequest(query="task", author="a")
    assert plain.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1
    assert selected.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V2
    assert "as_of" not in plain.selector_identity()
    assert "as_of" not in selected.selector_identity()
    for request in (plain, selected):
        dated = request.model_copy(update={"as_of": at})
        assert dated.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V3
        identity = dated.selector_identity()
        assert identity["canonicalization"] == "memory.search-selectors/v3"
        assert identity["as_of"] == at.isoformat()
        v2_shape = request.model_copy(update={"author": request.author or "a"}).selector_identity()
        assert set(identity) == set(v2_shape) | {"as_of"}


def test_a_new_request_field_cannot_be_added_without_deciding_about_it() -> None:
    """The rule "a filter added to search is added to the identity" was a
    comment, which is how MEM-P2-01 happened in the first place — ``tags``
    was added to the request and nobody bound it.

    So it is mechanical here: every field of MemorySearchRequest is either in
    the identity or in the explicit exclusion list below. Adding a field makes
    this fail until someone states which it is.
    """
    #: Fields that genuinely do not change which records come back. Each needs
    #: a reason, not just a name.
    not_result_affecting = {
        # Shapes how a hydration allocator spends the hits, never which
        # records the planner selects.
        "token_budget",
    }
    # The v2 identity is the full shape; v1 omits only the M-C1 selectors,
    # which a v1 request by definition does not use.
    identity = set(MemorySearchRequest(query="q", author="a").selector_identity())
    # ``as_of`` is bound only under v3 (D41/D45), so every v1/v2 identity keeps
    # its shape; the guard also reads the identity of a request that sets it.
    dated = MemorySearchRequest(query="q", as_of=datetime(2026, 12, 1, tzinfo=timezone.utc))
    identity |= set(dated.selector_identity())
    # ``repository`` and ``prefer_repository`` are bound only under v4
    # (ADR-111); the filter selects records, the preference reorders them, and
    # under a limit both change which records come back.
    repository_scoped = MemorySearchRequest(query="q", repository="Quantum-L9/l9-graphiti-memory")
    identity |= set(repository_scoped.selector_identity())
    identity.discard("canonicalization")
    fields = set(MemorySearchRequest.model_fields)
    unaccounted = fields - identity - not_result_affecting
    assert not unaccounted, (
        f"{sorted(unaccounted)} is on MemorySearchRequest but neither bound into "
        "selector_identity() nor declared not-result-affecting — decide which"
    )


def test_an_unstated_selector_reads_as_absent_not_as_a_default() -> None:
    """A receipt that never bound `limit` must not look like one CONTRADICTING
    the limit that was asked for. Absence is None; a default is a value."""
    from l9_graphite_memory.contracts import OperationStatus, SearchReceipt

    bare = SearchReceipt(
        status=OperationStatus.COMPLETE,
        query="q",
        namespaces_authorized=("repo-a",),
        result_digest="x" * 64,
    )
    assert bare.limit is None
    assert bare.request_digest is None
    assert bare.min_confidence is None
    assert bare.include_superseded is None
    assert bare.include_archived is None
    assert bare.selector_canonicalization is None
    # An empty selector is a real value (unfiltered), not an absence.
    assert bare.tags == ()
    assert bare.memory_classes == ()


def test_token_budget_is_not_part_of_the_identity() -> None:
    """It shapes how an allocator spends the hits, never which records the
    planner selects — binding it would make two identical searches look
    different."""
    lean = MemorySearchRequest(query="task", token_budget=256)
    fat = MemorySearchRequest(query="task", token_budget=8_000, valid_at=lean.valid_at)
    assert "token_budget" not in lean.selector_identity()
    assert lean.selector_identity() == fat.selector_identity()


def test_a_different_tag_selector_is_a_different_request() -> None:
    """The finding, stated as an assertion."""
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    left = MemorySearchRequest(query="resume", tags=("session_continuation",), valid_at=at)
    right = MemorySearchRequest(query="resume", tags=("build",), valid_at=at)
    assert left.selector_identity() != right.selector_identity()


def test_tag_and_class_order_does_not_change_the_request() -> None:
    """Both are unordered sets: asking for (a, b) and (b, a) is one search."""
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    left = MemorySearchRequest(
        query="q",
        tags=("alpha", "beta"),
        memory_classes=(MemoryClass.SEMANTIC, MemoryClass.INSIGHT),
        valid_at=at,
    )
    right = MemorySearchRequest(
        query="q",
        tags=("beta", "alpha"),
        memory_classes=(MemoryClass.INSIGHT, MemoryClass.SEMANTIC),
        valid_at=at,
    )
    assert left.selector_identity() == right.selector_identity()


def test_namespace_order_does_change_the_request() -> None:
    """Unlike tags, fan-in order is part of what the caller asked for."""
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    left = MemorySearchRequest(query="q", namespaces=("a", "b"), valid_at=at)
    right = MemorySearchRequest(query="q", namespaces=("b", "a"), valid_at=at)
    assert left.selector_identity() != right.selector_identity()


def test_each_selector_alone_changes_the_identity() -> None:
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    base = MemorySearchRequest(query="q", valid_at=at)
    variants = {
        "tags": {"tags": ("x",)},
        "memory_classes": {"memory_classes": (MemoryClass.DECISION,)},
        "limit": {"limit": 7},
        "valid_at": {"valid_at": at + timedelta(days=1)},
        "recorded_before": {"recorded_before": at},
        "include_superseded": {"include_superseded": True},
        "include_archived": {"include_archived": True},
        "min_confidence": {"min_confidence": 0.5},
        "author": {"author": "agent-a"},
        "recorded_after": {"recorded_after": at - timedelta(days=1)},
        "idempotency_key": {"idempotency_key": "op-1"},
    }
    for name, update in variants.items():
        other = MemorySearchRequest(**{"query": "q", "valid_at": at, **update})
        assert base.selector_identity() != other.selector_identity(), (
            f"{name} changes which records come back; the identity must reflect it"
        )


def test_the_identity_is_stamped_with_memory_s_own_canonicalization() -> None:
    """So a change to this normalization can never read as a changed request."""
    assert MemorySearchRequest(query="q").selector_identity()["canonicalization"] == (
        "memory.search-selectors/v1"
    )
    for selector in (
        {"author": "a"},
        {"recorded_after": datetime(2026, 9, 7, tzinfo=timezone.utc)},
        {"idempotency_key": "k"},
    ):
        identity = MemorySearchRequest(query="q", **selector).selector_identity()
        assert identity["canonicalization"] == "memory.search-selectors/v2", selector


# ---------------------------------------------------------------------------
# The live receipt
# ---------------------------------------------------------------------------


def test_the_receipt_binds_every_selector_and_a_request_digest(memory_service, principal) -> None:
    _write(memory_service, principal, "a note about the build", tags=("build",))
    request = MemorySearchRequest(
        query="build",
        namespaces=("repo-a",),
        tags=("build",),
        memory_classes=(MemoryClass.SEMANTIC,),
        limit=5,
        min_confidence=0.1,
    )
    receipt = memory_service.search(principal, request)

    assert receipt.tags == ("build",)
    assert receipt.memory_classes == (MemoryClass.SEMANTIC,)
    assert receipt.limit == 5
    assert receipt.min_confidence == 0.1
    assert receipt.include_superseded is False
    assert receipt.include_archived is False
    assert receipt.selector_canonicalization == SEARCH_SELECTOR_CANONICALIZATION_V1
    assert len(receipt.request_digest) == 64


def test_the_receipt_digest_is_over_what_the_planner_actually_filtered(
    memory_service, principal
) -> None:
    """The service resolves an open ``recorded_before`` to its own clock, so
    the receipt must bind the EFFECTIVE value. Echoing the caller's ``None``
    would prove nothing about the search that ran."""
    _write(memory_service, principal, "a note", tags=("build",))
    receipt = memory_service.search(
        principal, MemorySearchRequest(query="note", namespaces=("repo-a",))
    )
    assert receipt.recorded_before is not None, "the effective coordinate, not the caller's blank"

    effective = MemorySearchRequest(
        query="note",
        namespaces=("repo-a",),
        valid_at=receipt.valid_at,
        recorded_before=receipt.recorded_before,
    )
    assert receipt.request_digest == sha256_text(canonical_json(effective.selector_identity()))


def test_two_searches_differing_only_by_tag_get_different_digests(
    memory_service, principal
) -> None:
    """The exact confusion MEM-P2-01 named: same query, different selector.

    Before the fix these two receipts were indistinguishable on every bound
    field, so a consumer holding one could not tell which request it answered.
    """
    _write(memory_service, principal, "shared content", tags=("build",))
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    common = {"query": "shared", "namespaces": ("repo-a",), "valid_at": at}
    left = memory_service.search(principal, MemorySearchRequest(**common, tags=("build",)))
    right = memory_service.search(principal, MemorySearchRequest(**common, tags=("other",)))

    assert left.request_digest != right.request_digest
    assert left.tags != right.tags


def test_the_result_digest_is_bound_to_the_request(memory_service, principal) -> None:
    """Two searches whose hit sets coincide must still digest differently when
    the requests differ — otherwise result_digest identifies the results
    without identifying what was asked for."""
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    _write(memory_service, principal, "content nobody tagged")
    common = {"query": "content", "namespaces": ("repo-a",), "valid_at": at}
    wide = memory_service.search(principal, MemorySearchRequest(**common, limit=20))
    narrow = memory_service.search(principal, MemorySearchRequest(**common, limit=19))

    assert [h.record.record_id for h in wide.hits] == [h.record.record_id for h in narrow.hits]
    assert wide.result_digest != narrow.result_digest


def test_hydrate_carries_the_selector_through_to_its_search(memory_service, principal) -> None:
    """Hydration builds a search request internally; its receipt must identify
    that request too, or the capsule path keeps the gap the fix closes."""
    from l9_graphite_memory.contracts import HydrationRequest

    _write(memory_service, principal, "resume here", tags=("session_continuation",))
    result = memory_service.hydrate(
        principal,
        HydrationRequest(
            task="resume",
            namespaces=("repo-a",),
            tags=("Session_Continuation",),
            max_records=5,
        ),
    )
    assert result.search_receipt_id is not None


# ---------------------------------------------------------------------------
# M-C1 read selectors (canonicalization v2)
# ---------------------------------------------------------------------------


def test_v2_identity_carries_every_m_c1_selector_even_when_unset() -> None:
    """One shape for every v2 identity: an unused M-C1 selector is present as None."""
    identity = MemorySearchRequest(query="q", author="agent-a").selector_identity()
    assert identity["author"] == "agent-a"
    assert identity["recorded_after"] is None
    assert identity["idempotency_key"] is None


def test_a_v1_request_keeps_the_3_1_0_identity_and_digest() -> None:
    """D27: a request using only 3.1.0 selectors is identified exactly as 3.1.0
    identified it, so its request digest is unchanged for a pinned client."""
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    request = MemorySearchRequest(
        query="q", namespaces=("repo-a",), tags=("b", "a"), limit=5, valid_at=at
    )
    as_3_1_0 = {
        "canonicalization": "memory.search-selectors/v1",
        "query": "q",
        "namespaces": ["repo-a"],
        "tags": ["a", "b"],
        "memory_classes": [],
        "limit": 5,
        "valid_at": at.isoformat(),
        "recorded_before": None,
        "include_superseded": False,
        "include_archived": False,
        "min_confidence": 0.0,
    }
    assert request.selector_identity() == as_3_1_0
    assert sha256_text(canonical_json(request.selector_identity())) == sha256_text(
        canonical_json(as_3_1_0)
    )


def test_each_m_c1_selector_value_gets_its_own_digest() -> None:
    at = datetime(2026, 9, 7, tzinfo=timezone.utc)
    digests = {
        sha256_text(
            canonical_json(
                MemorySearchRequest(query="q", valid_at=at, **update).selector_identity()
            )
        )
        for update in (
            {},
            {"author": "agent-a"},
            {"author": "agent-b"},
            {"recorded_after": at - timedelta(days=1)},
            {"recorded_after": at - timedelta(days=2)},
            {"idempotency_key": "op-1"},
            {"idempotency_key": "op-2"},
        )
    }
    assert len(digests) == 7


def test_recorded_after_must_be_utc() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        MemorySearchRequest(query="q", recorded_after=datetime(2026, 9, 7))  # noqa: DTZ001 -- naive on purpose


def test_the_receipt_echoes_the_m_c1_selectors(memory_service, principal) -> None:
    write = _write(memory_service, principal, "selected by author", idempotency_key="op-echo")
    after = datetime(2000, 1, 1, tzinfo=timezone.utc)
    receipt = memory_service.search(
        principal,
        MemorySearchRequest(
            query="unrelated words",
            namespaces=("repo-a",),
            author="tester",
            recorded_after=after,
            idempotency_key="op-echo",
        ),
    )
    assert receipt.author == "tester"
    assert receipt.recorded_after == after
    assert receipt.idempotency_key == "op-echo"
    # Identity selectors exempt the hit from the relevance cut, as tags do.
    assert [hit.record.record_id for hit in receipt.hits] == [write.record_id]
    assert {"author", "idempotency-key"} <= set(receipt.hits[0].matched_by)


def test_recorded_after_alone_does_not_exempt_from_relevance(memory_service, principal) -> None:
    _write(memory_service, principal, "selected by time")
    receipt = memory_service.search(
        principal,
        MemorySearchRequest(
            query="unrelated words",
            namespaces=("repo-a",),
            recorded_after=datetime(2000, 1, 1, tzinfo=timezone.utc),
        ),
    )
    assert receipt.hits == ()


def test_hydrate_carries_the_m_c1_selectors_to_its_search(memory_service, principal) -> None:
    from l9_graphite_memory.contracts import HydrationRequest

    kept = _write(memory_service, principal, "resume from this one", idempotency_key="keep")
    _write(memory_service, principal, "resume from that one", idempotency_key="drop")
    result = memory_service.hydrate(
        principal,
        HydrationRequest(task="resume", namespaces=("repo-a",), idempotency_key="keep"),
    )
    served = {record_id for section in result.sections for record_id in section.record_ids}
    assert served == {kept.record_id}


# ---------------------------------------------------------------------------
# The reader on read receipts (#204's receipt half)
# ---------------------------------------------------------------------------


def _reader(agent_id: str | None, surface_ref: str | None):
    from l9_graphite_memory.contracts import MemoryPrincipal

    return MemoryPrincipal(
        principal_id="subject-of-reader",
        tenant_id="tenant-a",
        user_id="person-identifier-0001",
        agent_id=agent_id,
        surface_ref=surface_ref,
        read_namespaces=("repo-a",),
        auth_method="signed-agent",
    )


def test_search_and_hydrate_receipts_name_their_reader(memory_service, principal) -> None:
    from l9_graphite_memory.contracts import HydrationRequest

    _write(memory_service, principal, "a note for the reader")
    reader = _reader("cursor", "l9.surface-registry/global@1#cursor-ide")

    receipt = memory_service.search(
        reader, MemorySearchRequest(query="note", namespaces=("repo-a",))
    )
    assert receipt.reader_agent_id == "cursor"
    assert receipt.reader_surface_ref == "l9.surface-registry/global@1#cursor-ide"

    hydrated = memory_service.hydrate(reader, HydrationRequest(task="note", namespaces=("repo-a",)))
    assert hydrated.reader_agent_id == "cursor"
    assert hydrated.reader_surface_ref == "l9.surface-registry/global@1#cursor-ide"


def test_the_receipt_reader_never_carries_the_subject_or_user(memory_service, principal) -> None:
    """Same boundary as the access line: an actor coordinate, never the person."""

    _write(memory_service, principal, "a note for the reader")
    receipt = memory_service.search(
        _reader(None, None), MemorySearchRequest(query="note", namespaces=("repo-a",))
    )
    assert receipt.reader_agent_id is None
    assert receipt.reader_surface_ref is None
    dumped = receipt.model_dump_json()
    assert "subject-of-reader" not in dumped
    assert "person-identifier-0001" not in dumped


def test_repository_selectors_bind_under_v4_and_leave_older_identities_unchanged() -> None:
    """ADR-111: either repository field moves a request to v4, the v3 shape plus both."""

    plain = MemorySearchRequest(query="task")
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for update in (
        {"repository": "Quantum-L9/l9-graphiti-memory"},
        {"prefer_repository": "Quantum-L9/l9-graphiti-memory"},
    ):
        scoped = plain.model_copy(update=update)
        identity = scoped.selector_identity()
        assert identity["canonicalization"] == "memory.search-selectors/v4"
        v3_shape = plain.model_copy(update={"as_of": at}).selector_identity()
        assert set(identity) == set(v3_shape) | {"repository", "prefer_repository"}
        assert sha256_text(canonical_json(identity)) != sha256_text(
            canonical_json(plain.selector_identity())
        )
    assert "repository" not in plain.selector_identity()
