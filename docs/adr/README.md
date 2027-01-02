<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/README.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-30
/L9_META -->

# Architecture Decision Records

This directory is the binding decision ledger for the v2 memory replatform. The implementation, tests, CI, migration tools, and operator documentation must agree with accepted ADRs.

## Decision rules

1. Accepted ADRs are contract law for this repository.
2. A code change that crosses an ADR boundary must update the ADR, tests, migration notes, and validation evidence in the same pull request.
3. Superseding decisions create a new ADR. Existing ADRs are not silently rewritten into a different conclusion.
4. Every ADR includes rollback conditions and executable validation expectations.

## Inventory

| ID | Decision | Status |
|---|---|---|
| ADR-001 | [Repository Role and Boundaries](ADR-001-repository-role-and-boundaries.md) | Accepted |
| ADR-002 | [Canonical Memory Service](ADR-002-canonical-memory-service.md) | Accepted |
| ADR-003 | [Memory Contract and Taxonomy](ADR-003-memory-contract-and-taxonomy.md) | Accepted |
| ADR-004 | [Bi-Temporal Semantics](ADR-004-bi-temporal-semantics.md) | Accepted |
| ADR-005 | [Provenance and Evidence](ADR-005-provenance-and-evidence.md) | Accepted |
| ADR-006 | [Namespace Authorization](ADR-006-namespace-authorization.md) | Accepted |
| ADR-007 | [Admission and Quarantine](ADR-007-admission-and-quarantine.md) | Accepted |
| ADR-008 | [Idempotency, Deduplication, and Supersession](ADR-008-idempotency-deduplication-and-supersession.md) | Accepted |
| ADR-009 | [Memory Promotion and Curation](ADR-009-memory-promotion-and-curation.md) | Accepted |
| ADR-010 | [Retention, Decay, and Pruning](ADR-010-retention-decay-and-pruning.md) | Accepted |
| ADR-011 | [Hydration and Context Budgeting](ADR-011-hydration-and-context-budgeting.md) | Accepted |
| ADR-012 | [Hybrid Retrieval Strategy](ADR-012-hybrid-retrieval-strategy.md) | Accepted |
| ADR-013 | [Transport Abstraction and Vendor Neutrality](ADR-013-transport-abstraction-and-vendor-neutrality.md) | Accepted |
| ADR-014 | [MCP Tool Contracts](ADR-014-mcp-tool-contracts.md) | Accepted |
| ADR-015 | [Failure and Degradation Policy](ADR-015-failure-and-degradation-policy.md) | Accepted |
| ADR-016 | [Secret and Credential Boundaries](ADR-016-secret-and-credential-boundaries.md) | Accepted |
| ADR-017 | [Hook and Agent Integration](ADR-017-hook-and-agent-integration.md) | Accepted |
| ADR-018 | [Outbox and Write Recovery](ADR-018-outbox-and-write-recovery.md) | Accepted |
| ADR-019 | [Observability and Evidence Receipts](ADR-019-observability-and-evidence-receipts.md) | Accepted |
| ADR-020 | [Package and Configuration Layout](ADR-020-package-and-configuration-layout.md) | Accepted |
| ADR-021 | [Testing and Adapter Conformance](ADR-021-testing-and-adapter-conformance.md) | Accepted |
| ADR-022 | [Release, Publishing, and Rollback](ADR-022-release-publishing-and-rollback.md) | Accepted |
| ADR-023 | [Legacy Migration and Compatibility](ADR-023-legacy-migration-and-compatibility.md) | Accepted |
| ADR-024 | [Memory Privacy, Consent, and Deletion](ADR-024-memory-privacy-consent-and-deletion.md) | Accepted |
| ADR-025 | [Storage Source of Truth and Backend Partitioning](ADR-025-storage-source-of-truth-and-backend-partitioning.md) | Accepted |
| ADR-026 | [TransportPacket Constellation Boundary](ADR-026-transportpacket-constellation-boundary.md) | Accepted |
| ADR-027 | [Semantic, Episodic, and Meta-Memory Ownership](ADR-027-semantic-episodic-and-meta-memory-ownership.md) | Accepted |
| ADR-028 | [Agent Checkpointing Boundary](ADR-028-agent-checkpointing-boundary.md) | Accepted |
| ADR-029 | [Temporal Coordinate Model](ADR-029-temporal-coordinate-model.md) | Accepted |
| ADR-030 | [RLS and Transaction-Scoped Authorization](ADR-030-rls-and-transaction-scoped-authorization.md) | Accepted |
| ADR-031 | [Reasoning Lineage versus Private Reasoning](ADR-031-reasoning-lineage-versus-private-reasoning.md) | Accepted |
| ADR-032 | [Performance SLOs and Partial Result Policy](ADR-032-performance-slos-and-partial-result-policy.md) | Accepted |
| ADR-033 | [Legacy Monolith Harvest and Rejection Record](ADR-033-legacy-monolith-harvest-and-rejection-record.md) | Accepted |
| ADR-034 | [Private Data, Fixtures, and Repository Hygiene](ADR-034-private-data-fixtures-and-repository-hygiene.md) | Accepted |
| ADR-035 | [Schema Registry and Upcasting](ADR-035-schema-registry-and-upcasting.md) | Accepted |
| ADR-036 | [Canonical Write Bypass Enforcement](ADR-036-canonical-write-bypass-enforcement.md) | Accepted |
| ADR-037 | [Configuration Authority and Drift Prevention](ADR-037-configuration-authority-and-drift-prevention.md) | Accepted |
| ADR-038 | [SDK, MCP, CLI, and HTTP Surface](ADR-038-sdk-mcp-cli-and-http-surface.md) | Accepted; hosted stdio door superseded by ADR-100 |
| ADR-039 | [Retrieval Planning and Tier Fusion](ADR-039-retrieval-planning-and-tier-fusion.md) | Accepted |
| ADR-040 | [Importance, Ranking, and Decay Policy](ADR-040-importance-ranking-and-decay-policy.md) | Accepted |
| ADR-041 | [LLM Extraction and Typed Failure Semantics](ADR-041-llm-extraction-and-typed-failure-semantics.md) | Accepted |
| ADR-042 | [Offline Source Ingestion](ADR-042-offline-source-ingestion.md) | Accepted |
| ADR-043 | [Package Wiring and Public API Governance](ADR-043-package-wiring-and-public-api-governance.md) | Accepted |
| ADR-044 | [Authority, Trust, Confidence, and Relevance Separation](ADR-044-authority-trust-confidence-and-relevance-separation.md) | Accepted |
| ADR-045 | [Procedural Synthesis Approval Boundary](ADR-045-procedural-synthesis-approval-boundary.md) | Accepted |
| ADR-046 | [Core Commit versus Asynchronous Enrichment](ADR-046-core-commit-versus-asynchronous-enrichment.md) | Accepted |
| ADR-047 | [Schema Migration and Legacy Record Compatibility](ADR-047-schema-migration-and-legacy-record-compatibility.md) | Accepted |
| ADR-048 | [Atomic Extraction and Evidence Binding](ADR-048-atomic-extraction-and-evidence-binding.md) | Accepted |
| ADR-049 | [Sensitive Profiles and Purpose-Bound Consent](ADR-049-sensitive-profiles-and-purpose-bound-consent.md) | Accepted |
| ADR-050 | [Phase-Lock Snapshot Verification](ADR-050-phase-lock-snapshot-verification.md) | Accepted |
| ADR-051 | [Explicit References and Lineage Replay](ADR-051-explicit-references-and-lineage-replay.md) | Accepted |
| ADR-052 | [Procedural Synthesis Worker and Approval Boundary](ADR-052-procedural-synthesis-worker-and-approval-boundary.md) | Accepted |
| ADR-053 | [Checkpoint Integrity Utility Boundary](ADR-053-checkpoint-integrity-utility-boundary.md) | Accepted |
| ADR-054 | [Strategy-Specific Hybrid Retrieval Receipts](ADR-054-strategy-specific-hybrid-retrieval-receipts.md) | Accepted |
| ADR-055 | [Canonical Ingress Write Recovery Queue](ADR-055-canonical-ingress-write-recovery-queue.md) | Superseded by ADR-070 |
| ADR-056 | [Recursive Harvest Convergence](ADR-056-recursive-harvest-convergence.md) | Accepted |
| ADR-057 | [Verified Deletion and Projection Erasure](ADR-057-verified-deletion-and-projection-erasure.md) | Accepted |
| ADR-058 | [Graphiti Repository Name and Graphite Package Compatibility](ADR-058-graphiti-repository-name-and-graphite-package-compatibility.md) | Accepted |
| ADR-059 | [Recursive Alignment Authority and Applicability](ADR-059-recursive-alignment-authority-and-applicability.md) | Accepted |
| ADR-060 | [Gate-Only Constellation Dispatch](ADR-060-gate-only-constellation-dispatch.md) | Accepted |
| ADR-061 | [Local Receipt Guard Boundary](ADR-061-local-receipt-guard-boundary.md) | Accepted |
| ADR-062 | [L9 Metadata and File Provenance](ADR-062-l9-meta-and-file-provenance.md) | Superseded by ADR-099 |
| ADR-063 | [Projection Manifest, Compiler, and Control-Plane Boundaries](ADR-063-projection-manifest-compiler-and-control-plane-boundaries.md) | Accepted |
| ADR-064 | [Cursor Client Instantiation and Proof Boundary](ADR-064-cursor-client-instantiation-and-proof-boundary.md) | Accepted; hosted stdio client superseded by ADR-100 |
| ADR-065 | [Active-Memory Deployment Identity](ADR-065-active-memory-deployment-identity.md) | Accepted |
| ADR-066 | [Secret-File Credential Resolution for Active-Memory Redis](ADR-066-secret-file-credential-resolution.md) | Accepted |
| ADR-067 | [Active-Memory Public SDK and External-Runtime Lifecycle](ADR-067-active-memory-public-sdk-and-lifecycle.md) | Accepted |
| ADR-068 | [Redis ACL Capability Contract for Active Memory](ADR-068-redis-acl-capability-contract.md) | Accepted |
| ADR-069 | [uv as Canonical Python Package Manager](ADR-069-uv-package-manager.md) | Accepted |
| ADR-070 | [Immediate Canonical Ingestion](ADR-070-immediate-canonical-ingestion.md) | Accepted |
| ADR-071 | [Operation Identity Versus Semantic Digest](ADR-071-operation-identity-versus-semantic-digest.md) | Accepted |
| ADR-072 | [Shared Canonical Store Backend](ADR-072-shared-canonical-store-backend.md) | Accepted |
| ADR-073 | [Leased Outbox Claims](ADR-073-leased-outbox-claims.md) | Accepted |
| ADR-074 | [Projection Retirement Lifecycle](ADR-074-projection-retirement-lifecycle.md) | Accepted |
| ADR-075 | [Scheduled Canonical Memory Maintenance](ADR-075-scheduled-canonical-memory-maintenance.md) | Accepted |
| ADR-076 | [Projection Retirement Capability Ceiling](ADR-076-projection-retirement-capability-ceiling.md) | Accepted |
| ADR-077 | [Canonical Store Backend Transition Safety](ADR-077-canonical-store-backend-transition-safety.md) | Accepted |
| ADR-078 | [Topology Publication Admission and Structured Source Locators](ADR-078-topology-publication-admission.md) | Accepted |
| ADR-079 | [Governed Write Phase-Lock Atomicity](ADR-079-governed-write-phase-lock-atomicity.md) | Accepted |
| ADR-080 | [Automated Quarantine Review](ADR-080-automated-quarantine-review.md) | Accepted |
| ADR-081 | [Canonical Conflict Links](ADR-081-canonical-conflict-links.md) | Accepted |
| ADR-082 | [Consumer Control-Plane Transport Parity](ADR-082-consumer-control-plane-transport-parity.md) | Accepted; signed-agent remote identity superseded by ADR-100 |
| ADR-083 | [Server-Side Local Authorization and One Class Vocabulary](ADR-083-server-side-local-authorization-and-one-class-vocabulary.md) | Accepted; hosted HMAC and bearer doors superseded by ADR-100 |
| ADR-084 | [Projection Runtime and Target-Aware Lifecycle](ADR-084-projection-runtime-and-target-aware-lifecycle.md) | Accepted |
| ADR-085 | [Tenant-Safe Graph Scope Key](ADR-085-tenant-safe-graph-scope-key.md) | Accepted |
| ADR-086 | [Graph Intelligence Port and Read-Only Neo4j Substrate](ADR-086-graph-intelligence-port-and-neo4j-substrate.md) | Accepted |
| ADR-087 | [Graph Intelligence Contracts, Receipts, and Evidence Binding](ADR-087-graph-intelligence-contracts-and-evidence-binding.md) | Accepted |
| ADR-088 | [Bounded Structural Graph Operations](ADR-088-bounded-structural-graph-operations.md) | Accepted |
| ADR-089 | [Stream-Only GDS Graph Analytics](ADR-089-stream-only-gds-graph-analytics.md) | Accepted |
| ADR-090 | [Graph Intelligence Public Surfaces and Observability](ADR-090-graph-intelligence-public-surfaces-and-observability.md) | Accepted |
| ADR-091 | [Graphiti Episode Identity and Live Qualification](ADR-091-graphiti-episode-identity-and-live-qualification.md) | Accepted |
| ADR-092 | [Graph Campaign Audit Remediation](ADR-092-graph-campaign-audit-remediation.md) | Accepted |
| ADR-093 | [Graph Intelligence V1 Closure](ADR-093-graph-intelligence-v1-closure.md) | Accepted |
| ADR-094 | [Product Topology and Release Governance](ADR-094-product-topology-and-release-governance.md) | Accepted |
| ADR-095 | [Structured Source Invalidation Lifecycle](ADR-095-structured-source-invalidation-lifecycle.md) | Accepted |
| ADR-096 | [Canonical Repository Corpus Authority Binding](ADR-096-canonical-repository-corpus-authority-binding.md) | Accepted |
| ADR-097 | [Active-Memory Runtime Composition and Full-Capability Readiness](ADR-097-active-memory-runtime-composition-and-full-capability-readiness.md) | Accepted |
| ADR-098 | [Remote MCP Transport and Signed-Agent HTTP Identity](ADR-098-remote-mcp-transport-and-signed-agent-http-identity.md) | Streamable HTTP retained; signed-agent identity superseded by ADR-100 |
| ADR-099 | [Retire the Repository File Inventory and L9_META Enforcement](ADR-099-retire-repository-inventory-and-l9-meta-enforcement.md) | Accepted |
| ADR-100 | [Native OAuth MCP Full Cutover](ADR-100-native-oauth-mcp-full-cutover.md) | Accepted |
| ADR-101 | [Derived Suite Validation Replaces the V-001 Pass-Count Pin](ADR-101-derived-suite-count-validation.md) | Accepted |
| ADR-102 | [OAuth Resource Server for the Streamable HTTP Transport](ADR-102-oauth-resource-server-for-streamable-http.md) | Proposed; accepted when merged by the decision owner |
| ADR-103 | [OAuth Actor Binding, Server-Verified Consent, and User-Only Subjects](ADR-103-oauth-actor-binding-and-user-subjects.md) | Proposed; accepted when merged by the decision owner |
| ADR-104 | [Core Repository Execution V2](ADR-104-core-repository-execution-v2.md) | Proposed; accepted when merged by the decision owner |
| ADR-105 | [Reviewed Remaining-Proof Classification in Release Evidence](ADR-105-reviewed-remaining-proof-classification-in-release-evidence.md) | Proposed; accepted when merged by the decision owner |
| ADR-106 | [Public Probe Bodies and Connection-Secret Redaction](ADR-106-public-probe-bodies-and-connection-secret-redaction.md) | Proposed; accepted when merged by the decision owner |
| ADR-107 | [Derived L9 Repository Grant Token](ADR-107-derived-l9-repository-grant-token.md) | Proposed; accepted when merged by the decision owner |
| ADR-108 | [Envelope-Bound Hook Principal Over Client Credentials](ADR-108-envelope-bound-hook-principal.md) | Proposed; accepted when merged by the decision owner |
| ADR-109 | [Hook-Written Continuations Append; Supersession Stays With MAINTAIN](ADR-109-hook-continuation-supersession.md) | Accepted (2026-12-11) |
| ADR-110 | [Reuse Attribution Dimensions](ADR-110-reuse-attribution-dimensions.md) | Proposed; accepted when merged by the decision owner |
| ADR-111 | [Organization Namespace](ADR-111-organization-namespace.md) | Accepted (2026-12-12); amends ADR-006 and ADR-107 |

## Pending target amendments (Memory 3.0.0)

Dated amendments append to an ADR without rewriting its original decision;
a later amendment that changes an earlier one says which statement it
supersedes. Each ADR keeps its `Accepted` status for the decision it
originally made. The amendments below describe the Memory 3.0.0 target: one
`MemoryService` hosted on the operator's Hetzner C1 environment, reached by
authorized agents over authenticated HTTPS MCP, backed by a new, empty
PostgreSQL database. The target is not deployed. Its transport exists as the
ADR-098 candidate (PR #94, source version 2.7.0, unmerged at 2026-10-14).
ADR-100 (2026-10-27) supersedes the hosted Memory stdio, signed-agent HMAC,
and static-bearer provisions of that target. The hosted contract is
OAuth-only native MCP Streamable HTTP. That service is not deployed, and the
Auth0 tenant proof is not part of this record.

| Date | ADR | Amendment | Status |
|---|---|---|---|
| 2026-10-13 | ADR-038 | Remote agent transport target | target; release statement superseded 2026-10-14 |
| 2026-10-14 | ADR-038 | 3.0.0 release identity; disposition of the 2026-10-13 open items; proof owed | target; transport candidate exists |
| 2026-10-13 | ADR-083 | Proposed remote per-request trust boundary | requirement |
| 2026-10-14 | ADR-083 | Mechanism selected by ADR-098; bounded credential replay; admin-grant requirement not enforced in code; key and grant provisioning owed | requirement partly met; admin guard implemented in candidate |
| 2026-10-14 | ADR-083 | Administrator-grant guard implemented in the candidate (`5507d38`): signed-agent grants with `is_admin` refused at startup; bearer-mode, Tier-3 local and stdio agent door not covered | guard implemented in candidate; re-proof on 3.0.0 bytes owed |
| 2026-10-13 | ADR-082 | Semantic parity is not protocol conformance | requirement |
| 2026-10-14 | ADR-082 | Five separate proof obligations and the candidate's evidence | partial; four lifecycle operations and full receipt shapes on PostgreSQL unproven over HTTP; cross-process PostgreSQL sharing proven |
| 2026-10-13 | ADR-064 | Local stdio probe is not remote HTTP proof | applicability note |
| 2026-10-14 | ADR-064 | Remote consumer adoption is consumer-owned (policy, refresh, keys) | applicability note |
| 2026-10-13 | ADR-094 | Hosted remote consumption versus the accepted `dependency` topology | open |
| 2026-10-14 | ADR-094 | Discrepancy at `.github@976eedb`, candidates A and B, owners, the operator decision needed | open; topology unchanged |
| 2026-10-15 | ADR-094 | Classification settled by `.github` v3.21.0 (`d4397e5`): topology claims `l9.product-kind-exception/memory-hosted-service@1`; remote MCP Streamable HTTP consumption, product-owned service runtime, `service_admitted` declared; release floor 3.0.0 | settled; topology reissued, admission pending |
| 2026-10-15 | ADR-022 | Publication requires the exact-release admission receipt from the default branch (version, source, wheel and sdist sha256); the `release` environment approval is not admission; 2.6.0 sdist was published unadmitted | enforced in publish.yml |
| 2026-10-14 | ADR-098 | Candidate status, release identity, replay and admin limits | candidate |
| 2026-10-15 | ADR-094 | Topology reissued without `generated_surfaces` after ADR-099 retired the root inventory; ProductManifest regenerated | reissued; admission pending |
| 2026-10-16 | ADR-082 | Memory-owned remote consumer: `RemoteMemoryClient` and `l9-memory --remote-url` / `L9_MEMORY_REMOTE_URL` carry every lifecycle operation over `memory-remote-mcp/v1` as the signed agent, with local receipts and exit codes and no local fallback; four owed lifecycle operations and PostgreSQL receipts now exercised over HTTP; remote distillation blocked | implemented; consumer adoption is consumer-owned |
| 2026-10-16 | ADR-098 | Administrator-only tools (`memory.distill`, `memory.bootstrap`) unreachable over HTTP for a signed agent; the client refuses them | restatement of existing invariants |
| 2026-10-27 | ADR-100 | Supersede hosted Memory stdio, signed-agent HMAC, and static bearer; retain Streamable HTTP under Auth0 | decision accepted; code removal and Auth0 tenant proof are not in this record |
| 2026-10-27 | ADR-100 | Publish the resource identifier `https://memory.quantumaipartners.com/mcp` as the Auth0 audience | identifier only; issuer domain, client ids, and the live PKCE receipt remain unbound |
| 2026-11-13 | ADR-102 | `http_auth_mode=oauth` resource server: issuer-key signature, exact issuer, Memory audience, one `/mcp` endpoint, RFC 9728 metadata, subject-keyed grants; receipt tool added | merged on `main` (#113); live PKCE receipt passed six of six checks against the live Auth0 tenant and a local server (issue #108 comment 6862806068, 2026-11-13T19:25:56Z, receipt sha256 `8e0eeb4ed9cb8853b71e448cc38b0ea0fd801372eddc04b2d3f39e6f671b02ad`); hosted carrier pinned to OAuth in `.l9/deployment.yaml` and the Dockerfile entrypoint (#121, in #117); OAuth writes admitted only through ADR-103 actor bindings (#119); no hosted 3.0.0 deployment exists and the production tenant path has not been exercised against a deployed service |
| 2026-11-13 | ADR-103 | OAuth actor from an operator binding for the verified (subject, client id) pair; client id carried as `oauth_client_id`; consent from the verified subject is server explicit evidence; user-less (client-credentials) tokens refused | merged on `main` (#119, in #113); hosted carrier pinned to OAuth (#121, in #117); its tests use no live tenant, and no binding has been exercised against a deployed service, because no hosted 3.0.0 deployment exists |
| 2026-11-14 | ADR-104 | Core repository execution V2: `.l9/repo-workflow.json` (`l9.repo-execution/v2`, facade `make-v1`), root `Makefile` byte-equal to Core's generated facade, repository recipes in `Repo.mk`; alignment scan judges only this repository's files; bootstrapped uv on PATH for every phase; `repo-suite-base` resolves the ADR-101 merge-base without substituting `HEAD` | merged on `main` (#120); record proposed |
| 2026-12-11 | ADR-022 | A push adding one release receipt starts `release.yml` (version and admitted commit derived from the receipt and checked by `release_receipt_check.py`); after `verify` it calls `release-dispatch.yml` for the production container release as the repository bot; `release-container.yml` attaches `deployment-request.json` to the Release; the `release` environment stays by name, its reviewers are the owner's setting (supersedes the 2026-10-15 decision 4 as to the approval only) | proposed (MEM-AUTO-RELEASE) |
| 2026-11-14 | ADR-022 | One reproducible build recipe (`scripts/build_release_artifacts.sh`) for the admitted wheel and sdist: exactly pinned setuptools, canonical archives (sorted members, `SOURCE_DATE_EPOCH` times, normalised owners and modes, gzip mtime 0); all three build sites use it; the authority computes digests before the tag | proposed (#125) |
| 2026-11-14 | ADR-105 | Release evidence reads the reviewed remaining-proof classification (`release-work/remaining-proof-classification.json`): external findings B-001..B-005 stay recorded; `blocks_production_release` and `production_release_status` are computed from it, failing closed to `BLOCKED_ON_EXTERNAL_VALIDATION`; non-blocked status `ADMISSIBLE_WITH_ACCEPTED_RESIDUAL_RISK` | proposed (#127) |
| 2026-11-14 | ADR-106 | Unauthenticated `/healthz` and `/readyz` bodies are public allowlists (name, health and readiness booleans, stable reason code; no count, path, URL or exception text; store-down is 503); the full report only behind `/mcp` (`memory.health`); one redaction path for DSNs and connection errors; startup names `L9_MEMORY_POSTGRES_DSN` and the failure class, never the value; secret-shaped settings `repr=False` (U-011) | proposed (#129) |
| 2026-11-20 | ADR-093, ADR-097 | `ci.yml` splits into a PR lane (`validate`, `constellation-contract`) and a nightly lane (`graph-live`, `full-capability-live`), all on the org-locked Python 3.12, that skips a scheduled firing only when `main`'s HEAD already has a successful nightly run; a lookup failure runs it; the `warm_analytics` fixture defect behind the intermittent `graph-live` budget failures is repaired | proposed |
| 2026-12-11 | ADR-109 | Accepted by the Memory owner (Option A): hook- and relay-written continuations append without `supersedes`; supersession stays with MAINTAIN; consumers select the newest continuation per repository and task signature. The number was also used by a store-repair ADR (`a0806c1`, 2026-11-22) that `29a6c86` folded into ADR-039/ADR-072 amendments and removed, so ADR-109 is now unique on `main` | accepted |
| 2026-12-12 | ADR-039 | The 2026-12-08 MEM-I9 amendment (a truncated window is never proven-empty) is marked Accepted: shipped in #298, narrowed by #309 (MEM-I9b: a read that raised stamps `None`), released in 3.4.7 | accepted |
| 2026-12-12 | ADR-111 | Accepted by the Memory owner by merge of #332 (`28e89954`): agent and hook memory move to one organization namespace, `quantum-l9`; write tools require the repository (`owner/name`), stamped as `provenance.repository`; reads filter and report refused namespaces. Amends ADR-006 and ADR-107 | accepted |
| 2026-12-30 | ADR-093 | The nightly qualification reads the LLM key from Infisical at run time, with its own machine identity that may read that one key; the Actions secret copy is not used there | accepted on merge; waits for the operator to create the identity |
| 2026-12-30 | ADR-095 | Source invalidation covers the records Memory owns. Memory may cite a CEG or Topology fact by key and never decides whether it is current, retired or restored (Founder decision, CEG-DN-D1 Option C) | accepted; no code change |
| 2026-12-30 | ADR-078 | Scope observations stay refused for good; no plan of current-state facts is applied to the hosted service, where none was found; the adapter stays, offline only | accepted; no code change |

## Validation

Run:

```bash
python tools/assurance/validate_adrs.py
```

The validator requires a contiguous ADR-001 through ADR-111 ledger and all mandatory sections.
