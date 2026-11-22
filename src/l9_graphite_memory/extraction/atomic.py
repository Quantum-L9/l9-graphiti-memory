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

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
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


def _line_of(text: str, offset: int) -> int:
    """1-based physical line holding character ``offset`` of the untouched input."""

    return text.count("\n", 0, offset) + 1


def _sentence_spans(text: str) -> list[tuple[str, int, int]]:
    """Sentences with physical line coordinates taken from character offsets.

    Line numbers come from the offsets of each sentence in the original text,
    never from counting split fragments: the separator consumes newlines, so a
    fragment count drifts on two sentences sharing a line and on blank lines
    (X-01).
    """

    spans: list[tuple[str, int, int]] = []
    cursor = 0
    boundaries = [(match.start(), match.end()) for match in _SENTENCE.finditer(text)]
    boundaries.append((len(text), len(text)))
    for separator_start, separator_end in boundaries:
        raw = text[cursor:separator_start]
        stripped = raw.strip()
        if stripped:
            first = cursor + (len(raw) - len(raw.lstrip()))
            last = first + len(stripped) - 1
            spans.append((stripped, _line_of(text, first), _line_of(text, last)))
        cursor = separator_end
    return spans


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


def _grounded_term(term: str | None, excerpt: str) -> bool:
    if not term or not term.strip():
        return False
    pattern = r"(?<!\w)" + re.escape(_normalize(term)) + r"(?!\w)"
    return re.search(pattern, _normalize(excerpt)) is not None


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
        for sentence, start_line, end_line in _sentence_spans(text):
            if len(sentence) < 8:
                rejected.append(f"source lines {start_line}-{end_line}: below minimum length")
                continue
            source_range = SourceRange(start_line=start_line, end_line=end_line)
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
    def _grounded_assertion(
        data: object, excerpt: str, *, index: int, rejected: list[str]
    ) -> MemoryAssertion | None:
        """The provider's assertion only when every term occurs in the excerpt.

        An ungrounded or malformed assertion is dropped and named; the grounded
        content it accompanied is kept (X-05).
        """

        if not data:
            return None
        try:
            assertion = MemoryAssertion.model_validate(data)
        except ValidationError as exc:
            rejected.append(f"candidate {index}: assertion dropped: invalid assertion ({exc})")
            return None
        ungrounded = [
            name
            for name in ("subject", "predicate", "object")
            if not _grounded_term(getattr(assertion, name), excerpt)
        ]
        if ungrounded:
            rejected.append(
                f"candidate {index}: assertion dropped: "
                f"{', '.join(ungrounded)} not grounded in the declared source range"
            )
            return None
        return assertion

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
                assertion = self._grounded_assertion(
                    item.get("assertion"), excerpt, index=index, rejected=rejected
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
