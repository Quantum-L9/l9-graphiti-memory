# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/regression/test_l2_x_extraction_integrity.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""Layer 2 lane X: extraction coordinates, distill keys and receipt counts.

X-01 line coordinates, X-02/X-03 idempotency key (D1), X-04 receipt counts,
X-05 provider grounding, X-06 soft-wrapped prose. Each test fails at 16491ab and passes at the fix.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.adapters import InMemoryRecordStore, NullProjection, SQLiteRecordStore
from l9_graphite_memory.contracts import (
    Confidence,
    ConfidenceMethod,
    MemoryClass,
    MemoryPrincipal,
    SourceRange,
    WriteStatus,
)
from l9_graphite_memory.extraction import (
    DeterministicAtomicExtractor,
    EvidenceBoundProviderExtractor,
    SourceDistiller,
)
from l9_graphite_memory.extraction.atomic import (
    PROVIDER_CONFIDENCE_CEILING,
    AtomicExtractionResult,
    AtomicMemoryCandidate,
)
from l9_graphite_memory.services import MemoryService


@pytest.fixture(params=["memory", "sqlite"])
def service(request: pytest.FixtureRequest, tmp_path: Path) -> MemoryService:
    store = (
        InMemoryRecordStore()
        if request.param == "memory"
        else SQLiteRecordStore(tmp_path / "memory.sqlite3")
    )
    built = MemoryService(store, NullProjection())
    built.initialize()
    return built


def _lines(text: str) -> list[tuple[str, int | None, int | None]]:
    result = DeterministicAtomicExtractor().extract(text, source_id="s.md")
    _assert_grounded(text, result)
    return [
        (c.content, c.source_range.start_line, c.source_range.end_line) for c in result.candidates
    ]


def _assert_grounded(text: str, result: AtomicExtractionResult) -> None:
    """The provider-path rule, applied to deterministic output.

    Every range is inside ``str.splitlines()`` of the input, the declared lines
    contain the content (whitespace-normalized, since a soft wrap joins with
    one space), and the offsets slice exactly that content back out.
    """

    physical = text.splitlines()
    for candidate in result.candidates:
        start, end = candidate.source_range.start_line, candidate.source_range.end_line
        assert start is not None and end is not None
        assert 1 <= start <= end <= len(physical), (candidate.content, start, end)
        excerpt = " ".join(line.strip() for line in physical[start - 1 : end])
        assert " ".join(candidate.content.split()) in " ".join(excerpt.split())
        lo, hi = candidate.source_range.start_offset, candidate.source_range.end_offset
        assert lo is not None and hi is not None
        assert " ".join(text[lo:hi].split()) == " ".join(candidate.content.split())
        assert candidate.evidence[0].source_range == candidate.source_range


# --- X-01 -------------------------------------------------------------------


def test_l2_x01_two_sentences_on_one_line_share_that_line() -> None:
    assert _lines("Service uses PostgreSQL. Workers require receipts.") == [
        ("Service uses PostgreSQL.", 1, 1),
        ("Workers require receipts.", 1, 1),
    ]


def test_l2_x01_blank_line_between_sentences() -> None:
    assert _lines("Service uses PostgreSQL.\n\nWorkers require receipts.") == [
        ("Service uses PostgreSQL.", 1, 1),
        ("Workers require receipts.", 3, 3),
    ]


def test_l2_x01_leading_blank_lines() -> None:
    assert _lines("\n\nService uses PostgreSQL.") == [("Service uses PostgreSQL.", 3, 3)]


def test_l2_x01_blank_lines_are_counted() -> None:
    text = "First fact is here.\n\n\nSecond fact is here.\n  \nThird fact is here."
    assert _lines(text) == [
        ("First fact is here.", 1, 1),
        ("Second fact is here.", 4, 4),
        ("Third fact is here.", 6, 6),
    ]


def test_l2_x01_markdown_items_keep_their_physical_lines() -> None:
    text = (
        "# Storage decisions\n"
        "\n"
        "The canonical store is PostgreSQL. Workers require receipts.\n"
        "- Projections are derived views\n"
        "- Receipts are append-only records\n"
        "* Exports require a digest\n"
        "1. Rollback keeps the ledger\n"
    )
    assert _lines(text) == [
        ("# Storage decisions", 1, 1),
        ("The canonical store is PostgreSQL.", 3, 3),
        ("Workers require receipts.", 3, 3),
        ("- Projections are derived views", 4, 4),
        ("- Receipts are append-only records", 5, 5),
        ("* Exports require a digest", 6, 6),
        ("1. Rollback keeps the ledger", 7, 7),
    ]


def test_l2_x01_crlf_and_cr_line_breaks_match_splitlines() -> None:
    assert _lines("A first sentence.\r\n\r\nWorkers require receipts.") == [
        ("A first sentence.", 1, 1),
        ("Workers require receipts.", 3, 3),
    ]
    assert _lines("A first sentence.\r\rWorkers require receipts.") == [
        ("A first sentence.", 1, 1),
        ("Workers require receipts.", 3, 3),
    ]


def test_l2_x01_rejected_fragment_names_its_physical_line() -> None:
    result = DeterministicAtomicExtractor().extract(
        "Service uses PostgreSQL.\n\nOk.", source_id="s.md"
    )
    assert result.rejected_items == ("source lines 3-3: below minimum length",)


def test_l2_x01_coordinates_match_the_untouched_input_and_digest_is_unchanged() -> None:
    text = "Alpha uses beta. Gamma requires delta.\n\n\tEpsilon is zeta!  Eta prefers theta?\n"
    result = DeterministicAtomicExtractor().extract(text, source_id="s.md")
    _assert_grounded(text, result)
    assert len(result.candidates) == 4
    assert result.source_digest == hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- X-06 -------------------------------------------------------------------


def test_l2_x06_hard_wrapped_sentence_is_one_candidate_spanning_its_lines() -> None:
    text = "The memory service uses\nPostgreSQL for canonical records."
    result = DeterministicAtomicExtractor().extract(text, source_id="s.md")
    _assert_grounded(text, result)
    assert [
        (c.content, c.source_range.start_line, c.source_range.end_line) for c in result.candidates
    ] == [("The memory service uses PostgreSQL for canonical records.", 1, 2)]
    assertion = result.candidates[0].assertion
    assert assertion is not None
    assert (assertion.subject, assertion.predicate, assertion.object) == (
        "The memory service",
        "uses",
        "PostgreSQL for canonical records",
    )


def test_l2_x06_paragraph_boundaries_still_split() -> None:
    text = (
        "Workers require\n"
        "   signed receipts. The ledger is\n"
        "append-only.\n"
        "\n"
        "## Projections are derived\n"
        "- Items are separate facts\n"
        "  wrapped onto two lines.\n"
        "- Second item stands alone\n"
        "```\n"
        "service = uses(postgres)\n"
        "workers = require(receipts)\n"
        "```\n"
        "Closing text follows the fence.\n"
    )
    assert _lines(text) == [
        ("Workers require signed receipts.", 1, 2),
        ("The ledger is append-only.", 2, 3),
        ("## Projections are derived", 5, 5),
        ("- Items are separate facts wrapped onto two lines.", 6, 7),
        ("- Second item stands alone", 8, 8),
        ("service = uses(postgres)", 10, 10),
        ("workers = require(receipts)", 11, 11),
        ("Closing text follows the fence.", 13, 13),
    ]


# --- X-02 / X-03 (D1) -------------------------------------------------------


LONG_SENTENCE = (
    "The canonical memory service requires every distilled sentence to carry exact "
    "source evidence, a content digest, a namespace grant, an admission verdict and "
    "an append-only receipt before any projection target may observe the record at all."
)


def test_l2_x02_long_sentence_is_written_and_the_run_returns_a_receipt(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    assert len(LONG_SENTENCE) > 230
    receipt = SourceDistiller(service).distill_text(
        principal,
        f"Workers require receipts.\n{LONG_SENTENCE}",
        source_id="long.md",
        namespace="repo-a",
    )
    assert receipt.status.value == "complete"
    assert receipt.candidate_count == 2
    assert receipt.written_count == 2
    keys = {item.idempotency_key for item in receipt.write_receipts}
    assert all(key.startswith("distill:v2:") and len(key) == 75 for key in keys)
    stored = {record.content for record in service.store.list_records("tenant-a", "repo-a")}
    assert LONG_SENTENCE in stored


def test_l2_x02_d1_key_is_namespace_digest_and_normalized_sentence_only(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    text = "Service uses PostgreSQL. Workers require receipts."
    receipt = SourceDistiller(service).distill_text(
        principal, text, source_id="s.md", namespace="repo-a"
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    expected = (
        "distill:v2:"
        + hashlib.sha256(f"repo-a|{digest}|workers require receipts.".encode()).hexdigest()
    )
    assert receipt.write_receipts[1].idempotency_key == expected


def test_l2_x03_key_carries_no_line_coordinates(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    """The same sentence at a different line of the same source keeps its key."""

    class Shifted:
        name = "shifted-test/v1"

        def __init__(self, line: int) -> None:
            self.line = line

        def extract(self, text: str, *, source_id: str) -> AtomicExtractionResult:
            base = DeterministicAtomicExtractor().extract(text, source_id=source_id)
            moved = tuple(
                c.model_copy(
                    update={"source_range": SourceRange(start_line=self.line, end_line=self.line)}
                )
                for c in base.candidates
            )
            return base.model_copy(update={"candidates": moved})

    text = "Workers require receipts."
    first = SourceDistiller(service, Shifted(1)).distill_text(
        principal, text, source_id="s.md", namespace="repo-a"
    )
    second = SourceDistiller(service, Shifted(7)).distill_text(
        principal, text, source_id="s.md", namespace="repo-a"
    )
    assert first.write_receipts[0].idempotency_key == second.write_receipts[0].idempotency_key
    assert second.write_receipts[0].status is WriteStatus.DUPLICATE


def test_l2_x02_unbuildable_candidate_is_rejected_and_the_run_completes(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    """A candidate MemoryWriteRequest refuses is named; later candidates still write."""

    class WithUnbuildable:
        name = "unbuildable-test/v1"

        def extract(self, text: str, *, source_id: str) -> AtomicExtractionResult:
            base = DeterministicAtomicExtractor().extract(text, source_id=source_id)
            first, second = base.candidates
            # Inferred confidence with no evidence: MemoryWriteRequest refuses it.
            broken = AtomicMemoryCandidate(
                content=first.content,
                memory_class=first.memory_class,
                confidence=Confidence(score=0.5, method=ConfidenceMethod.INFERRED),
                evidence=(),
                source_range=first.source_range,
            )
            return base.model_copy(update={"candidates": (broken, second)})

    receipt = SourceDistiller(service, WithUnbuildable()).distill_text(
        principal,
        "Service uses PostgreSQL.\nWorkers require receipts.",
        source_id="s.md",
        namespace="repo-a",
    )
    assert receipt.status.value == "partial"
    assert receipt.written_count == 1
    assert receipt.rejected_count == 1
    assert len(receipt.write_receipts) == 1
    assert receipt.rejected_items[0].startswith(
        "candidate 1 (source lines 1-1): write request invalid:"
    )


# --- X-04 -------------------------------------------------------------------


def test_l2_x04_dry_run_reports_no_writes_and_stores_nothing(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    receipt = SourceDistiller(service).distill_text(
        principal, "Workers require receipts.", source_id="s.md", namespace="repo-a", dry_run=True
    )
    assert receipt.dry_run is True
    assert receipt.written_count == 0
    assert receipt.candidate_count == 1
    assert service.store.list_records("tenant-a", "repo-a") == []


def test_l2_x04_replay_counts_duplicates_not_writes(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    text = "Service uses PostgreSQL. Workers require receipts."
    distiller = SourceDistiller(service)
    first = distiller.distill_text(principal, text, source_id="s.md", namespace="repo-a")
    replay = distiller.distill_text(principal, text, source_id="s.md", namespace="repo-a")
    assert (first.written_count, first.duplicate_count, first.dry_run) == (2, 0, False)
    assert (replay.written_count, replay.duplicate_count) == (0, 2)
    assert len(service.store.list_records("tenant-a", "repo-a")) == 2


# --- X-05 -------------------------------------------------------------------


class _Provider:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items

    def extract(self, text: str) -> list[dict[str, Any]]:
        del text
        return self.items


def _provider(items: list[dict[str, Any]], text: str) -> AtomicExtractionResult:
    return EvidenceBoundProviderExtractor(_Provider(items)).extract(text, source_id="s.md")


def test_l2_x05_fragment_inverting_the_sentence_is_not_grounded() -> None:
    result = _provider(
        [{"content": "deploy on Friday", "start_line": 1, "end_line": 1}],
        "Never deploy on Friday.",
    )
    assert result.candidates == ()
    assert "not grounded" in result.rejected_items[0]


def test_l2_x05_whole_sentence_and_whole_clause_are_grounded() -> None:
    text = "Never deploy on Friday, because rollbacks are slow. Workers require receipts."
    result = _provider(
        [
            {"content": "Never deploy on Friday", "start_line": 1, "end_line": 1},
            {"content": "workers   require receipts.", "start_line": 1, "end_line": 1},
            {"content": text, "start_line": 1, "end_line": 1},
            {"content": "rollbacks are slow", "start_line": 1, "end_line": 1},
            {"content": "because rollbacks", "start_line": 1, "end_line": 1},
        ],
        text,
    )
    assert [c.content for c in result.candidates] == [
        "Never deploy on Friday",
        "workers   require receipts.",
        text,
    ]
    assert len(result.rejected_items) == 2
    assert all("not grounded" in item for item in result.rejected_items)


def test_l2_x05_provider_assertion_is_replaced_by_the_derived_one() -> None:
    result = _provider(
        [
            {
                "content": "Workers require receipts.",
                "start_line": 1,
                "end_line": 1,
                "assertion": {"subject": "Workers", "predicate": "forbid", "object": "receipts"},
            },
            {
                "content": "Service uses PostgreSQL.",
                "start_line": 2,
                "end_line": 2,
                "assertion": {"subject": "service", "predicate": "uses", "object": "PostgreSQL"},
            },
            {"content": "Operators like plain text", "start_line": 3, "end_line": 3},
        ],
        "Workers require receipts.\nService uses PostgreSQL.\nOperators like plain text",
    )
    assert [c.content for c in result.candidates] == [
        "Workers require receipts.",
        "Service uses PostgreSQL.",
        "Operators like plain text",
    ]
    first, second, third = (c.assertion for c in result.candidates)
    assert first is not None and second is not None
    assert (first.subject, first.predicate, first.object) == ("Workers", "requires", "receipts")
    assert (second.subject, second.predicate, second.object) == ("Service", "uses", "PostgreSQL")
    assert third is None
    assert result.rejected_items == (
        (
            "candidate 1: provider assertion discarded: differs from the assertion derived "
            "from the grounded content"
        ),
    )


def test_l2_x05_ungrounded_provider_assertion_never_persists(
    service: MemoryService, principal: MemoryPrincipal
) -> None:
    """Source says PostgreSQL; the provider asserts MongoDB. Nothing stores MongoDB."""

    extractor = EvidenceBoundProviderExtractor(
        _Provider(
            [
                {
                    "content": "Service uses PostgreSQL",
                    "start_line": 1,
                    "end_line": 1,
                    "assertion": {"subject": "Service", "predicate": "uses", "object": "MongoDB"},
                }
            ]
        )
    )
    receipt = SourceDistiller(service, extractor).distill_text(
        principal, "Service uses PostgreSQL", source_id="s.md", namespace="repo-a"
    )
    assert receipt.written_count == 1
    records = service.store.list_records("tenant-a", "repo-a")
    assert len(records) == 1
    assert "mongodb" not in records[0].model_dump_json().casefold()
    assert records[0].assertion is not None
    assert records[0].assertion.object == "PostgreSQL"


def test_l2_x05_provider_confidence_is_capped_below_deterministic() -> None:
    result = _provider(
        [
            {
                "content": "Workers require receipts.",
                "start_line": 1,
                "end_line": 1,
                "confidence": 0.99,
                "memory_class": "constraint",
            },
            {
                "content": "Workers require receipts",
                "start_line": 1,
                "end_line": 1,
                "confidence": 0.4,
            },
        ],
        "Workers require receipts.",
    )
    deterministic = DeterministicAtomicExtractor().extract(
        "Workers require receipts.", source_id="s.md"
    )
    assert PROVIDER_CONFIDENCE_CEILING < deterministic.candidates[0].confidence.score
    assert result.candidates[0].confidence.score == PROVIDER_CONFIDENCE_CEILING
    assert result.candidates[0].memory_class is MemoryClass.CONSTRAINT
    assert result.candidates[1].confidence.score == 0.4
