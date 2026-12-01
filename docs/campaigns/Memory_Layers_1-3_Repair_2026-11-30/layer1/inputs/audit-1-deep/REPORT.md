# Layer 1 Mandatory Foundation Audit

## Executive correctness assessment

Decision: INSUFFICIENT_EVIDENCE. This is a bounded source audit, not completion of the requested exhaustive correctness qualification. Five source-proven defects were identified: two P1 and three P2. No unauthorized access, data corruption, PostgreSQL atomicity failure, or global startup failure was demonstrated. Those claims must not be inferred from absence of proof.

Repository: Quantum-L9/l9-graphiti-memory. Default-branch revision resolved through authenticated GitHub connector: `16491abad7e52f7d84f5a97c56101c314750d7cc`. Commit timestamp: 2026-11-21T20:18:24Z. Source package version: 3.1.0. This is a source revision, not verification of any deployed runtime.

## Scope and source coverage

Scope follows the user-supplied Layer 1 contract: Contracts, Authorization, Admission, MemoryService and PostgreSQL RecordStore. No remediation implemented, no repository state changed, no issue or PR created. Optional internals were not audited.

23 source/document/test files were read without visible truncation; two critical implementation files were returned only as truncated prefixes. Fully reading selected files does not establish full component coverage. See layer1_coverage.yaml. Exact numeric line ranges were not supplied by the connector and have NOT been invented. Every defect has immutable revision, source path, symbol anchors and excerpts; the bundled resolver computes line spans from the pinned Git objects. It has been syntax-checked, not run against the repository.

## Authority and architectural reconciliation

AGENTS.md protects MemoryService canonical ownership, server-derived identity, evidence-bearing atomic persistence, projection-only graph systems, and runtime write-capability enforcement. docs/adr/README.md identifies accepted ADRs as repository law. ADR-007 governs deterministic, versioned admission and quarantine. ADR-071 makes retry identity explicit rather than content-derived. ADR-072 explicitly allows SQLite for local operation while PostgreSQL is the shared backend. Architecture also identifies PostgreSQL for the hosted/shared target. [S11, S12, S15; full authority paths in coverage]

Therefore the audit selects PostgreSQL as requested without incorrectly declaring every SQLite code path an unauthorized fallback. The user's universal PostgreSQL hypothesis is narrower than the package's accepted multi-backend law. A hosted deployment must be checked against its deployment-specific authority; its live configuration was not inspected.

## Verified foundation architecture

Inspected write prefix: NamespacePolicy.evaluate -> normalize_candidate -> explicit-key lookup -> AdmissionEngine.evaluate -> rejection receipt or MemoryRecord/status/outbox assembly -> RecordStore.commit_write -> receipt. The normal write does not inline-call a projection provider. Commit exceptions other than the specialized IdempotencyConflict path are not swallowed in the inspected accepted-write block. This supports the intended separation but does not prove PostgreSQL commits correctly.

MemoryService constructor requires a projection abstraction as well as a store; a NullProjection/empty runtime allows infrastructure-free projection behavior in principle. Authorization and admission have default implementations. Broader helpers for retrieval, curation and lineage are also constructed: the real object graph is larger than five conceptual components. Its complete transitive import closure remains unverified.

## Demonstrated findings

| ID | Priority | Finding | Basis |
|---|---|---|---|
| L1-001 | P1 | A keyless write to a namespace of 254-300 characters generates an identity longer than the record's 300-character limit. | S01-S03 |
| L1-002 | P1 | Empty explicit keys pass request field bounds but are treated as absent by identity generation/lookup; receipts still mark identity supplied. | S01-S02, S11 |
| L1-003 | P2 | Injected admission policy versions are not copied into decisions, which report the global default instead. | S04-S06, S12 |
| L1-004 | P2 | Duplicate dry-run receipts bypass the dry-run warning helper. | S07, S13 |
| L1-005 | P2 | Whitespace/zero-width-only content normalizes empty, can receive an accepted engine verdict, then fails canonical record validation. | S02-S04, S08 |

P1 findings are bounded input/identity defects affecting essential operations, not proof that ordinary short-namespace writes universally fail. P2 findings concern decision integrity and failure semantics, not proven unauthorized storage. Exact triggers, consequences, smallest corrections and closure criteria are in layer1_findings.yaml.

## Contracts and authorization

Core records bound identity, namespace, content and digest fields. Request and canonical constraints are not fully aligned, as L1-001, L1-002 and L1-005 demonstrate. TemporalCoordinates checks interval order; MemoryWriteRequest performs timezone validation but does not itself enforce interval order, so another accepted-at-ingress/late-validation seam merits runtime testing. This is an investigation obligation, not an additional adjudicated finding.

NamespacePolicy selects action-specific grants using fnmatchcase and grants namespace authority to an administrative principal. Service write admission checks authorization before accepting a candidate; unauthorized decisions are rejected and may persist a receipt, not a canonical memory record. Rejection-audit persistence is not classified as an unauthorized canonical write. Full principal construction, transport verification, tenant confinement on every read/lifecycle operation, and alternate canonical entrypoints were not assessed completely. No authorization security PASS is issued.

ConsentGrant explicitly evaluates at request valid_from, and the implementation comments agree. Current-time versus historical consent policy must be resolved against the privacy ADRs before alleging a backdating bypass. No such vulnerability is asserted here.

## Admission and MemoryService

The engine is a pure policy decision component and MemoryService owns observed persistence orchestration. Ordinary accepted writes assemble lifecycle events and target-specific outbox intents before commit. Explicit-key duplicates and rejected candidates commit receipts with no new record unless dry-run. Duplicate-key commit races are intended to be resolved by reading the winning record after IdempotencyConflict. These are source-path observations, not executed transactional proof.

Construction initializes the store in build_store, then again through service.initialize. Optional construction is wrapped to close the store on error, but subsequent service construction/initialization is outside that cleanup block. Resource cleanup and repeated initialization cost are open lifecycle probes; resource leakage was not reproduced. Optional resources created before another factory fails are also an investigation target.

## PostgreSQL RecordStore contract conformance

The complete RecordStore protocol was inspected. Only the adapter prefix through initialization, connection management, serialization and part of phase-lock verification was returned. Its schema includes uniqueness on (tenant_id, namespace, idempotency_key), receipts, statuses, outbox, links, phase locks and structured selectors. Driver import is lazy; selected PostgreSQL requires a DSN. Schema initialization uses transaction-scoped advisory locking. These mechanisms are visible, but constraints plus helper transactions do not prove the unseen commit_write uses them correctly.

Main write/read/mutation bodies, error wrapping, actual rollback, concurrent retry, migration compatibility, server restart durability and ambiguous commit recovery remain UNRESOLVED. The conformance matrix does not mark these compliant. No PostgreSQL adapter defect is inferred merely from missing source.

## Optional infrastructure isolation

Factories have explicit none/null branches for projection, graph intelligence and active memory. Selected PostgreSQL has no observed exception fallback to SQLite. The write prefix queues projection work rather than making inline Graphiti calls. Full import isolation and functional continuity remain unproven because relevant import chains and runtime paths were not fully inspected or executed.

Readiness reports canonical, projection, graph, active_store and awareness_bus independently. An active projection target is treated required for aggregate readiness in the inspected code; graph and active-memory requirements are configurable. Aggregate readiness failure is not, by itself, evidence that canonical writes stopped. Each of the eight requested outage/isolation scenarios is recorded as NOT_EXECUTED.

## Test and runtime verification

Read test assertions in store conformance, shared-store conformance, and dry-run receipt suites; read tests/conftest.py. PostgreSQL parameterizations skip when L9_MEMORY_TEST_POSTGRES_DSN is absent. A passing suite with those skips would not qualify PostgreSQL.

Executed in the local artifact-building environment only: the transcribed exact operation-identity expression. Namespace lengths 253, 254 and 300 yield key lengths 300, 301 and 347. Two calls with an empty explicit key yield different generated identities, while `is not None` marks the key supplied. These witnesses validate the isolated expression, NOT the repository, Pydantic validation, a real MemoryService, or PostgreSQL. See evidence/isolated_expression_results.yaml.

Proposed regression file and evidence resolver were AST/syntax checked. Repository pytest, full release validation, PostgreSQL commits, restart/outage injection, installed-wheel validation and live authorization tests: NOT_EXECUTED. Reported test counts in repository commit messages were not adopted as audit results.

## Prioritized root-cause correction and validation

1. WU-01: bound generated operation keys and reject empty explicit keys consistently.
2. WU-02: bind decision policy identity to the evaluated policy.
3. WU-03: cover duplicate dry-runs with the receipt marker.
4. WU-04: enforce canonical minimum content after normalization.
5. WU-05: obtain untruncated implementations and execute PostgreSQL and optional-failure proof obligations.

Handoff units preserve canonical ownership and do not request optional-feature redesign. Proposed tests assert corrected behavior and may fail at this revision. They are not a remediation patch.

## Remaining material unknowns and conclusion

The requested PASS criteria require full mandatory-component inspection, real canonical persistence, PostgreSQL conformance, authorization proof and demonstrated optional isolation. This execution does not meet them. The decision is INSUFFICIENT_EVIDENCE, not PASS and not a blanket implementation FAIL. The five source findings remain actionable independently of the missing runtime proof. Resolve all numeric source lines and verify complete coverage before calling the audit exhaustive or closing any finding.
