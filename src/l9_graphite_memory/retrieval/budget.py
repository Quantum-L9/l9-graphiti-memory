# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/retrieval/budget.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-12-27

"""Class-aware context budget allocator (per-class sections, M-G)."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from uuid import UUID

from l9_graphite_memory.admission.normalization import canonical_json, sha256_text
from l9_graphite_memory.contracts import (
    ContextSection,
    HydrationResult,
    MemoryClass,
    OperationStatus,
    RecordAttribution,
    SearchReceipt,
)
from l9_graphite_memory.contracts.receipts import SearchHit

from .deadline import deadline_expired

_CLASS_ORDER = {
    "constraint": 0,
    "decision": 1,
    "procedural": 2,
    "identity": 3,
    "preference": 4,
    "meta": 5,
    "semantic": 6,
    "insight": 7,
    "observation": 8,
    "episodic": 9,
}


class ContextBudgetAllocator:
    """Allocate complete atomic memories without arbitrary list splitting.

    Sections are per memory class (M-G). Each names the records it served, the
    matching records it did not (token budget or deadline), and who wrote each
    served record. With ``sections`` every requested class is returned, even
    when nothing in it was served, so "not served" is never silent.

    A record an active correction names is served only behind that correction
    (ADR-008): current records are allocated first, then each corrected record
    whose corrections were all served and are read before it. Any other
    corrected record is withheld and named as dropped, whatever its score.
    """

    @staticmethod
    def estimate_tokens(text: str) -> int:
        # Conservative language-neutral estimate; avoids a mandatory tokenizer dependency.
        return max(1, math.ceil(len(text.encode("utf-8")) / 3.5))

    def allocate(
        self,
        search: SearchReceipt,
        *,
        task: str,
        token_budget: int,
        sections: tuple[MemoryClass, ...] = (),
        deadline_ms: int | None = None,
        pending: Mapping[UUID, tuple[UUID, ...]] | None = None,
    ) -> HydrationResult:
        """Fill the budget from ``search``; ``pending`` maps a hit to its active corrections."""

        corrections = pending or {}
        grouped: dict[str, list[tuple[str, SearchHit]]] = defaultdict(list)
        dropped_ids: dict[str, list[UUID]] = defaultdict(list)
        remaining = token_budget
        used = 0
        dropped_for_budget = 0
        dropped_for_deadline = 0
        expired = False
        served_rank: dict[UUID, int] = {}

        def offer(hit: SearchHit) -> None:
            nonlocal remaining, used, dropped_for_budget, dropped_for_deadline, expired
            class_name = hit.record.memory_class.value
            # Cooperative check per record: once the deadline has passed no
            # further record is served, and each one left is named as dropped.
            if not expired and deadline_expired():
                expired = True
            if expired:
                dropped_ids[class_name].append(hit.record.record_id)
                dropped_for_deadline += 1
                return
            content = hit.record.content.strip()
            tokens = self.estimate_tokens(content)
            if tokens > remaining:
                dropped_ids[class_name].append(hit.record.record_id)
                dropped_for_budget += 1
                return
            grouped[class_name].append((content, hit))
            served_rank[hit.record.record_id] = _CLASS_ORDER[class_name]
            remaining -= tokens
            used += tokens

        ordered = sorted(
            search.hits,
            key=lambda item: (
                _CLASS_ORDER[item.record.memory_class.value],
                -item.score,
            ),
        )
        for hit in ordered:
            if not corrections.get(hit.record.record_id):
                offer(hit)
        waiting = [hit for hit in ordered if corrections.get(hit.record.record_id)]
        while waiting:
            # Sections are read in class order, so a correction in a later
            # class would be read after the record it corrects.
            ready = [
                hit
                for hit in waiting
                if all(
                    served_rank.get(item, len(_CLASS_ORDER))
                    <= _CLASS_ORDER[hit.record.memory_class.value]
                    for item in corrections[hit.record.record_id]
                )
            ]
            if not ready:
                break
            for hit in ready:
                offer(hit)
            done = {hit.record.record_id for hit in ready}
            waiting = [hit for hit in waiting if hit.record.record_id not in done]
        for hit in waiting:
            dropped_ids[hit.record.memory_class.value].append(hit.record.record_id)

        class_names = set(grouped) | set(dropped_ids) | {item.value for item in sections}
        result_sections: list[ContextSection] = []
        for class_name in sorted(class_names, key=lambda item: _CLASS_ORDER[item]):
            values = grouped.get(class_name, [])
            text_parts = [content for content, _ in values]
            hits = [hit for _, hit in values]
            result_sections.append(
                ContextSection(
                    memory_class=MemoryClass(class_name),
                    content="\n\n".join(text_parts),
                    record_ids=tuple(hit.record.record_id for hit in hits),
                    tokens_estimated=sum(self.estimate_tokens(part) for part in text_parts),
                    highest_score=max((hit.score for hit in hits), default=0.0),
                    dropped_record_ids=tuple(dropped_ids.get(class_name, ())),
                    attributions=tuple(_attribution(hit) for hit in hits),
                )
            )

        served = any(section.record_ids for section in result_sections)
        deferred = expired or search.status is OperationStatus.DEFERRED
        warnings: list[str] = []
        if deferred:
            # Explicit, never an empty success (L9-UNKNOWN-001): the status is
            # DEFERRED and this says what the sections do and do not hold.
            warnings.append(
                f"deadline of {deadline_ms} ms expired before hydration completed: "
                "sections hold only what was served; "
                f"{dropped_for_deadline} matching record(s) reached were not served, "
                "and records retrieval did not reach are not listed"
                if deadline_ms is not None
                else "deadline expired before hydration completed: "
                "sections hold only what was served"
            )
        if dropped_for_budget and not served and not expired:
            warnings.append("no complete memory record fit within the token budget")
        elif dropped_for_budget:
            # A partial fit is still a truncation: the caller must learn that
            # matching memories were left out, not read the sections as all of
            # them (R-05).
            warnings.append(
                f"token budget truncated hydration: {dropped_for_budget} of {len(search.hits)} "
                "matching memory record(s) did not fit and were omitted"
            )
        warnings.extend(
            f"withheld: record {hit.record.record_id} is corrected by "
            + ", ".join(str(item) for item in corrections[hit.record.record_id])
            + ", which this hydration does not serve before it"
            for hit in waiting
        )
        if search.candidate_window_truncated:
            # The search's candidate window was full; sections hold only what
            # matched inside it (MEM-I9). Its PARTIAL status carries through.
            warnings.append(
                "candidate window truncated: matching memory may lie beyond the "
                "records this hydration searched"
            )
        status = OperationStatus.DEFERRED if deferred else search.status
        digest = sha256_text(
            canonical_json(
                {
                    "task": task,
                    "sections": [section.model_dump(mode="json") for section in result_sections],
                    "search_receipt_id": str(search.receipt_id),
                }
            )
        )
        return HydrationResult(
            status=status,
            task=task,
            sections=tuple(result_sections),
            token_budget=token_budget,
            tokens_used=used,
            search_receipt_id=search.receipt_id,
            result_digest=digest,
            warnings=tuple(warnings),
            deadline_ms=deadline_ms,
        )


def _attribution(hit: SearchHit) -> RecordAttribution:
    record = hit.record
    return RecordAttribution(
        record_id=record.record_id,
        author=record.provenance.source_agent_id,
        recorded_at=record.temporal.recorded_at,
        effective_trust=hit.factors.trust,
    )
