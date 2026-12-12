# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/retrieval/planner.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Fuse canonical temporal/lexical retrieval with optional graph projections."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from l9_graphite_memory.admission.normalization import canonical_json, sha256_text
from l9_graphite_memory.contracts import (
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    OperationStatus,
    ProjectionStrategyEvidence,
    SearchHit,
    SearchReceipt,
)
from l9_graphite_memory.ports import ProjectionAdapter, ProjectionHit, RecordStore
from l9_graphite_memory.projections.runtime import ProjectionRuntime

from .deadline import DeadlineExceeded, deadline_expired, is_deadline_interrupt
from .query_classifier import QueryClassifier
from .ranking import RankingPolicy

#: The ``stores_failed`` key that names rows the canonical store could not
#: decode (MEM-I8b).
REFUSED_ROWS_STORE_KEY = "canonical"
#: The ``stores_failed`` key that says the candidate window was truncated and no
#: match was found inside it (MEM-I9): absence is not proven, so the receipt is
#: PARTIAL, never an empty COMPLETE (L9-UNKNOWN-001).
TRUNCATED_WINDOW_STORE_KEY = "candidate-window"


def _matches_tags(record: MemoryRecord, tags: tuple[str, ...]) -> bool:
    """True when every requested tag is on the record (tags are a selector)."""

    if not tags:
        return True
    present = set(record.tags)
    return all(tag in present for tag in tags)


def _matches_selectors(record: MemoryRecord, request: MemorySearchRequest) -> bool:
    """True when the record satisfies every M-C1 selector and the tag selector.

    The stores apply the same terms inside their predicate; this is the one
    place the planner re-applies them, to every record it serves, including a
    projection hit the store window never read.
    """

    if not _matches_tags(record, request.tags):
        return False
    if request.author is not None and record.provenance.source_agent_id != request.author:
        return False
    if request.idempotency_key is not None and record.idempotency_key != request.idempotency_key:
        return False
    # ADR-111: the repository selector. The stores do not index it, so it is
    # applied here to the store window and to every projection hit; a match
    # beyond a full window is reported through the truncated-window path.
    if request.repository is not None and record.provenance.repository != request.repository:
        return False
    # The record-level half of ``as_of``; its state at ``as_of`` comes from
    # the store's status events (``RecordStore.get_record_states_as_of``).
    if request.as_of is not None and record.temporal.recorded_at > request.as_of:
        return False
    return not (
        request.recorded_after is not None and record.temporal.recorded_at <= request.recorded_after
    )


def _strategy_hits(
    adapter: ProjectionAdapter,
    strategy: str,
    query: str,
    namespaces: tuple[str, ...],
    *,
    limit: int,
    tenant_id: str,
) -> list[ProjectionHit]:
    # The tenant scopes every provider group (GraphScopeKey, ADR-085).
    strategy_search = getattr(adapter, "search_strategy", None)
    if not callable(strategy_search):
        return adapter.search(query, namespaces, limit=limit, tenant_id=tenant_id)
    # The attribute is looked up dynamically so an adapter predating per-strategy
    # search still works; the port fixes the type of what it returns.
    hits: list[ProjectionHit] = strategy_search(
        strategy, query, namespaces, limit=limit, tenant_id=tenant_id
    )
    return hits


class RetrievalPlanner:
    """Fuse canonical retrieval with the strategies of active projection targets.

    Only active targets contribute. A shadow target is queried only when
    ``shadow_measurement`` is set, and then only to record evidence: its hits
    never reach scoring, hydration, status, or the result digest. Disabled
    targets are never queried (ADR-084).
    """

    def __init__(
        self,
        store: RecordStore,
        projection: ProjectionAdapter | ProjectionRuntime,
        *,
        ranking: RankingPolicy | None = None,
        classifier: QueryClassifier | None = None,
        projection_required: bool = False,
        shadow_measurement: bool = False,
    ) -> None:
        self.store = store
        self.projections = ProjectionRuntime.coerce(projection, required=projection_required)
        self.ranking = ranking or RankingPolicy()
        self.classifier = classifier or QueryClassifier()
        self.shadow_measurement = shadow_measurement

    def _hydrate_projection_hits(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
        records: list[MemoryRecord],
        projection_scores: dict[UUID, float],
        *,
        now: datetime,
    ) -> list[MemoryRecord]:
        """Resolve projection hits into canonical records the store window missed.

        The canonical candidate set is the most recent ``limit * 20`` records.
        A graph or semantic strategy exists precisely to find the relevant
        record that recency does not surface, so a hit outside that window is
        read back from the canonical store and admitted under exactly the
        filters the store applied: tenant, authorized namespace, lifecycle
        state, class, tags, author, idempotency key, confidence, valid time,
        and transaction time on both bounds. The
        projection contributes identity only; the record served is canonical.
        """

        known = {record.record_id for record in records}
        allowed_states = {MemoryState.ACTIVE}
        if request.admits_superseded:
            allowed_states.add(MemoryState.SUPERSEDED)
        if request.admits_archived:
            allowed_states.add(MemoryState.ARCHIVED)
        recorded_before = request.recorded_before or request.valid_at or now
        hydrated = list(records)
        for record_id in projection_scores:
            if record_id in known:
                continue
            # Tenant-scoped read (F13): a projection hit naming another
            # tenant's id reads as missing, before any field of it is seen.
            record = self.store.get_record_for_tenant(tenant_id, record_id)
            if record is None:
                continue
            if record.tenant_id != tenant_id or record.namespace not in namespaces:
                continue
            if record.state not in allowed_states:
                continue
            if request.memory_classes and record.memory_class not in request.memory_classes:
                continue
            if not _matches_selectors(record, request):
                continue
            if record.confidence.score < request.min_confidence:
                continue
            if not record.temporal.is_valid_at(request.valid_at):
                continue
            if record.temporal.recorded_at > recorded_before:
                continue
            hydrated.append(record)
        if request.as_of is not None and len(hydrated) > len(records):
            # A projection hit read back by id is held to the same as-of rule
            # the store applied to its window: its state *then* is admitted.
            added = tuple(record.record_id for record in hydrated[len(records) :])
            states = self.store.get_record_states_as_of(tenant_id, added, request.as_of)
            admitted = set(request.as_of_states)
            hydrated = hydrated[: len(records)] + [
                record
                for record in hydrated[len(records) :]
                if states.get(record.record_id) in admitted
            ]
        return hydrated

    def search(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
        *,
        now: datetime,
    ) -> SearchReceipt:
        classification = self.classifier.classify(request.query)
        stores_attempted = [self.store.name]
        stores_succeeded: list[str] = []
        stores_failed: dict[str, str] = {}
        strategies_attempted = list(classification.strategies)
        strategies_succeeded: list[str] = []
        strategies_failed: dict[str, str] = {}
        # The store reports whether its recency window was full; a truncated
        # window means an older lexical match may lie beyond it, and the
        # receipt must say so (F01, ADR-039 amendment 2026-11-22). ``None``
        # means the window was never read -- a store error or a deadline
        # interrupt -- so the receipt makes no claim about truncation
        # (MEM-Q32, L9-UNKNOWN-001).
        window_truncated: bool | None = None
        # temporal-filter is reported only when the request carried a temporal
        # selector: an explicit ``valid_at``, or a ``recorded_before`` other
        # than the ``now`` the service defaults it to. The store applies both
        # inside its window query, so the strategy succeeds exactly when that
        # query does (R-04).
        temporal_selector = "valid_at" in request.model_fields_set or (
            request.recorded_before is not None and request.recorded_before != now
        )
        if not temporal_selector:
            strategies_attempted = [
                strategy for strategy in strategies_attempted if strategy != "temporal-filter"
            ]
        # M-G: True once an active retrieval deadline has expired. Work stops
        # at the next stage boundary and the receipt is DEFERRED, carrying what
        # was served before expiry; an expired deadline is never a failure of
        # the store and never an empty success (L9-UNKNOWN-001).
        deferred = False
        try:
            window = self.store.search_record_window(tenant_id, request, namespaces)
            window_truncated = window.truncated
            if window.refused:
                # A stored row the schema registry could not decode is reported,
                # never silently dropped; it makes the receipt PARTIAL through the
                # existing stores_failed path (MEM-I8b, CTO answer MEM-Q20).
                stores_failed[REFUSED_ROWS_STORE_KEY] = (
                    f"{len(window.refused)} unreadable stored row(s): "
                    + ", ".join(row.record_id for row in window.refused)
                )
            records = [record for record in window.records if _matches_selectors(record, request)]
            stores_succeeded.append(self.store.name)
            if temporal_selector and "temporal-filter" in classification.strategies:
                strategies_succeeded.append("temporal-filter")
        except Exception as exc:  # noqa: BLE001
            records = []
            # Only the deadline stopping the read defers it. Any other store
            # failure stays a failure with its own error, even after expiry.
            if is_deadline_interrupt(exc):
                deferred = True
                exc = DeadlineExceeded("store query")
            stores_failed[self.store.name] = str(exc)
            # Lexical ranking scores the store's window; without the window it
            # never ran.
            for strategy in classification.strategies:
                if strategy == "lexical-ranking" or (
                    strategy == "temporal-filter" and temporal_selector
                ):
                    strategies_failed[strategy] = str(exc)

        projection_scores: dict[UUID, float] = {}
        # (target identity, mode, strategy, error, hit record ids)
        attempts: list[tuple[str, str, str, str | None, tuple[UUID, ...]]] = []
        failed_required = False
        for binding in self.projections.active_targets():
            adapter = binding.adapter
            assert adapter is not None
            for strategy in classification.strategies:
                if strategy not in adapter.capabilities:
                    continue
                if deferred or deadline_expired():
                    # Out of time: no further strategy is started.
                    deferred = True
                    break
                store_label = f"{binding.identity}:{strategy}"
                stores_attempted.append(store_label)
                try:
                    strategy_hits = _strategy_hits(
                        adapter,
                        strategy,
                        request.query,
                        namespaces,
                        limit=request.limit * 2,
                        tenant_id=tenant_id,
                    )
                except Exception as exc:  # noqa: BLE001
                    # A provider failure is a failed strategy, never an empty
                    # successful one.
                    stores_failed[store_label] = str(exc)
                    # Strategies aggregate across targets; naming the target
                    # says why one may both succeed elsewhere and fail here.
                    strategies_failed[strategy] = f"{binding.identity}: {exc}"
                    failed_required = failed_required or binding.required
                    attempts.append((binding.identity, "active", strategy, str(exc), ()))
                    continue
                stores_succeeded.append(store_label)
                strategies_succeeded.append(strategy)
                for hit in strategy_hits:
                    projection_scores[hit.record_id] = max(
                        projection_scores.get(hit.record_id, 0.0),
                        hit.score,
                    )
                attempts.append(
                    (
                        binding.identity,
                        "active",
                        strategy,
                        None,
                        tuple(hit.record_id for hit in strategy_hits),
                    )
                )
        if self.shadow_measurement and not deferred:
            for binding in self.projections.shadow_targets():
                adapter = binding.adapter
                assert adapter is not None
                for strategy in classification.strategies:
                    if strategy not in adapter.capabilities:
                        continue
                    try:
                        shadow_hits = _strategy_hits(
                            adapter,
                            strategy,
                            request.query,
                            namespaces,
                            limit=request.limit * 2,
                            tenant_id=tenant_id,
                        )
                    except Exception as exc:  # noqa: BLE001
                        attempts.append((binding.identity, "shadow", strategy, str(exc), ()))
                        continue
                    attempts.append(
                        (
                            binding.identity,
                            "shadow",
                            strategy,
                            None,
                            tuple(hit.record_id for hit in shadow_hits),
                        )
                    )
        # A projection strategy that no active target served was never
        # attempted; it must not be left attempted with no outcome.
        served = set(strategies_succeeded) | set(strategies_failed)
        strategies_attempted = [
            strategy
            for strategy in strategies_attempted
            if strategy not in {"graph-search", "semantic-search"} or strategy in served
        ]
        if projection_scores and self.store.name not in stores_failed and not deferred:
            try:
                records = self._hydrate_projection_hits(
                    tenant_id, request, namespaces, records, projection_scores, now=now
                )
            except Exception as exc:
                if not is_deadline_interrupt(exc):
                    raise
                # The window's own records stay served; projection hits the
                # deadline cut off before they were read are not.
                deferred = True

        if deferred:
            status = OperationStatus.DEFERRED
        elif self.store.name in stores_failed or failed_required:
            status = OperationStatus.FAILED
        elif stores_failed or strategies_failed:
            status = OperationStatus.PARTIAL
        else:
            status = OperationStatus.COMPLETE

        hits: list[SearchHit] = []
        if status is not OperationStatus.FAILED:
            for record in records:
                factors = self.ranking.factors(
                    request.query,
                    record,
                    projection_score=projection_scores.get(record.record_id, 0.0),
                    pattern=classification.pattern,
                    now=now,
                    prefer_repository=request.prefer_repository,
                )
                # A tag, author or idempotency-key selector is an explicit
                # match: a record the caller selected that way is returned even
                # when the query text shares no token with its content.
                # Without one, relevance decides (``recorded_after`` is a time
                # window and does not exempt).
                if factors.relevance <= 0 and not request.has_identity_selector:
                    continue
                matched_by = ["canonical-store"]
                if factors.lexical > 0:
                    matched_by.append("lexical")
                if factors.projection > 0:
                    matched_by.append("projection")
                if request.tags:
                    matched_by.append("tag")
                if request.author is not None:
                    matched_by.append("author")
                if request.idempotency_key is not None:
                    matched_by.append("idempotency-key")
                if request.repository is not None:
                    matched_by.append("repository")
                if factors.repository > 0:
                    matched_by.append("preferred-repository")
                matched_by.append(f"pattern:{classification.pattern.value}")
                hits.append(
                    SearchHit(
                        record=record,
                        score=self.ranking.total(factors),
                        factors=factors,
                        matched_by=tuple(matched_by),
                    )
                )
        # Lexical ranking ran only when the window was scored. A search that
        # failed before ranking reports it failed rather than succeeded (R-04).
        if "lexical-ranking" in classification.strategies:
            if status is not OperationStatus.FAILED:
                strategies_succeeded.append("lexical-ranking")
            elif "lexical-ranking" not in strategies_failed:
                strategies_failed["lexical-ranking"] = (
                    "not run: the search failed before ranking (a required "
                    "projection target failed)"
                )
        # record_id breaks score/recency ties so equal hits keep one order
        # across runs and stores (R-04); every key sorts descending.
        hits.sort(
            key=lambda item: (
                item.score,
                item.record.temporal.recorded_at,
                item.record.record_id,
            ),
            reverse=True,
        )
        hits = hits[: request.limit]
        if window_truncated and not hits and status is OperationStatus.COMPLETE:
            # A full window with no match does not prove there is none: a match
            # may lie beyond it. Reported through the existing stores_failed
            # path, as unreadable rows are (MEM-I8b), so the receipt is PARTIAL
            # and a consumer never reads it as proven-empty memory (MEM-I9).
            stores_failed[TRUNCATED_WINDOW_STORE_KEY] = (
                "candidate window truncated: no match within it, and a match may lie beyond it"
            )
            status = OperationStatus.PARTIAL
        returned = {hit.record.record_id for hit in hits}
        projection_evidence = tuple(
            ProjectionStrategyEvidence(
                target_identity=identity,
                mode=mode,
                strategy=strategy,
                succeeded=error is None,
                error=error,
                hit_count=len(hit_ids),
                contributed=(
                    0 if mode != "active" else sum(1 for item in hit_ids if item in returned)
                ),
            )
            for identity, mode, strategy, error, hit_ids in attempts
        )
        # MEM-P2-01: identity of the request that produced these hits. Computed
        # from the EFFECTIVE request the planner filtered on, over the one
        # canonical serializer the rest of the package digests with, so a
        # consumer comparing digests is comparing the same normalization.
        request_digest = sha256_text(canonical_json(request.selector_identity()))
        digest = sha256_text(
            canonical_json(
                {
                    "query": request.query,
                    "query_pattern": classification.pattern.value,
                    "namespaces": namespaces,
                    # Binds the results to the selectors that produced them:
                    # without it two searches differing only by tag filter
                    # could share a result digest whenever their hits coincide.
                    "request_digest": request_digest,
                    "hit_ids": [str(hit.record.record_id) for hit in hits],
                    "scores": [round(hit.score, 8) for hit in hits],
                    "failures": stores_failed,
                    "strategy_failures": strategies_failed,
                }
            )
        )
        return SearchReceipt(
            status=status,
            query=request.query,
            namespaces_authorized=namespaces,
            tags=request.tags,
            memory_classes=request.memory_classes,
            limit=request.limit,
            valid_at=request.valid_at,
            recorded_before=request.recorded_before,
            include_superseded=request.include_superseded,
            include_archived=request.include_archived,
            min_confidence=request.min_confidence,
            author=request.author,
            recorded_after=request.recorded_after,
            idempotency_key=request.idempotency_key,
            selector_canonicalization=request.selector_canonicalization,
            request_digest=request_digest,
            hits=tuple(hits),
            query_pattern=classification.pattern,
            classification_reason=classification.reason,
            strategies_attempted=tuple(dict.fromkeys(strategies_attempted)),
            strategies_succeeded=tuple(dict.fromkeys(strategies_succeeded)),
            strategies_failed=strategies_failed,
            stores_attempted=tuple(stores_attempted),
            stores_succeeded=tuple(stores_succeeded),
            stores_failed=stores_failed,
            projection_evidence=projection_evidence,
            candidate_window_truncated=window_truncated,
            result_digest=digest,
        )
