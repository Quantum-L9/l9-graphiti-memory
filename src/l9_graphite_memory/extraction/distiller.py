# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/extraction/distiller.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Offline evidence-preserving source distillation through canonical writes."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from l9_graphite_memory.contracts import (
    MemoryPrincipal,
    MemoryWriteRequest,
    OperationStatus,
    Provenance,
    WriteReceipt,
    WriteStatus,
)
from l9_graphite_memory.services import MemoryService

from .atomic import AtomicExtractionResult, DeterministicAtomicExtractor

#: Version prefix of the distill idempotency key (D1, ADR-048 amendment 2026-11-22).
DISTILL_KEY_PREFIX = "distill:v2:"
_WHITESPACE = re.compile(r"\s+")
#: Verdicts under which ``MemoryService.write`` stores a new record.
_COMMITTING_STATUSES = frozenset({WriteStatus.ADMITTED, WriteStatus.SUPERSEDED})


def distill_idempotency_key(
    namespace: str, source_digest: str, content: str, repository: str | None = None
) -> str:
    """Fixed-length key for one distilled sentence of one source revision.

    ``distill:v2:<sha256(namespace | source digest | normalized sentence)>``:
    75 characters whatever the sentence length, and free of line coordinates,
    so a long sentence never overflows ``MemoryWriteRequest.idempotency_key``
    and a coordinate correction never re-keys a sentence (ADR-048 amendment 2026-11-22, D1).

    Since ADR-111 one organization namespace holds every repository, so the
    same text distilled for two repositories is two facts. When a repository is
    given it joins the digested material; without one the key is unchanged.
    """

    normalized = _WHITESPACE.sub(" ", content).strip().casefold()
    scope = f"{namespace}|{repository}" if repository else namespace
    material = f"{scope}|{source_digest}|{normalized}".encode()
    return DISTILL_KEY_PREFIX + hashlib.sha256(material).hexdigest()


class AtomicExtractor(Protocol):
    name: str

    def extract(self, text: str, *, source_id: str) -> AtomicExtractionResult: ...


class DistillationReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OperationStatus
    source_id: str
    source_digest: str
    namespace: str
    extractor: str
    candidate_count: int = Field(ge=0)
    # Records this run stored: ADMITTED or SUPERSEDED verdicts of a real run.
    # A dry run stores nothing, so it is always 0 there (X-04).
    written_count: int = Field(ge=0)
    # Verdict counts, reported whether or not the run was a dry run.
    duplicate_count: int = Field(default=0, ge=0)
    quarantined_count: int = Field(default=0, ge=0)
    rejected_count: int = Field(default=0, ge=0)
    dry_run: bool = False
    rejected_items: tuple[str, ...] = ()
    write_receipts: tuple[WriteReceipt, ...] = ()


class SourceDistiller:
    """Distill text into atomic candidates and submit every candidate to MemoryService."""

    def __init__(
        self,
        service: MemoryService,
        extractor: AtomicExtractor | None = None,
    ) -> None:
        self.service = service
        self.extractor = extractor or DeterministicAtomicExtractor()

    def distill_text(
        self,
        principal: MemoryPrincipal,
        text: str,
        *,
        source_id: str,
        namespace: str,
        repository: str | None = None,
        dry_run: bool = False,
    ) -> DistillationReceipt:
        result = self.extractor.extract(text, source_id=source_id)
        receipts: list[WriteReceipt] = []
        rejected_items = list(result.rejected_items)
        unbuildable = 0
        for index, candidate in enumerate(result.candidates, start=1):
            try:
                request = MemoryWriteRequest(
                    namespace=namespace,
                    memory_class=candidate.memory_class,
                    content=candidate.content,
                    assertion=candidate.assertion,
                    provenance=Provenance(
                        source="source-distillation",
                        source_id=source_id,
                        source_digest=result.source_digest,
                        source_range=candidate.source_range,
                        source_agent_id=principal.agent_id,
                        repository=repository,
                        tool="l9-memory distill",
                        extraction_method=result.extractor,
                    ),
                    evidence=candidate.evidence,
                    confidence=candidate.confidence,
                    tags=("distilled", "atomic"),
                    metadata=candidate.metadata,
                    idempotency_key=distill_idempotency_key(
                        namespace, result.source_digest, candidate.content, repository
                    ),
                    dry_run=dry_run,
                )
            except ValidationError as exc:
                # One unbuildable candidate must not abort the run after earlier
                # candidates committed: it is named and the run still returns
                # its receipt (X-02).
                unbuildable += 1
                rejected_items.append(
                    f"candidate {index} (source lines {candidate.source_range.start_line}-"
                    f"{candidate.source_range.end_line}): write request invalid: "
                    f"{exc.error_count()} error(s): "
                    + "; ".join(
                        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                        for error in exc.errors()
                    )
                )
                continue
            receipts.append(self.service.write(principal, request))
        rejected_writes = sum(receipt.status is WriteStatus.REJECTED for receipt in receipts)
        failed = rejected_writes + unbuildable
        status = (
            OperationStatus.FAILED
            if result.candidates and failed == len(result.candidates)
            else OperationStatus.PARTIAL
            if failed or rejected_items
            else OperationStatus.COMPLETE
        )
        return DistillationReceipt(
            status=status,
            source_id=source_id,
            source_digest=result.source_digest,
            namespace=namespace,
            extractor=result.extractor,
            candidate_count=len(result.candidates),
            written_count=0
            if dry_run
            else sum(receipt.status in _COMMITTING_STATUSES for receipt in receipts),
            duplicate_count=sum(receipt.status is WriteStatus.DUPLICATE for receipt in receipts),
            quarantined_count=sum(
                receipt.status is WriteStatus.QUARANTINED for receipt in receipts
            ),
            rejected_count=failed,
            dry_run=dry_run,
            rejected_items=tuple(rejected_items),
            write_receipts=tuple(receipts),
        )

    def distill_path(
        self,
        principal: MemoryPrincipal,
        path: str | Path,
        *,
        namespace: str,
        repository: str | None = None,
        dry_run: bool = False,
    ) -> DistillationReceipt:
        source = Path(path).expanduser().resolve()
        text = source.read_text(encoding="utf-8")
        return self.distill_text(
            principal,
            text,
            source_id=str(source),
            namespace=namespace,
            repository=repository,
            dry_run=dry_run,
        )
