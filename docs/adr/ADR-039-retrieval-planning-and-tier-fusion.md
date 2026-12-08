# ADR-039: Retrieval Planning and Tier Fusion

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-039-retrieval-planning-and-tier-fusion.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Later L9 code introduced a PipelineRouter for episodic, semantic, and procedural tiers with query rewriting. It still defaulted caller identity and hid some failures.

## Decision

Retrieval planning is deterministic first: authorized temporal canonical search, optional projection scores, class-aware ranking, and bounded hydration. Graph and semantic projection strategies execute independently and emit per-strategy receipts. Query rewriting and neural reranking remain optional future adapters that must provide the same evidence.

## Alternatives Considered

- Mandatory LLM query rewriting
- One global vector search
- Parallel tier services with independent authorization

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Authorization occurs before all retrieval
- Optional enrichers cannot widen result sets beyond canonical records without verification
- Each tier failure is reported

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Tier filter tests
- Projection fusion tests
- Future rewriter fault tests

## Rollback Conditions

Disable optional rewrite/rerank adapters and use canonical lexical-temporal ranking.

## Supersedes / Superseded By

Harvests PipelineRouter shape without its identity and failure defects.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment 2026-11-22 — Tag selection inside the canonical candidate window

Campaign `layer1-memory-repair-v1`, lane STO, finding F01. Everything above
stands; this amendment changes only where the tag selector is applied and how
the canonical candidate window is sized and reported.

**Defect.** The canonical stores cut their recency window over tenant,
namespace, state, class, confidence and time only. The tag selector (ADR-082)
and lexical relevance ran afterwards in the planner. The window was
`limit * 20` in SQLite and PostgreSQL but `limit * 10` in memory. One record
tagged `session_continuation` followed by 401 newer untagged records produced
zero hits for a tag-selected search, and no signal.

**Decision.**

- The tag selector is part of every store's predicate, applied before the
  window is cut. Every requested tag must be on the record: PostgreSQL
  `tags_json::jsonb @> $tags::jsonb`, SQLite `NOT EXISTS` over `json_each`, and
  in memory a set inclusion. That is the planner's own `_matches_tags` rule,
  which stays as a harmless second check.
- One window policy, `SEARCH_CANDIDATE_WINDOW_FACTOR = 20`, is defined once in
  `ports/record_store.py` and used by all three stores. The in-memory window
  therefore grows from `limit * 10` to `limit * 20`.
- `RecordStore.search_record_window` returns a `SearchCandidateWindow` with
  the records, the window size, and `truncated`. A store proves truncation by
  reading one row past the window; it never estimates. `search_records` keeps
  its list signature for existing callers.
- `SearchReceipt.candidate_window_truncated` carries the signal. It defaults to
  `False`, meaning not proven truncated, so existing serialized receipts still
  validate. Wiring the planner to `search_record_window` and populating the
  field belongs to the service lane.
- Lexical selection is **not** pushed into the stores. Relevance is the
  ranking policy's tokenizer (`[A-Za-z0-9_-]{2,}`, lowercased, plus assertion
  fields). Reproducing it in two SQL dialects would give lexical semantics a
  second owner, and case folding differs between Python, PostgreSQL
  collations and SQLite. A search whose window filled is instead reported as
  truncated, so an older lexical-only match beyond the window is disclosed,
  never silently lost. Projection hits outside the window are already re-read
  from canonical state.

**Invariants added.** A tag-selected record that matches every other
store-side selector is always inside the window, whatever the number of newer
untagged records. All stores use one window for one request.

**Validation.** `tests/regression/test_l1_sto_f01_search_window.py`, on the
in-memory, SQLite and PostgreSQL stores.

## Amendment 2026-12-08 — A truncated window is never proven-empty (MEM-I9)

**Status: Proposed.**

**Context.** Two gaps in the 2026-11-22 amendment, found by the memory-12-07-26
audit (MEM-AUDIT F1, F2):

- A search whose candidate window was full and that found no match ended
  `COMPLETE` with no hit. Consumers read that as proven-empty memory, although
  a match may lie beyond the window. Hydrate inherited the same status.
- `SearchReceipt.candidate_window_truncated` defaulted to `False`. So `False`
  meant either "the window was not full" or "nothing was reported".

**Decision.**

- When the window was truncated and the search returns no hit, the planner
  records `stores_failed["candidate-window"]` and reports `PARTIAL`. This is
  the existing `stores_failed` path that unreadable rows use (MEM-I8b). No new
  status or field. A truncated window that served hits keeps its status; the
  field still flags it.
- Hydrate carries that `PARTIAL` through and adds a warning naming the
  truncation to its existing `warnings`.
- `candidate_window_truncated` becomes `bool | None`, default `None`, meaning
  "not reported". The planner, the only producer, stamps an explicit `True` or
  `False` on every receipt, including `FAILED` and `DEFERRED` ones, whose
  status already says there is no answer.

**Compatibility.** The change is additive and backward-readable:

- Every receipt the planner produces carries a boolean on the wire, so a
  client built against `bool` still validates it.
- A receipt that lacks the field now reads as `None`, not `False`.
- A receipt that carries `False` still reads as `False`.

The one test that pinned the old default
(`test_search_receipt_truncation_defaults_to_not_truncated`, now
`..._not_reported`) was changed under CTO answer MEM-Q27.

**Validation.** `tests/unit/test_mem_i9_truncated_window.py`, on the in-memory,
SQLite and PostgreSQL stores.
