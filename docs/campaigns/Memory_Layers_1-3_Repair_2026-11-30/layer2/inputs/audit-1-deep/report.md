# Layer 2 Memory Intelligence Deep Correctness Audit — bounded source review

## Bottom line
INSUFFICIENT_EVIDENCE for the complete intelligence layer. Three source-level extraction defects are established; extraction is not ready for unqualified correctness sign-off. This is not a complete execution of the supplied audit contract. No repository files were modified and no remediation implemented.

## Revision and authority
Repository: Quantum-L9/l9-graphiti-memory
Immutable revision: 16491abad7e52f7d84f5a97c56101c314750d7cc
Default branch observed: main. The latest default-branch commit query returned this SHA. Source reads were pinned to it; the public web README was not pinned and is not proof of current runtime behavior.
AGENTS.md protects MemoryService authority, server-derived identity, atomic evidence-bearing persistence and projection-only derived stores. docs/adr/README.md declares accepted ADRs binding. ADR-048 and ADR-087 were read completely. Other ADR references were inventoried but not individually adjudicated.
PostgreSQL is the user's target shared authority. The package also supports explicitly selected SQLite; that supported local mode is not an architectural defect.

## Confirmed defects
### L2-EXT-001 — P1_HIGH
The line cursor increments once per regex-split fragment; separators are discarded. The second sentence on line 1 is labeled line 2.

Owner: `src/l9_graphite_memory/extraction/atomic.py::DeterministicAtomicExtractor.extract`.

Correction: Derive physical line coordinates from offsets in the untouched input; preserve sentence boundaries and original digest.

### L2-EXT-002 — P1_HIGH
Content containment is checked, but assertion_data is only model-validated. SourceDistiller forwards it; MemoryService assigns it to the canonical record. AdmissionEngine does not check assertion entailment.

Owner: `src/l9_graphite_memory/extraction/atomic.py::EvidenceBoundProviderExtractor.extract`.

Correction: Keep source-contained content; derive structured assertions deterministically where supported or omit/reject unverified provider assertions. Do not add an LLM dependency.

### L2-EXT-003 — P2_MEDIUM
written_count counts every non-null receipt.record_id. MemoryService explicitly returns hypothetical record IDs on dry runs while committing nothing.

Owner: `src/l9_graphite_memory/extraction/distiller.py::SourceDistiller.distill_text`.

Correction: Report zero writes on dry runs; define replay/new-write/quarantine counts explicitly without changing admission semantics accidentally.

## Dependency architecture
SourceDistiller -> MemoryService.write -> _admit -> admission -> canonical commit.
MaintenanceService -> MemoryService._admit(MAINTAIN), transition_lifecycle, link_conflicts.
MemoryService -> RetrievalPlanner -> RecordStore plus optional active projection strategies.
GraphIntelligenceService -> namespace policy + canonical evidence linker + separate graph port.
Canonical events -> OutboxWorker -> target adapter -> provider locator/link.
Structural Neo4j reads and Graphiti projection transport are sibling concerns. RetrievalPlanner does not invoke GraphIntelligenceService. Therefore projection-enhanced retrieval is not evidence that structural graph intelligence participates in memory.search. Redis is composed separately; disabled active memory constructs null adapters. Configured dependency errors can still abort the shared composition root; do not call that accidental coupling without resolving configuration law.

## Retrieval
Planner, ranking and budget files read completely. Classifier and store queries not inspected. Visible defenses include authorized namespaces supplied to planner, canonical rehydration checks on projection-only IDs, lifecycle/time/class/tag/confidence filters, optional-provider failure records, and FAILED behavior on canonical-store failure. Ranking separates confidence, trust, relevance, importance and recency; hydration budgets select whole record contents. Candidate-window recall, store-side ACL/filter enforcement, historical-query semantics, serializer overhead and runtime degraded operation remain unverified. No relevance benchmark was executed.

## Projection
OutboxWorker and GraphitiProjection responses truncated, so neither counts as fully inspected. Visible code includes leased claims, lease-bound settlement, target-aware projection links, stable-locator requirements, before/after canonical lifecycle checks, retries and dead-letter status. Graphiti queued acceptance is not completed ingestion; pending_ingest is explicitly represented. Provider-side deduplication, timeout-after-acceptance, PostgreSQL rollback atomicity, lease fencing of external side effects and concurrent retire/reactivate races have no executed witnesses. Do not infer exactly-once delivery.

## Graph intelligence
Evidence linker read fully, graph service only partially. It checks provider groups, canonical tenant/namespace/ACTIVE support, supplied temporal constraints, and path edge identity/orientation. Rehydration errors clear returned results. ADR-087 explicitly classifies output advisory_projection. Referential support does not demonstrate semantic entailment; absence of entailment checking alone is not an ADR-087 contradiction. Actual Neo4j UUID mapping, static query templates, read-only guarantees and GDS cleanup were not inspected.

## Extraction
Both extraction files read fully. Admission engine and visible write-service path show no assertion-meaning comparison before assignment to MemoryRecord.assertion. The provider can attach unrelated structured meaning to source-contained prose. This is not an admission bypass: admission is called, but evidence checking of the structured payload is incomplete. Actual PostgreSQL persistence of the adversarial case was not reproduced. Deterministic source ranges and dry-run written counts are also defective.

## Maintenance
Planner and service read fully. Namespace MAINTAIN is checked before loading. Derived records use canonical admission, transitions use the service, and reconciliation uses link_conflicts. Planning reads a bounded snapshot with a recorded_at watermark. This is not proof of concurrent correctness: store-level checks, retained references outside the window, crash recovery and real lifecycle propagation remain unverified. No confirmed unauthorized-maintenance finding is asserted.

## Test evidence
Read assertions in test_atomic_extraction.py, test_dry_run_write_receipt.py and test_distillation_profiles_sdk.py. Existing extraction tests check presence of source ranges/digests but do not verify ranges against original physical lines. Existing provider test rejects invented content, not mismatched assertion meaning. Existing dry-run test establishes hypothetical IDs with no stored record, but does not test distillation written_count. These are gaps in the inspected tests, not a claim that no other repository test covers them.
No product tests, PostgreSQL transactions, Neo4j queries or provider outage scenarios were executed. Generated regression tests were syntax-checked only. Historical pass counts in commit messages are third-party claims, not independent audit results.

## Limits and readiness
All five capability areas sampled, not completely audited. Full-source census, nested instructions, open integration work, PostgreSQL implementation, Neo4j adapter/templates, transport and complete service files remain missing. No exact line ranges were obtained; register fields preserve UNKNOWN and provide exact paths/symbols/excerpts instead. Readiness for retrieval, projection, graph and maintenance is INSUFFICIENT_EVIDENCE; extraction has confirmed source-level defects and remains blocked. No independent canonical-foundation failure verdict is issued.

## Execution handoff
Use README.md and run_regressions.sh in this bundle. Tests target the actual product package at the pinned revision; they were not executed here. Then complete the missing census, read the uninspected contracts and implementations, and run real PostgreSQL and graph witnesses before changing layer-wide readiness. Fixes require a separate authorized implementation phase.
