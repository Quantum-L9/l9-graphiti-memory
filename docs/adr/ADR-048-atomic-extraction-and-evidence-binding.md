# ADR-048: Atomic Extraction and Evidence Binding

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-048-atomic-extraction-and-evidence-binding.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->


**Date:** 2026-07-22
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.1+

## Status

Accepted

## Context

Narrative episodes are useful source evidence but are poor independently retrievable facts. Earlier packs promised atomic extraction while leaving source ranges, rejection behavior, and provider-output grounding incomplete.

## Decision

Every distillation run produces atomic candidates with an exact source digest and source range. Deterministic extraction is the default. Provider-backed extraction is accepted only when every candidate is contained in its declared source lines. Rejected candidates remain visible in a typed distillation receipt.

## Alternatives Considered

- Store only the full narrative episode
- Trust provider-generated facts without source ranges
- Write extracted facts directly to a backend

## Rejected Alternatives

- Narrative-only storage weakens retrieval and conflict evaluation
- Ungrounded provider output cannot support confidence claims
- Direct writes bypass authorization, admission, and receipts

## Invariants

- Every extracted candidate has a source digest and range
- Provider candidates outside the declared excerpt are rejected
- Every admitted candidate enters through MemoryService
- An empty or failed extraction is distinguishable from zero valid facts

## Consequences

Positive: Atomic memory improves retrieval and conflict analysis

Negative: Extraction creates more records and requires idempotent source keys

## Security Impact

Source-bound evidence reduces fabricated-memory risk. Extraction does not grant authority to change identity or preferences.

## Migration Impact

Legacy narrative episodes remain valid source records. Atomic candidates are additive and reference their source evidence.

## Validation Requirements

- Deterministic extractor tests
- Provider grounding rejection tests
- Distillation receipt and idempotency tests

## Rollback Conditions

Disable distillation consumers and retain original source records; do not delete admitted atomic records without normal lifecycle controls.

## Supersedes / Superseded By

Implements the deferred portions of ADR-041 and ADR-042.

No later ADR supersedes this decision as of 2026-07-22.

## Amendment — coordinates, distill keys, receipt counts and the ingest root (2026-11-22)

Campaign layer2-memory-intelligence-repair-v1, lane X. Operator decisions D1
and D4 (2026-11-22). This amendment tightens the invariants above; it removes
none of them.

**Coordinates (X-01).** A deterministic candidate's `source_range` is the
physical line of its first and last character in the untouched input, derived
from character offsets against a line table that matches `str.splitlines()`
(`\n`, `\r\n`, `\r`). It is never a count of split fragments: the old
separator consumed newlines, so a fragment count mislabelled two sentences that
share a line and dropped blank lines. `start_offset` and `end_offset`
(exclusive) are populated from the same offsets. The source digest is
unchanged.

**Soft-wrapped prose (X-06).** Lines of one paragraph are joined with a single
space before sentence splitting, so a hard-wrapped sentence is one candidate
whose range spans every line it occupies. A blank line, a markdown list item, a
heading and a fenced-code boundary each end a paragraph; a heading and each
line inside a fence are their own unit, and a numbered-list marker's period is
not a sentence end. This lands with D1 so sources are re-keyed once.

**Distill idempotency key (D1, X-02, X-03).** The key is
`distill:v2:<sha256(namespace | source digest | normalized sentence)>`, where
the normalized sentence is whitespace-collapsed and casefolded. It is 75
characters whatever the sentence length, so it always fits
`MemoryWriteRequest.idempotency_key` (300), and it carries no line
coordinates, so correcting coordinates never re-keys a sentence. There is no
compatibility window: a source distilled under the `distill:<ns>:<digest>:<start>:<end>:<content>`
key yields one new record per sentence on its first re-run, and scheduled
maintenance dedupe merges those duplicates.

**A run always returns its receipt (X-02).** A candidate that
`MemoryWriteRequest` refuses is named in `rejected_items` and counted in
`rejected_count`; the run continues and returns its `DistillationReceipt`.
Earlier commits are never left without a receipt.

**Receipt counts (X-04).** `written_count` counts records the run stored:
`admitted` or `superseded` verdicts of a run that is not a dry run. A dry run
reports `written_count = 0` and `dry_run = true`. `duplicate_count`,
`quarantined_count` and `rejected_count` report verdicts whether or not the run
was a dry run. A quarantined record is stored but is not counted as written.
`MemoryService.write` receipt semantics are unchanged.

**Provider grounding (X-05).** A provider candidate's content must be the
declared excerpt or a run of whole sentences or clauses of it: a casefolded
substring is not grounding ("deploy on Friday" inside "Never deploy on
Friday."). A provider assertion is never stored: the candidate's assertion is always the
one the deterministic extractor derives from the grounded content, because
maintenance plans SUPERSEDE from assertions and an ungrounded provider
assertion (source "Service uses PostgreSQL", provider "Service uses MongoDB")
would retire a correct record. A provider assertion that is invalid or differs
from the derived one is discarded and named in `rejected_items`; the candidate
is kept.
Provider confidence is capped at 0.80, below the deterministic 0.85.

**Ingest root (D4, S-01).** `memory.distill` reads only files inside the
configured `distill_ingest_root` (`L9_MEMORY_DISTILL_INGEST_ROOT`). The
requested path, relative paths resolved against the root, is resolved through
symlinks and refused with `memory.distill refused: path outside ingest root`
unless it lies inside the resolved root. With no root configured the tool is
disabled (`memory.distill disabled: no ingest root configured`) for every
principal except a local stdio one (`local`, `stdio-local`,
`stdio-human-door`, `stdio-agent-assertion`); every other auth method,
including auth-disabled HTTP, is treated as remote. The local `l9-memory distill`
CLI does not read the setting.

Validation: `tests/regression/test_l2_x_extraction_integrity.py`,
`tests/regression/test_l2_x_distill_ingest_root.py`.
