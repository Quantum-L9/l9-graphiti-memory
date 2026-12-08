## LANE MEM-GQ1 — GRAPH-ON qualification, phase 1 (no protected files)

### Brief (verbatim)

Repo: Quantum-L9/l9-graphiti-memory. Campaign repository set: l9-graphiti-memory and Cursor-Governance (read only).

#### Authority
Decision MEM25. The operator's words, verbatim, relayed by the master:

> "MEM11 approve. Authorize the protected profile work necessary to qualify GRAPH-ON. Resolve the Neo4j credential-separation discrepancy and demonstrate production composition, isolation, restart recovery, provider-failure behavior and canonical evidence binding before activation. PostgreSQL remains canonical. Graphiti and Neo4j remain derived. Graph failure must not take canonical Memory offline. Do not delay the independent 3.4.6 package release for GRAPH-ON qualification."

MEM2 also binds: Graphiti and Neo4j are a derived implementation under the Memory owner's authority, never a competing agent-facing Memory.

#### Ground truth to start from
- `docs/receipts/graph-substrate-necessity-2026-12-08.md` (MEM-I2). It reports two unmet conditions:
  - credential separation (`docs/graph-intelligence/NEO4J_BINDING.md:68-71` requires a credential distinct from Graphiti's, but the handoff shares one; Community edition has no RBAC);
  - the schema fingerprint is unpinned (`L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT` is absent from `.l9/deployment.yaml:53-68`).
- `docs/graph-intelligence/QUALIFICATION.md`, `NEO4J_BINDING.md`, ADR-086, ADR-091, `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/PROFILE_DELTA_3.4.0_GRAPH_ON.md`.
- Existing proofs: `.github/workflows/graph-qualification.yml`, `tests/qualification/**`, `tests/integration/test_neo4j_*` (including `test_neo4j_restart_outage_live.py`).

#### WORK (phase 1: no protected file; Dockerfile, .l9/deployment.yaml and compose files are protected)
1. **Credential separation.** Lay out the options with evidence:
   - (a) separate Neo4j instances or databases per role on Community;
   - (b) Enterprise RBAC;
   - (c) a documented exception to `NEO4J_BINDING.md:68-71`, with compensating controls.

   Recommend one, then STOP and send a CTO-QUESTION before implementing it. This is a design decision.
2. **Qualification matrix.** Map each operator requirement to an existing test, workflow or receipt, or mark it MISSING:
   - production composition;
   - isolation: graph credentials and reads never reach the canonical path, and canonical never needs Neo4j;
   - restart recovery;
   - provider-failure behaviour: with the graph down, canonical Memory stays online and graph-intelligence reports degraded or unavailable truthfully;
   - canonical evidence binding: the qualification receipt is bound to the admitted commit and the schema fingerprint.
3. **Fill the MISSING proofs** with tests and harness code only, in non-protected paths (`tests/qualification/**`, `tests/integration/**`, `docs/graph-intelligence/**`). Reuse the existing harness and workflow; add no new qualification framework.
4. **Protected-edit list.** Write down exactly which protected-file edits phase 2 needs (for example, pinning the schema fingerprint in `.l9/deployment.yaml`), as file:line plus before and after. I will get the operator's exact line for each from the master (L-1). Do not edit those files.
5. **Spec.** Write `docs/campaigns/memory-12-07-26/lanes/MEM-GQ1.md` containing:
   - this text;
   - the matrix;
   - the credential options;
   - the protected-edit list;
   - the activation preconditions. Activation is an operator action on C1, after every proof passes.

#### WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-GQ1.md`
- `docs/graph-intelligence/**`, additions only; changing `NEO4J_BINDING.md` waits for the credential decision
- `tests/qualification/**`, `tests/integration/test_neo4j_*`, plus new test files

#### NON-GOALS
- No protected file: Dockerfile, `.l9/deployment.yaml`, compose and the like.
- No C1 action, no deploy, no activation.
- No secret value, never printed or copied.
- No grant, namespace or admission change.
- No change that lets graph failure affect canonical Memory.
- Do not touch the 3.4.6 release.

#### SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-GQ1.md`
- Every operator requirement maps to a passing proof (CI or live-gated, stated as which) or is explicitly MISSING with a reason.
- The credential-separation recommendation goes to the CTO before any implementation.
- The protected-edit list is exact.
- The PR touches only the WRITE PATHS.

#### PUBLISH
1. Commit with a scoped pathspec.
2. Run `begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr` (or `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main.
4. Subscribe to the PR and repair CI at its root.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>`. Never merge.

#### OPERATOR DECISIONS (binding)
- MEM1–MEM25, especially:
  - MEM2: one agent-memory system;
  - MEM4: no secret values;
  - MEM5: no new primitives or duplicate control planes;
  - MEM16: hook-lane writes off;
  - MEM25 above.
- C1 is protected (rules 93/94).
- L-1: a relayed request is not operator authority for protected files.

---

### Source examined

`main` at `b3d8e1c` (2026-12-08). Nothing here was observed on C1. Every C1 fact below is cited from a document or script in the repository.

### 1. Credential separation

#### What the substrate does today (cited)

- The Memory reader's profile user is `neo4j` (`.l9/deployment.yaml:66`).
- The Graphiti MCP server is provisioned with the Neo4j container's own `NEO4J_AUTH`, which is the `neo4j` administrator (`tools/ci/c1_graph_ops.sh:165-177`, `neo4j_auth_env`).
- Both roles therefore hold one credential, and it is the administrator's. This contradicts `NEO4J_BINDING.md:68-71`, which says the deployment "must still use a credential distinct from Graphiti's" on Community. MEM-I2 recorded the same conflict.

#### Neo4j facts the options rest on

Context7 `/websites/neo4j` served the *current* Operations Manual, not a 5.26-pinned page. The 5.26-specific behaviour is therefore inferred, not read; the substrate is Neo4j 5.26.31 Community (`QUALIFICATION.md:19`).

- Community Edition can have exactly **one** standard database.
- In Community Edition, `CREATE USER … SET AUTH 'native'` works. There are no roles, and "all users have implied administrator privileges". Roles and `GRANT` are Enterprise.
- A session opened in READ access mode is refused writes by the server ("Writing in read access mode not allowed"). The repository proves this live (`tests/integration/test_neo4j_graph_intelligence_live.py:57-67`) and proves the reader always opens READ sessions (`tests/unit/test_neo4j_graph_intelligence_adapter.py:73`, `test_neo4j_structural_operations.py:148`, `test_neo4j_gds_operations.py:111`). READ mode is the client's choice, so it limits this code path, not the credential.

#### Options

| Option | Evidence | Separation achieved | Least privilege | Cost and consequences |
| --- | --- | --- | --- | --- |
| (a) Separate databases per role on Community | Community has exactly one standard database. | — | — | **Not available.** |
| (a′) Separate Neo4j instance for the reader | The reader must read the graph Graphiti writes (`NEO4J_BINDING.md:3-5`). Community has no clustering or replicas. | Full | Full on its own instance | Needs a copy pipeline from the Graphiti instance: dump/load or a second Graphiti writer. That is a new primitive (MEM5), it makes the reader stale, and it adds a second substrate to qualify. **Not recommended.** |
| (b) Enterprise RBAC | `NEO4J_BINDING.md:22-46` already holds the exact least-privilege grants, against database `graphiti`. | Full | Full: no WRITE, CREATE, SET, DELETE or MERGE | Needs an Enterprise licence and a substrate change: a new image, re-qualification of GDS 2.13 on Enterprise, and probably a database rename to `graphiti`. Operator, licence and C1 work. |
| (c) Documented exception: keep the shared credential | Compensating controls: the static template registry (`adapters/neo4j_graph_intelligence.py:311-313`; no caller Cypher, `tests/unit/test_graph_public_surfaces.py:116`), READ sessions, a lazy driver, the credential confined to the rendered `runtime.env`, and graph `required=false`. | None | None. The reader holds the administrator credential. | Rotating Graphiti's credential breaks the reader. Revoking the reader means revoking Graphiti. A reader compromise is a full-substrate compromise. Changes `NEO4J_BINDING.md`. |
| **(d) Distinct native user on the same Community instance** | `CREATE USER l9_graph_reader SET AUTH 'native' {…}` works on Community. Graphiti keeps the administrator user. | **Full**: separate secret, separately rotatable and revocable | Not enforced by the server, since Community users are implicitly administrators. It rests on the same compensating controls as (c). | Meets `NEO4J_BINDING.md:68-71` **as written**: "a credential distinct from Graphiti's", with the Community barriers that paragraph already names. Needs three operator actions: create the user on C1, add a new Infisical secret, and change the profile user (protected edit P-1). No new primitive. |

**Decision: (d)** (CTO ANSWER MEM-Q29, 2026-12-08). The reader gets its own native Neo4j user, `l9_graph_reader`, on the same Community instance, and Graphiti keeps its own credential. This meets `NEO4J_BINDING.md:68-71` as written, with no exception and no new substrate. (c) was not chosen because it would record the discrepancy, not resolve it.

**On Community, least privilege is not enforced by the server.** Every Community user is implicitly an administrator. Under (d), least privilege rests on the compensating controls: the static template registry and READ access-mode sessions. (b) Enterprise RBAC remains the documented path to server-enforced least privilege (`NEO4J_BINDING.md` "Least-privilege reader").

This lane implements the decision only as documentation: this section and an append-only note in `NEO4J_BINDING.md`. Creating the user on C1 and adding its secret are operator actions routed by the CTO to the master. This lane takes no C1 action and records no secret value.

### 2. Qualification matrix

Legend: **CI** = runs in a GitHub-hosted job (`PR` lane on every pull request, `nightly` = `ci.yml` `graph-live` or `graph-qualification.yml`). **live (C1)** = needs the deployed carrier and substrate on C1. **MISSING** = no proof exists.

| Requirement | Proof | Kind | Status |
| --- | --- | --- | --- |
| **Production composition** | Carrier guard admits exactly the GRAPH-ON shape and supervises the worker beside the server: `tests/unit/test_graph_on_carrier.py` (15 tests) | CI (PR) | PASSING |
| | The profile's own graph pins compose the GRAPH-ON runtime through `build_runtime()`: `tests/integration/test_neo4j_graph_on_isolation.py::test_the_profile_composes_the_graph_on_runtime` (**new**) | CI (PR) | PASSING |
| | PostgreSQL + Neo4j + Redis composed from settings over real backends (graph marked *required*, which is not the profile shape): `tests/integration/test_full_capability_readiness_live.py` | CI (nightly `full-capability-live`) | Exists |
| | Real Graphiti MCP server over HTTP + C1 substrate, confirmed episode, evidence-linked retrieval: G34-D `tests/qualification/test_graphiti_mcp_http_live.py` via `tools/ci/c1_graph_ops.sh g34d-live`. Passed 7/7 in run 47174054413 (`docs/receipts/l9-memory-release-3.4.2.md:54`). Uses a SQLite store and drives the worker itself (`QUALIFICATION.md:214-221`). | live (C1) | Recorded, not observed by this lane |
| | **Production-composition receipt (G34-04/G34-08)**: PostgreSQL canonical, compiled manifest, the supervised worker in the release container, a confirmed episode, governed graph retrieval | live (C1) | **MISSING**. It needs the deployed carrier. RP-004 is OPEN (`docs/REMAINING_PRODUCTION_PROOF.md:45`). No test can stand in for it. |
| **Isolation** | Canonical write, search and hydrate open no Neo4j session; only the reader sees the graph credential, never the canonical DSN: `test_neo4j_graph_on_isolation.py::test_canonical_memory_opens_no_graph_session`, `::test_only_the_reader_sees_the_graph_credential_and_never_the_canonical_one` (**new**) | CI (PR) | PASSING |
| | Settings `repr` and JSON never expose `graph_neo4j_password`: `tests/unit/test_secret_disclosure.py:334-347` | CI (PR) | PASSING |
| | Reader sessions are READ, and the server refuses writes on them: unit `test_neo4j_graph_intelligence_adapter.py:73`; live `test_neo4j_graph_intelligence_live.py::test_live_read_session_cannot_write` | CI (PR + nightly) | PASSING / exists |
| | Tenant isolation inside the graph: `test_neo4j_graph_traversal.py::test_cross_tenant_nodes_and_edges_never_appear`, `test_graphiti_live_qualification.py::test_another_tenant_cannot_reach_the_graph_through_a_shared_namespace` | CI (nightly) | Exists |
| | **Reader credential distinct from Graphiti's** | live (C1) | **MISSING**. Decision (d) is recorded. The proof still needs the C1 user, its secret and protected edit P-1. |
| **Restart recovery** | Neo4j stop/start under a running service: the same instance recovers, and a fresh adapter binds the same fingerprint: `test_neo4j_restart_outage_live.py` | CI (nightly `graph-live`) | Exists |
| | Graphiti process restart keeps and continues the projection: `test_graphiti_live_qualification.py::test_graphiti_process_restart_recovers_and_keeps_the_projection` | CI (nightly) | Exists |
| | Worker exit stops the carrier so compose restarts both: `test_graph_on_carrier.py::test_worker_exit_stops_the_server_and_the_carrier` | CI (PR) | PASSING |
| | **C1 restart procedure** (Graphiti server stop/start, new session, prior episode still listed, new write delivered; Memory carrier restart): `QUALIFICATION.md:203-212`, `c1_graph_ops.sh restart-graphiti-mcp` | live (C1) | **MISSING**. No receipt of the procedure exists. It needs C1. |
| **Provider failure** | Reader down (`ServiceUnavailable`) or refused (`AuthError`) in the profile-shaped runtime: `/readyz` 200 with `graph` `{enabled: true, healthy: false, required: false, ready: true}`, `/healthz` 200, graph op `FAILED`, canonical round trip intact, no password in any body: `test_neo4j_graph_on_isolation.py::test_graph_failure_degrades_truthfully_and_canonical_stays_online` (**new**) | CI (PR) | PASSING |
| | Live outage: health typed unreachable, ops `FAILED` never empty `COMPLETE`, canonical writes and reads continue: `test_neo4j_restart_outage_live.py` | CI (nightly) | Exists |
| | Readiness gates on the graph only when required: `test_graph_public_surfaces.py::test_readiness_gates_on_graph_only_when_required`; slow probes never stall requests: `test_readiness_offload.py` | CI (PR) | PASSING |
| | **Graphiti provider path broken on C1** (episode not falsely confirmed): `QUALIFICATION.md:203-212` | live (C1) | **MISSING**. It needs control of C1 egress. |
| **Canonical evidence binding** | Receipt binder: a 40-hex admitted commit, the profile SHA-256, the fingerprint equal to the profile pin, the substrate, separated credentials, one PASSED ci/live proof per requirement, no credential field: `tests/qualification/graph_on_receipt.py` + `test_graph_on_receipt.py` (**new**, 22 tests); format in `docs/graph-intelligence/GRAPH_ON_QUALIFICATION_RECEIPT.md` | CI (PR, through `scripts/validate_release.sh`; nightly through `graph-qualification.yml`) | PASSING |
| | Fingerprint mismatch makes readiness fail closed: `test_neo4j_graph_intelligence_adapter.py:109-112` | CI (PR) | PASSING |
| | **Schema fingerprint pinned in the profile** | — | **MISSING**. Protected edit P-2, and the value comes from the live C1 reader. |
| | **The receipt itself** for the admitted commit | live (C1) | **MISSING**. It is written after the C1 proofs, then checked by the binder. |

Phase 1 can fill only the proofs that need no protected file and no C1. Every remaining MISSING row needs either the credential decision, a protected edit or a C1 run.

### 3. Protected-edit list (phase 2)

Each edit needs the operator's exact line through the master (L-1). None is made here.

| Id | File:line | Before | After | Depends on |
| --- | --- | --- | --- | --- |
| P-1 | `.l9/deployment.yaml:66` | `    L9_MEMORY_GRAPH_NEO4J_USER: neo4j` | `    L9_MEMORY_GRAPH_NEO4J_USER: l9_graph_reader` | Decision (d), recorded. The user must exist on C1 first. |
| P-2 | `.l9/deployment.yaml`, a new line after `:66` | *(absent)* | `    L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT: <64-hex>` | The value the live reader's `health()` reports on the qualified C1 substrate. It is **UNKNOWN** until that reading, and must not be copied from `QUALIFICATION.md:242` (`134a8b34…`, a test database). |

These edits are not protected, but they must land in the same change as P-1 and P-2, because the carrier contract mirrors the profile:

- `tests/deployment/carrier/profile_contract.py:88`: `"L9_MEMORY_GRAPH_NEO4J_USER": "neo4j",` becomes `"L9_MEMORY_GRAPH_NEO4J_USER": "l9_graph_reader",`.
- After `:88`, add the `L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT` entry.
- These are outside this lane's write paths.

Two operator actions outside files: create the reader user on C1 (the C1 rules apply), and add the reader password to Infisical under a new name that the rendered `runtime.env` maps to `L9_MEMORY_GRAPH_NEO4J_PASSWORD`. No value is recorded here (MEM4). `L9_MEMORY_GRAPH_REQUIRED` stays unset: the binder refuses a profile that sets it true.

### 4. Activation preconditions

Activation is an operator action on C1. It happens only after all of the following hold:

1. Decision (d) is recorded (done), and the reader user `l9_graph_reader` exists on C1, separate from Graphiti's credential.
2. P-1 and P-2 are merged with the operator's exact lines.
3. On C1, against the admitted commit, each of these passes and is recorded with its run:
   - the production-composition run (G34-04/G34-08);
   - G34-D;
   - the restart procedure;
   - the provider-failure procedure.
4. The CI proofs in section 2 are green on the admitted commit, PR lane and nightly.
5. A `l9.graph-on-qualification-receipt/v1` receipt binds the admitted commit, the profile, the pinned fingerprint and all five requirements, and `tests/qualification/graph_on_receipt.py` exits 0 on it.
6. RP-004 (hosted carrier) is closed by that receipt.

The 3.4.6 package release does not wait on any of this (MEM25).
