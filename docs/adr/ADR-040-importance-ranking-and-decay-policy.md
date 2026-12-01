# ADR-040: Importance, Ranking, and Decay Policy

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-040-importance-ranking-and-decay-policy.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-12-01
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Legacy code conflated source authority, role, confidence, importance, relevance, access, and recency. System messages were automatically treated as more important.

## Decision

RankingPolicy keeps lexical relevance, class priority, confidence, recency, access/importance metadata, and projection score as separate explainable factors. Policy version and factors are returned with each SearchHit. Authority is never a relevance multiplier.

## Alternatives Considered

- One opaque score from an embedding model
- Role-weighted importance
- Access count alone determines retention

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Every score is decomposable
- Weights are versioned
- Decay never changes source evidence

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Ranking factor tests
- Stable ordering fixtures
- Policy version receipt test

## Rollback Conditions

Select the prior policy version through configuration and re-run retrieval; records require no migration.

## Supersedes / Superseded By

Harvests ImportanceRecipe while rejecting authority conflation.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment 2026-12-01 — Class half-lives for decisions and constraints

`RetentionPolicy.class_half_life_days` gains `decision` and `constraint` at 730 days, and `RETENTION_POLICY_VERSION` moves from `memory-retention/v2` to `memory-retention/v3` (MEM-STATE-01 slice M-D).

**Context.** Before this amendment, both classes used the 120-day default. The recency factor (`RankingPolicy`) therefore halved a decision's weight every four months, so a two-year-old decision still in force ranked at under 2% recency weight against yesterday's episodic note. Decisions and constraints stay valid until something supersedes them. Their age alone says little about whether they still apply.

**Decision.**

| Class | Half-life (days) |
|---|---|
| `episodic` | 30 |
| `observation` | 60 |
| `insight` | 180 |
| `semantic`, `meta` | 365 |
| `decision`, `constraint` | 730 (was the 120-day default) |
| every other class | 120 (default) |

- Decay changes ranking weight only. Archive eligibility is unchanged: `decision` and `constraint` were already in `never_archive_classes` and stay there. Supersession, not age, retires them.
- Every score stays decomposable and names its policy version. Receipts produced after this change carry `memory-retention/v3`.

**Rollback.** Select the prior policy through configuration (`RetentionPolicy(class_half_life_days=...)`) and re-run retrieval. No record changes, and no store or schema change is involved.

**Validation.** `tests/unit/test_retention_half_life.py` covers the version, the 730-day half-lives, half weight at two years, archive protection unchanged, and every other class unchanged.
