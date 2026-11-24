# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/extraction/atomic.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Evidence-bound atomic memory extraction."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from l9_graphite_memory.contracts import (
    Confidence,
    ConfidenceMethod,
    EvidenceKind,
    EvidenceRef,
    MemoryAssertion,
    MemoryClass,
    SourceRange,
)

# Clause boundaries a provider candidate may start or end on (X-05): sentence
# or clause punctuation followed by whitespace or the end, or a spaced dash.
_CLAUSE_SEPARATOR = re.compile(r"[.!?;:,]+(?=\s|$)|\s[\u2014\u2013-]\s")
_WHITESPACE = re.compile(r"\s+")
_TERMINAL_PUNCTUATION = ".!?;:,"
#: Deterministic sentence extraction scores 0.85. A provider chooses its own
#: score, so it is held strictly below that: a model never outranks the
#: evidence-preserving baseline by asserting more confidence.
PROVIDER_CONFIDENCE_CEILING = 0.80
_ASSERTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"^(?P<subject>.+?)\s+(?:is|are|was|were)\s+(?P<object>.+)$", re.IGNORECASE),
        "is",
    ),
    (re.compile(r"^(?P<subject>.+?)\s+prefers?\s+(?P<object>.+)$", re.IGNORECASE), "prefers"),
    (re.compile(r"^(?P<subject>.+?)\s+uses?\s+(?P<object>.+)$", re.IGNORECASE), "uses"),
    (re.compile(r"^(?P<subject>.+?)\s+requires?\s+(?P<object>.+)$", re.IGNORECASE), "requires"),
)


class AtomicMemoryCandidate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    content: str = Field(min_length=1, max_length=8_000)
    memory_class: MemoryClass
    assertion: MemoryAssertion | None = None
    confidence: Confidence
    evidence: tuple[EvidenceRef, ...]
    source_range: SourceRange
    metadata: dict[str, Any] = Field(default_factory=dict)


class AtomicExtractionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    source_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    candidates: tuple[AtomicMemoryCandidate, ...] = ()
    rejected_items: tuple[str, ...] = ()
    extractor: str


_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s|$)")
_FENCE = re.compile(r"^\s{0,3}(?:```|~~~)")


def _physical_lines(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` character offsets of each line, matching ``str.splitlines``.

    Line breaks are ``\n``, ``\r\n`` and ``\r``; ``end`` excludes the break.
    """

    lines: list[tuple[int, int]] = []
    cursor = 0
    for match in _LINE_BREAK.finditer(text):
        lines.append((cursor, match.start()))
        cursor = match.end()
    if cursor < len(text):
        lines.append((cursor, len(text)))
    return lines


def _blocks(text: str) -> list[list[int]]:
    """Group physical line indexes into paragraphs whose soft wraps join (X-06).

    A blank line, a markdown list item, a heading and a fenced-code boundary
    each end a paragraph. A heading is its own block; each line inside a fence
    is its own block, since code is not wrapped prose.
    """

    blocks: list[list[int]] = []
    current: list[int] = []
    in_fence = False

    def close() -> None:
        nonlocal current
        if current:
            blocks.append(current)
            current = []

    for index, (start, end) in enumerate(_physical_lines(text)):
        line = text[start:end]
        if _FENCE.match(line):
            close()
            in_fence = not in_fence
            blocks.append([index])
            continue
        if in_fence or not line.strip():
            close()
            if line.strip():
                blocks.append([index])
            continue
        if _HEADING.match(line):
            close()
            blocks.append([index])
            continue
        if _LIST_ITEM.match(line):
            close()
        current.append(index)
    close()
    return blocks


def _sentence_spans(text: str) -> list[tuple[str, int, int, int, int]]:
    """Sentences as ``(content, start_line, end_line, start_offset, end_offset)``.

    Coordinates come from character offsets in the untouched input, never from
    counting split fragments (X-01): lines are 1-based physical lines as
    ``str.splitlines`` numbers them, offsets index the original text with an
    exclusive end. Soft-wrapped lines of one paragraph are joined with a single
    space before sentence splitting, so a wrapped sentence is one candidate
    whose range spans every line it occupies (X-06).
    """

    lines = _physical_lines(text)
    spans: list[tuple[str, int, int, int, int]] = []
    for block in _blocks(text):
        # Joined paragraph text, with each joined character's original offset.
        joined: list[str] = []
        origin: list[int] = []
        for position, index in enumerate(block):
            start, end = lines[index]
            # A soft wrap is one space: the break and the indentation of the
            # continuation line fold away; the line's own text is untouched.
            while end > start and text[end - 1] in " \t":
                end -= 1
            if position:
                while start < end and text[start] in " \t":
                    start += 1
                joined.append(" ")
                origin.append(start)
            joined.extend(text[start:end])
            origin.extend(range(start, end))
        paragraph = "".join(joined)
        cursor = 0
        # "1. item": the marker's period is not a sentence end.
        marker = _LIST_ITEM.match(paragraph)
        cuts = [
            (m.start(), m.end())
            for m in _SENTENCE_END.finditer(paragraph, marker.end() if marker else 0)
        ]
        cuts.append((len(paragraph), len(paragraph)))
        for cut_start, cut_end in cuts:
            raw = paragraph[cursor:cut_start]
            stripped = raw.strip()
            if stripped:
                first = cursor + (len(raw) - len(raw.lstrip()))
                last = first + len(stripped) - 1
                start_offset, end_offset = origin[first], origin[last] + 1
                spans.append(
                    (
                        stripped,
                        _line_index(lines, start_offset) + 1,
                        _line_index(lines, end_offset - 1) + 1,
                        start_offset,
                        end_offset,
                    )
                )
            cursor = cut_end
    return spans


def _line_index(lines: list[tuple[int, int]], offset: int) -> int:
    low, high = 0, len(lines) - 1
    while low < high:
        middle = (low + high + 1) // 2
        if lines[middle][0] <= offset:
            low = middle
        else:
            high = middle - 1
    return low


def _normalize(value: str) -> str:
    return _WHITESPACE.sub(" ", value).strip().casefold()


def _unit_boundaries(excerpt: str) -> tuple[set[int], set[int]]:
    """Start and end offsets of every sentence or clause in a normalized excerpt."""

    starts: set[int] = set()
    ends: set[int] = set()
    cursor = 0
    pieces = [(match.start(), match.end()) for match in _CLAUSE_SEPARATOR.finditer(excerpt)]
    pieces.append((len(excerpt), len(excerpt)))
    for separator_start, separator_end in pieces:
        raw = excerpt[cursor:separator_start]
        if raw.strip():
            first = cursor + (len(raw) - len(raw.lstrip()))
            starts.add(first)
            ends.add(first + len(raw.strip()))
        cursor = separator_end
    return starts, ends


def _is_whole_unit(content: str, excerpt: str) -> bool:
    """Whether ``content`` is the excerpt or a run of its whole clauses/sentences.

    A casefolded substring is not grounding: "deploy on Friday" occurs inside
    "Never deploy on Friday." with the opposite meaning (X-05). The candidate
    must start and end on clause boundaries of the declared excerpt.
    """

    needle = _normalize(content).rstrip(_TERMINAL_PUNCTUATION).rstrip()
    haystack = _normalize(excerpt)
    if not needle:
        return False
    starts, ends = _unit_boundaries(haystack)
    position = haystack.find(needle)
    while position != -1:
        if position in starts and position + len(needle) in ends:
            return True
        position = haystack.find(needle, position + 1)
    return False


def _assertion_key(assertion: MemoryAssertion) -> tuple[str, str, str]:
    return (
        _normalize(assertion.subject or ""),
        _normalize(assertion.predicate or ""),
        _normalize(assertion.object or ""),
    )


class StructuredExtractionProvider(Protocol):
    """Provider returns JSON-compatible candidate dictionaries with source lines."""

    def extract(self, text: str) -> list[dict[str, Any]]: ...


class DeterministicAtomicExtractor:
    """Extract sentence-sized candidates without inventing missing content."""

    name = "deterministic-atomic/v1"

    @staticmethod
    def _classify(sentence: str) -> MemoryClass:
        lowered = sentence.casefold()
        if any(token in lowered for token in (" prefer ", " prefers ", " preference ", " likes ")):
            return MemoryClass.PREFERENCE
        if any(token in lowered for token in (" must ", " shall ", " never ", " required ")):
            return MemoryClass.CONSTRAINT
        if any(token in lowered for token in (" decided ", " decision ", " approved ")):
            return MemoryClass.DECISION
        if lowered.startswith("when ") and any(
            token in lowered for token in (" then ", ", do ", " should ")
        ):
            return MemoryClass.PROCEDURAL
        if any(token in lowered for token in (" observed ", " happened ", " occurred ")):
            return MemoryClass.EPISODIC
        return MemoryClass.SEMANTIC

    @staticmethod
    def _assertion(sentence: str) -> MemoryAssertion | None:
        cleaned = sentence.strip().rstrip(".!?")
        for pattern, predicate in _ASSERTION_PATTERNS:
            match = pattern.match(cleaned)
            if match:
                return MemoryAssertion(
                    subject=match.group("subject").strip(),
                    predicate=predicate,
                    object=match.group("object").strip(),
                )
        return None

    def extract(self, text: str, *, source_id: str) -> AtomicExtractionResult:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        candidates: list[AtomicMemoryCandidate] = []
        rejected: list[str] = []
        for sentence, start_line, end_line, start_offset, end_offset in _sentence_spans(text):
            if len(sentence) < 8:
                rejected.append(f"source lines {start_line}-{end_line}: below minimum length")
                continue
            source_range = SourceRange(
                start_line=start_line,
                end_line=end_line,
                start_offset=start_offset,
                end_offset=end_offset,
            )
            evidence = EvidenceRef(
                kind=EvidenceKind.SOURCE_EXCERPT,
                description=f"Exact source lines {start_line}-{end_line}",
                source_id=source_id,
                source_digest=digest,
                source_range=source_range,
            )
            candidates.append(
                AtomicMemoryCandidate(
                    content=sentence,
                    memory_class=self._classify(f" {sentence} "),
                    assertion=self._assertion(sentence),
                    confidence=Confidence(
                        score=0.85,
                        method=ConfidenceMethod.EXTRACTED,
                        evidence_count=1,
                        policy_version="atomic-extraction-confidence/v1",
                    ),
                    evidence=(evidence,),
                    source_range=source_range,
                    metadata={"extractor": self.name},
                )
            )
        return AtomicExtractionResult(
            source_id=source_id,
            source_digest=digest,
            candidates=tuple(candidates),
            rejected_items=tuple(rejected),
            extractor=self.name,
        )


class EvidenceBoundProviderExtractor:
    """Validate provider output and reject any candidate without exact source evidence."""

    name = "evidence-bound-provider/v1"

    def __init__(self, provider: StructuredExtractionProvider) -> None:
        self.provider = provider

    @staticmethod
    def _derived_assertion(
        data: object, content: str, *, index: int, rejected: list[str]
    ) -> MemoryAssertion | None:
        """The assertion derived from the grounded content, never the provider's.

        A provider assertion is not evidence: maintenance plans SUPERSEDE from
        assertions, so an ungrounded one ("Service uses MongoDB" beside a source
        saying PostgreSQL) would retire a correct record. The assertion is
        always ``DeterministicAtomicExtractor._assertion(content)``; a provider
        assertion that differs from it is discarded and named (X-05).
        """

        derived = DeterministicAtomicExtractor._assertion(content)
        if not data:
            return derived
        try:
            supplied = MemoryAssertion.model_validate(data)
        except ValidationError as exc:
            rejected.append(
                f"candidate {index}: provider assertion discarded: invalid ({exc.error_count()} "
                "error(s)); assertion derived from content"
            )
            return derived
        if _assertion_key(supplied) != (_assertion_key(derived) if derived else None):
            rejected.append(
                f"candidate {index}: provider assertion discarded: differs from the assertion "
                "derived from the grounded content"
            )
        return derived

    def extract(self, text: str, *, source_id: str) -> AtomicExtractionResult:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        candidates: list[AtomicMemoryCandidate] = []
        rejected: list[str] = []
        lines = text.splitlines()
        for index, item in enumerate(self.provider.extract(text), start=1):
            try:
                start_line = int(item["start_line"])
                end_line = int(item["end_line"])
                if start_line < 1 or end_line < start_line or end_line > max(1, len(lines)):
                    raise ValueError("source range is outside the input")
                content = str(item["content"]).strip()
                excerpt = "\n".join(lines[start_line - 1 : end_line]).strip()
                if not content or not _is_whole_unit(content, excerpt):
                    raise ValueError(
                        "candidate content is not grounded in the declared source range"
                    )
                memory_class = MemoryClass(str(item.get("memory_class", "semantic")))
                source_range = SourceRange(start_line=start_line, end_line=end_line)
                assertion = self._derived_assertion(
                    item.get("assertion"), content, index=index, rejected=rejected
                )
                confidence_score = min(
                    float(item.get("confidence", 0.7)), PROVIDER_CONFIDENCE_CEILING
                )
                candidates.append(
                    AtomicMemoryCandidate(
                        content=content,
                        memory_class=memory_class,
                        assertion=assertion,
                        confidence=Confidence(
                            score=confidence_score,
                            method=ConfidenceMethod.EXTRACTED,
                            evidence_count=1,
                            policy_version="provider-extraction-confidence/v1",
                        ),
                        evidence=(
                            EvidenceRef(
                                kind=EvidenceKind.SOURCE_EXCERPT,
                                description=f"Provider-grounded source lines {start_line}-{end_line}",
                                source_id=source_id,
                                source_digest=digest,
                                source_range=source_range,
                            ),
                        ),
                        source_range=source_range,
                        metadata={"extractor": self.name},
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                rejected.append(f"candidate {index}: {exc}")
        return AtomicExtractionResult(
            source_id=source_id,
            source_digest=digest,
            candidates=tuple(candidates),
            rejected_items=tuple(rejected),
            extractor=self.name,
        )
