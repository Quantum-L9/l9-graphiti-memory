# L9 Graphiti Memory: Layer 2 Deep Correctness Audit
Revision: `16491abad7e52f7d84f5a97c56101c314750d7cc` (main, release 3.1.0, #145). Governing law: AGENTS.md, ARCHITECTURE.md, docs/adr.

## Decision: INSUFFICIENT_EVIDENCE (capability-level: Retrieval CONDITIONAL_PASS, Graph Intelligence CONDITIONAL_PASS, Graph Projection CONDITIONAL_PASS, Extraction FAIL, Maintenance CONDITIONAL_PASS)
Source coverage was not complete and no runtime integration was executed. There is no evidence of canonical corruption or cross-tenant disclosure. Extraction persists incorrect provenance and can fail partway with no receipt. Erasure completeness has a demonstrable gap.

## Critical defects (P1)
- L2-001/002: Orphan Graphiti episodes when a lifecycle change races projection, so verified deletion can complete while the provider still holds a copy.
- L2-003: The deterministic extractor records wrong 'exact' source lines (reproduced).
- L2-004: The distiller's idempotency key exceeds 300 chars for sentences over about 200 chars, which aborts ingestion midway with no receipt (reproduced).
- L2-005: Provider grounding is a substring test, so negation-stripped fragments and invented assertions are admitted.
- L2-006: The 'X is Y' extraction combined with auto-SUPERSEDE retires distinct true facts.

## Verified strengths
- Retrieval rehydrates every projection hit under tenant, namespace, state and temporal filters, and never reports a failure as empty results.
- Graph intelligence enforces GraphScopeKey in Cypher and in the linker, uses read-only templates, binds canonical support, and returns typed FAILED/PARTIAL receipts.
- Graph intelligence has no dependency on Redis or the projection service; memory.search does not depend on graph intelligence.
- Maintenance goes through MemoryService (_admit / transition_lifecycle / link_conflicts) and is digest-idempotent.

## Highest-leverage fixes
WU-1 (outbox orphan obligations), WU-2 (distiller key and line ranges), WU-3/4 (extraction grounding and supersede eligibility), WU-5 (readiness honours projection_required).

## Unknowns
Store transaction code, lease defaults and renewal, ingestion/topology, curation/retention internals, and test assertions were not reviewed, and no PG, Neo4j or Graphiti runs were executed. See layer2_coverage.yaml.
Files: findings, dependency graph, integration map, projection/grounding/extraction/maintenance integrity, failure isolation, remediation, coverage, repro_extraction.py.
