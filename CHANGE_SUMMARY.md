<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: CHANGE_SUMMARY.md
layer: repository
owner: memory-control-plane
status: active
version: 2.4.0
updated: 2026-12-02
/L9_META -->

# Change Summary

## Release

`3.4.13` brings search by meaning back on the rebuilt server: the deployment contract declares the Graphiti MCP server, whose image this repository now publishes (#422), and l9-deploy hands it its keys (l9-deploy ADR 0028). It also declares the embedding model, Qwen on our own host in place of OpenAI (#424, ADR-093 amendment 2026-12-24). The package is that of 3.4.12 except for its version.

`3.4.12` is the corrective release of `3.4.11`, which is published but has no image: its container release failed the release-class analysis on 18 findings, all in test code. #419 clears them. The package is that of 3.4.11 except for its version, and 3.4.12 is the first release that can be deployed to the rebuilt server.

`3.4.11` was cut as the first release that can be deployed to the server rebuilt on 2026-12-23. #413 (and #365): the deployment contract names the rebuilt host, has l9-deploy create PostgreSQL, Neo4j, their volumes and the web address on an empty disk, and reads the deployed version from `package_version`. This release adds four `operations` to the contract, the only commands that may run in the release container: `maintenance-plan` (nightly, a dry run), `maintenance-apply`, `rebuild-projection-plan` and `rebuild-projection` (ADR-075 amendment 2026-12-24). Package behaviour: maintenance groups by `provenance.repository`, a run that applied nothing is `failed`, a promotion counts only independent, active supporters, a distill key includes the repository (#396); reuse events are never merged (#397); a repository registered late still reads its earlier namespace (#399); the packaged corpus is `Quantum-L9/.github` @ `5d5f78c9`, two repositories more (#358, #409); the optional TransportPacket SDK range is `<2.0.0` (#378). The runtime base image is Python 3.13.18, for CVE-2026-115557 (#380). Release tags are written by the release-tag App only (#366, #368). No API, record-schema or store-schema change: `MEMORY_SCHEMA_VERSION` 2.2.0, store schema version 9, `memory-admission/v4`.

`3.4.10` is the corrective release of `3.4.9`, which is published but has no image: its container release failed the release-class analysis on `L9-PYTHON-SQL-STRING-FORMAT` at two trigram `CREATE INDEX` statements from #337. #361 composes those statements before executing them; what PostgreSQL receives is unchanged. Everything else is 3.4.9.

`3.4.9` carries hang and wait bounds, the organization namespace and release automation on top of `3.4.8`. The bounds fix the 3.4.8 MCP pool exhaustion (two incidents on 2026-12-12). #331 (MEM-HANG): every authenticated MCP tool call is bounded (`L9_MEMORY_TOOL_TIMEOUT_SECONDS`, default 25 s, JSON-RPC `-32603` `ToolTimeoutError`); `initialize`, `tools/list` and `ping` answer on the event loop; search and hydrate without a caller deadline run under a 20 s default; projection search is bounded at 5 s and degrades instead of failing; the JWKS backoff is stamped after a failed fetch. #330, #339, #335, #344: the PostgreSQL store bounds connect (10 s), lock waits (10 000 ms), the search-window read (10 000 ms) and each startup advisory-lock wait (600 000 ms), all settable as `L9_MEMORY_POSTGRES_*` and refused at zero or out of range. #325, #337: a lexical pre-filter keeps lexically exact older records in the search window, and a `pg_trgm` GIN index serves it where the extension already exists. #332, #341 (ADR-111, a behaviour change): `memory.write_agent`, `memory.write_governed`, `memory.ingest` and `memory.close` require `repository`; reads default to the `quantum-l9` organization namespace and report refused namespaces in `namespaces_refused`; `tools/migrate_org_namespace.py` copies legacy records on the operator path. #329, #335, #344: a merged admission receipt starts the release, publication is serialized per tag and idempotent against the receipt digests. #334: corpus projection @ `88fa4077`. #328, #336, #338, #326, #340, #342, #346, #348, #351, #349: records and test fixtures. Release docs: `docs/campaigns/mem-conv-12-10/release-3.4.9/RELEASE_NOTES.md`.

`3.4.8` carries one correction and one data refresh on top of `3.4.7`. #319 (MEM-TOPO-QUAL-FIX): topology publication-plan ingestion accepts plan contract `1.1.0`, which Topology v4.1.0 emits (`SUPPORTED_PLAN_VERSIONS = ("1.0.0", "1.1.0")`). It models the producer's `scope_observations` and refuses, fail-closed at parse, preflight and apply, any plan carrying a non-empty one (`scope_observations_unconsumed`), because Memory does not consume them. A `1.0.0` plan carrying the field is refused, and unknown plan versions are refused as before. Integrity and identity v3 are unchanged. #317 and #321: the packaged repository-corpus projection and group registry (`src/l9_graphite_memory/resources/`, mirrored in `config/group_registry.yaml`) are regenerated from `Quantum-L9/.github`, first @ `55eb7aad` (#317), then @ `8dfbd788` (#321); 3.4.8 ships the `8dfbd788` projection (was `aa103864` in 3.4.7). Everything else since `3.4.7` is release and campaign records: the 3.4.7 admission receipt (#316), the MEM-269-APPLY report (#314), onboarding to Core's release runner (`.l9/release.json`, `CHANGELOG.md`; #315), and the mem-conv-12-10 CTO path grant (#320). Release docs: `docs/campaigns/mem-conv-12-10/release-3.4.8/RELEASE_NOTES.md`.

`3.4.7` carries six corrections on top of `3.4.6`, all on the read path; nothing changes how a record is written. #291 (ADR-029 amendment 2026-12-08, Proposed): legacy upcasters are deterministic: no upcaster reads the clock or a random source, a row with no event time takes `valid_from` from its persisted `created_at`/`recorded_at`, a row with neither is refused on read, and a missing `record_id` is a uuid5 over a fixed namespace, so a legacy row reads back the same every time. #294: flat v1 rows read through the upcaster; the 14 flat keys `v1_to_v2` maps are consumed and kept in `metadata.legacy_payload` instead of failing the row. #296: a stored row the schema registry refuses no longer fails its whole namespace read; stores decode row by row, `memory.list` reports `PARTIAL`, and search and hydrate report the unreadable rows through `stores_failed` (search `PARTIAL`, hydrate a warning). #298 (ADR-039 amendment 2026-12-08, Proposed): a search whose candidate window was truncated and found no match is `PARTIAL` with `stores_failed["candidate-window"]`, not an empty `COMPLETE`, and hydrate carries that status with a warning; `SearchReceipt.candidate_window_truncated` becomes `bool | None` with default `None` ("not reported"), and the planner stamps the store's explicit boolean on every receipt for an answered read. #309 (MEM-I9b) amends #298: when the store's window read FAILED (a store error or a deadline interrupt), `candidate_window_truncated` is `None`, since nothing was observed about the window, so a `FAILED` receipt can carry `null`. #304 (MEM-I8c): a `memory.list` cursor is minted from the last scanned row of a page, decoded or refused, so a page whose rows are all refused no longer ends the listing and a trailing refused row is not re-read. #297 adds an offline reuse-value report (`tools/assurance/reuse_value_report.py`, not in the wheel). Everything else since `3.4.6` is test witnesses (#303, GRAPH-ON qualification phase 1), campaign records (#301), the SCE compiler-product declaration (#312, no `src/` change) and release docs (`docs/campaigns/memory-12-07-26/release-3.4.7/RELEASE_NOTES.md`). GRAPH-ON qualification is not part of this release.

`3.4.6` carries three corrections and one additive feature on top of the deployed `3.4.5`. #282: the Graphiti projection forwards a record's `temporal.valid_from` to `add_memory` as a timezone-aware `reference_time`, so graph episodes are dated by event time; a naive time is refused and no default is synthesized. #274 and #286: `memory.record_reuse` reports a quarantined reuse as `quarantined` (a new `MemoryReuseStatus` value), maps write statuses by allowlist so an unknown status is `rejected` rather than `recorded`, and returns `isError: true` when the reuse is quarantined or rejected, an interface change for its callers. #290 (ADR-110): `MemoryReuseEvent` gains five optional evidence-reference fields (`retrieval_ref`, `delivery_ref`, `influence_ref`, `action_ref`, `benefit_ref`), stored verbatim under one `attribution` metadata key; a supplied benefit is stored as `benefit_ref_unverified`, never as established. Everything else since `v3.4.5` is docs, test witnesses, formatting, CI dependency updates or corpus re-projection (`docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`). GRAPH-ON qualification (MEM11) and the hosted grant derivation for #269 are not part of this release.

`3.4.5` is the corrective release of `3.4.4` and the first deployable 3.4.x. The v3.4.4 release-container carrier smoke (run 47222223778) passed 116 of 117: /readyz went unanswered on a replaced container because `MemoryRuntime.readiness` ran the blocking store health and the graph capability probe on the event loop, and with the optional Neo4j backend unreachable the graph probe spent its bounded retry window there, freezing every request. Both probes now run in worker threads (audit F-004, previously an accepted residual; `tests/unit/test_readiness_offload.py`). Receipt: `docs/receipts/l9-memory-release-3.4.5.md`.

`3.4.4` was intended as the corrective release of `3.4.3` and the first deployable 3.4.x. The v3.4.3 release-container carrier smoke (run 47211078778) showed that the GRAPH-ON carrier ends whenever its continuous projection worker meets a canonical-store error: the worker ended on a PostgreSQL restart, which stopped the container, and a failed start printed a Python traceback. The worker now retries a store outage with a capped backoff and refuses a failed start with one redacted line, as the server does. The carrier test for a stale graph backend now exercises the graph-off rollback shape, the only one where it is stale. Receipt: `docs/receipts/l9-memory-release-3.4.4.md`.

`3.4.3` was intended as the corrective release of `3.4.2` and the first deployable 3.4.x. `v3.4.2` (on `5261444`) and its PyPI and GitHub Release artifacts stay as published, but its release-container carrier smoke (run 47191010233) showed that the image cannot boot in the GRAPH-ON profile: `COPY --chmod=0444` also set the mode of the parent directories it created, so `/etc/l9-memory` was `dr--r--r--` and the non-root runtime user could not read the projection manifest. 3.4.3 copies the manifest plainly and makes only the file read-only, with a regression test. Package code and the GRAPH-ON profile are otherwise 3.4.2's. Receipt: `docs/receipts/l9-memory-release-3.4.3.md`.

`3.4.2` was intended as the corrective release of `3.4.1` and the first deployable 3.4.x. `v3.4.1` (on `87480b1`) and its PyPI and GitHub Release artifacts stay as published, but its release-container tag fetch sent the job token as a Bearer header, which GitHub's git endpoint refuses (run 47156041979: `could not read Username`), so `v3.4.1` cannot pass container admission either. 3.4.2 sends the token as Basic `x-access-token` credentials, as actions/checkout does, with a regression test; it also drops SonarQube Cloud (the organization is over its plan's lines limit) and builds the C1 Graphiti image on the host network. Package code and the GRAPH-ON profile are 3.4.0's. Receipt: `docs/receipts/l9-memory-release-3.4.2.md`.

`3.4.1` was intended as the corrective release of `3.4.0` and the first deployable 3.4.x. The `v3.4.0` tag (on `22935d0`) and its PyPI and GitHub Release artifacts stay as published, but `v3.4.0` can never pass container admission: its tag carries the release-container workflow whose private tag fetch was unauthenticated (run 46983022442), and the receipt was later rewritten to admit `d1893f8`, a revision that is not the tag's and does not exist on GitHub. `3.4.1` carries the authenticated fetch (#258), the CI repairs for the 3.1.0 consumer compatibility checkout and the hosted/C1 graph-qualification split, and the C1 Graphiti MCP server definition (`tools/graphiti-mcp-server/`). The package code and the GRAPH-ON profile are otherwise those of 3.4.0. Receipt: `docs/receipts/l9-memory-release-3.4.1.md`.

`3.3.0` is published (annotated tag `v3.3.0`, PyPI wheel and sdist, GitHub Release, receipt `docs/receipts/l9-memory-release-3.3.0.md`). It is not deployed: C1 still runs 3.0.0, and the next C1 deploy is the v3.4.0 release (D29 single-deploy cadence). The 3.3.0 entry below lists what the release carries.
`3.0.0`, `3.0.1`, `3.1.0` and `3.2.0` are published, each admitted by a receipt under `docs/receipts/`:

- `v3.0.0` (annotated, on `d8b3387`) is a GitHub Release with wheel and sdist, and the container release the hosted C1 service runs. Its public `https://memory.quantumaipartners.com/healthz` reported `package_version` `3.0.0` on 2026-12-01. PyPI has no 3.0.0.
- `v3.0.1` (annotated, on `96ed99e`) is the PyPI package. It is not deployed.
- `v3.1.0` (annotated, on `e9ce2ef`) is a GitHub Release (2026-12-01T21:32Z) and the PyPI package, admitted by `docs/receipts/l9-memory-release-3.1.0.md`. It is not deployed: C1 skips it, because it refuses Cursor-Governance's hosted hook writes (fixed in 3.2.0, #226).
- `v3.2.0` (annotated, on `989fd69`) is a GitHub Release (2026-12-02) and the PyPI package, admitted by `docs/receipts/l9-memory-release-3.2.0.md`. It is not deployed.

Entries below run oldest first.

`2.3.0` consumer control-plane conformance release (campaign stages M1 and M2 of the Cursor-Governance memory realignment, ADR-082). `2.2.0` was the recursive convergence and harvest-closure release.

## Added

- Evidence-bound atomic extraction and offline distillation
- Identity, preference, behavior, session, and domain profile contracts
- Purpose-bound consent and verified deletion
- Persistent projection links with stable provider locators
- Graphiti `delete_episode` and Zep `graph.episode.delete` erasure paths
- Current Graphiti MCP dialect negotiation for `add_memory` and `search_memory_facts`
- Lineage replay, cycle detection, and orphan reporting
- Procedural synthesis candidates with approval boundary
- Checkpoint integrity utility without checkpoint ownership
- Canonical ingress recovery queue
- Strategy-specific hybrid retrieval receipts
- Secret scanning and local SLO benchmark
- Machine-readable 44-decision harvest coverage ledger
- Recursive improvement, delta, and convergence evidence

## Corrected

- Closed every prior `partial` or `deferred` in-scope harvest item
- Removed false provider-erasure completion claims
- Reconciled provider tool naming with current and legacy Graphiti MCP surfaces
- Updated docs and roadmap to match executable behavior
- Extended SQLite schema to persist projection links

## Preserved

- Distribution name `l9-graphite-memory`
- Import package `l9_graphite_memory`
- CLI and MCP entrypoints
- Legacy MCP aliases
- Hook output shape
- Explicit projection choice and no silent fallback

## External blockers

Live provider, hosted CI, production migration, rollback, and credential-rotation proof remain external gates and are not represented as local passes. For 3.0.0 these items are classified in `docs/REMAINING_PRODUCTION_PROOF.md` (see the 3.0.0 entry).

## 2.2.0 recursive alignment

- Added injected TransportPacket and Gate boundary protocols.
- Added immutable Gate-only root and follow-up dispatch.
- Reclassified the local hook component as a receipt guard.
- Added L9_META coverage, manifest v2, layer checks, and recursive alignment enforcement.
- Removed deprecated transport references, camel-case hook aliases, print calls, and generated caches.

## 2.3.0 — consumer control-plane conformance (ADR-082, campaign M1 + M2)

### M1 — transport parity

- Added `l9-memory close` with exit-code verdicts (`0` committed, `3` dry run, `2` failed)
- Added `CloseRequest.idempotency_key` and `CloseReceipt.replayed`: a replayed close yields one logical close
- Added `l9-memory capabilities`, `memory.capabilities`, and `HealthReport.contract_version` (`memory-control-plane/v1`)
- Added `MemorySDK.write_governed`, `ingest_governed_candidate`, `conflicts`, `verify_phase_lock`, `close`, `health`
- Extended the governed-candidate contract: `session_continuation` class, `namespace_local` visibility, lossless `structured_payload`

### M2 — consumer conformance hardening

- Added a tag selector to `MemorySearchRequest` and `HydrationRequest` (`--tag` on `l9-memory search` / `hydrate`, `tags` on `memory.search` / `memory.hydrate`): every requested tag must be present, and a tag match admits a record regardless of query-text relevance. A consumer selects its typed `session_continuation` records with it instead of guessing at content
- `l9-memory client cursor verify --path` now launches the managed entry as written in that file (`ProbeReceipt.argv_source = "installed"`, `config_path`); the default path is probed the same way when it already carries the entry, and only a machine with no config falls back to the generated entry. An entry existing on disk was never proof; now the receipt says what was proven
- Added `probe_installed_entry` to `client_config`
- Added the installed-wheel lifecycle test (`tests/integration/test_installed_wheel_lifecycle.py`): capabilities, health, continuation admission and replay, tag-selected hydrate and search, dry-run and idempotent close, and `client cursor install` + `verify --path`, all from a wheel installed into an empty target with nothing else importable
- Added consumer conformance coverage (`tests/unit/test_consumer_conformance.py`): candidate rejection and quarantine as visible verdicts, authorized and refused read fan-in, canonical operations with `projection=none` and with a failing projection, stale / wrong-task / wrong-namespace phase locks, and the same lifecycle over MCP
- Added the cross-surface fixture `tests/fixtures/control_plane/continuation_candidate.json`, consumed verbatim by Cursor-Governance's cross-repo lifecycle test
- Added `tests/regression/test_release_version_consistency.py`: `pyproject.toml`, `version.py`, the assurance stampers, and the evidence pins must name one release
- Release `2.3.0` is `MEMORY_TARGET_VERSION` for the Cursor-Governance binding (`ops/config/memory-binding.json` there pins it); tag `v2.3.0` on the merge commit

## 2.3.1 — PyPI metadata (no direct URL extra)

`v2.3.0` built and validated but PyPI rejected the upload: the `constellation` extra declared `constellation-node-sdk` as a git URL, which becomes `Requires-Dist` and is a 400 (`Can't have direct dependency`). The extra is removed from published metadata. CI/dev still install Gate_SDK via a uv `dependency-groups.constellation` entry and `[tool.uv.sources]`. Tag `v2.3.0` stays immutable; this patch is the first uploadable release.

## 2.4.0 — never released

`2.4.0` was a source identifier only. `e3a7962` aligned `version.py` with the `2.4.0` already declared in `pyproject.toml`, but no `v2.4.0` tag exists and no 2.4.0 wheel was published (`20ce2df`; ADR-083 says the same). Its changes ship in 2.5.0 under a new wheel filename, so a consumer that vendors by filename sees the change explicitly. There is no 2.4.0 admission receipt and none is owed.

## 2.5.0 — signed-agent door and one class vocabulary

Tag `v2.5.0` (merge commit `78b304a`). No admission receipt for 2.5.0 is in `docs/receipts/`; the exact-release admission gate (ADR-094, publish gate from #98) did not exist yet.

- Signed-agent door, `memory.write_agent`, and one memory-class vocabulary (#63, ADR-083)
- Search receipts bind every result-affecting selector (#58, MEM-P2-01)
- MCP tool-handler parity enforced by test (#61)
- Reproducible publish digest; CI-based SonarQube Cloud analysis gated on the project's analysis method (#57)
- Committed validation evidence regenerated and bound to 2.5.0 (`98510a6`): `validation/validation_report.yaml` still reports release `2.5.0`

## 2.6.0 — projection runtime, product topology, canonical actor assertion

Tag `v2.6.0` (peeled commit `846f283`, #86). Admission receipt: `docs/receipts/l9-memory-release-2.6.0.md` (wheel sha256 `d4935732…`, sdist sha256 `537ff040…`, local validation `1595 passed`).

- Manifest projection runtime with target-aware lifecycle (#76, ADR-084)
- Graph intelligence campaign landed over ADR-084 (#84)
- Authoritative ProductTopology and derived release binding (#80, ADR-094)
- Selector-matched invalidation archives records through `MemoryService` (#81)
- Graphiti `initialize` `clientInfo.version` derived from `PACKAGE_VERSION` (#79)
- Canonical actor assertion verified at the signed-agent door (#85)
- Admitted core profile consumed; release identified as 2.6.0 (#86)
- Release validation made observational and artifact-exact (#77, #78)
- Stale root alignment artifacts removed (#75)

Known defect in the published artifact: the sdist on PyPI for 2.6.0 (`7507070e…`) is not the sdist the receipt admitted (`537ff040…`). Found and closed for later releases by the admission-receipt publish gate in 3.0.0 (#98). Cause, found later: the sdist was not reproducible (members carried checkout mtimes and umask-dependent modes, generated members the build time), so the published rebuild could not match the admitted bytes; fixed by the single reproducible build recipe (ADR-022 amendment 2026-11-14, #125).

## 3.0.0 — hosted Memory (GitHub Release and C1 container)

Covers `v2.6.0..v3.0.0` (`d8b3387`): #87, #88, #91, #92, #96 integrating #93/#94/#95, #97–#106, #109, then #112–#117 and #120 integrating #118/#119/#121/#122, #123, #124, #125, #127, #129 and #130. Status: annotated tag `v3.0.0` (2026-11-15) on the source admitted by `docs/receipts/l9-memory-release-3.0.0.md` (#126); a GitHub Release with wheel and sdist (2026-11-16); the container release is deployed to C1, whose public `/healthz` reported `package_version` `3.0.0` on 2026-12-01. The PyPI upload was skipped (see 3.0.1). The 2.7.0 identifier that appears in ADR-098 and older commits was #94's source version; it was never tagged or published and is integrated here.

### Breaking changes and migration

Read `MIGRATION.md` "Upgrading from 2.6.0 to 3.0.0". In summary:

- HTTP MCP is stateless Streamable HTTP `2025-11-25` / `2025-06-18`; an absent or unsupported `MCP-Protocol-Version` is a `400`. 2.6.0 HTTP clients cannot talk to a 3.0.0 server, and the reverse (ADR-098, `docs/REMOTE_MCP_CONTRACT.md`). This is the reason for the major version.
- stdio MCP and the canonical store schema (9) are unchanged; persisted record models are unchanged since 2.6.0.
- The root inventory `MANIFEST.md` / `manifest.json` and the `L9_META` tools (`apply_l9_meta`, `check_l9_meta`, `generate_manifest`, `validate_manifest`, `l9_meta`) are removed; a tracked root `MANIFEST.md` or `manifest.json` is now forbidden (ADR-099 supersedes ADR-062, #99).
- The TypeScript client is npm `3.0.0` (was `2.0.0`), requires a 2.7.0+ server, and no longer defaults to `2025-03-26` (`d673ada`). Its version number is not the Memory version.
- `validate_product_topology.py --release-version` rejects a release below the `3.0.0` floor for the hosted-Memory kind exception (#97).
- **Breaking:** the unauthenticated `/healthz` and `/readyz` bodies are public allowlists (`docs/REMOTE_MCP_CONTRACT.md` §1a): `store.records`, `store.schema_version`, `store.path`, `store.error`, `outbox_backlog` and adapter `detail` are removed; status codes and the fields in-repo consumers read are kept; a store lost mid-probe is a 503 instead of a 500; the full report stays on the authenticated `memory.health` tool; DSNs and connection errors pass one redaction path, a bad `L9_MEMORY_POSTGRES_DSN` stops startup without printing it, and secret-shaped settings are `repr=False` (U-011).
- `MIGRATION.md`'s 2.6.0 → 3.0.0 table predates ADR-100 and still lists `signed-agent` as an opt-in HTTP mode. For the hosted service ADR-100 governs (next section).

### Hosted door (ADR-098, ADR-100)

- ADR-098 (#94 via #96): MCP Streamable HTTP is the remote transport. It also added a signed-agent HMAC HTTP identity; a signed-agent grant carrying `is_admin` stops the server at startup (`3530d0f`).
- ADR-100 (#102): the hosted Memory service is OAuth-only native MCP Streamable HTTP. Memory stdio, signed-agent HMAC and static bearer are not hosted doors and not fallbacks. ADR-098's signed-agent identity and bearer mode are superseded for the hosted service; that code stays in the tree as legacy until a later change removes it.
- The Auth0 resource identifier is published in ADR-100 (#106); the carrier pins the issuer (`.l9/deployment.yaml`, #121).
- OAuth resource-server mode `http_auth_mode=oauth` (ADR-102, #113): issuer-key signature, exact issuer, Memory audience, one `/mcp` endpoint, RFC 9728 metadata, subject-keyed grants, and the operator tool `tools/assurance/oauth_pkce_receipt.py`. The live PKCE receipt passed six of six checks against the live Auth0 tenant and a local server (issue #108 comment 6862806068, 2026-11-13T19:25:56Z, receipt sha256 `8e0eeb4ed9cb8853b71e448cc38b0ea0fd801372eddc04b2d3f39e6f671b02ad`); no deployed service was exercised.
- OAuth actor path (ADR-103, #119): an actor only from an operator binding (`L9_MEMORY_OAUTH_ACTORS_JSON`) for the verified (subject, client id) pair; consent from the verified subject is server explicit evidence; client-credentials (user-less) tokens are refused.
- An OAuth client id does not resolve an actor, a surface or an operator grant; every state-changing MCP tool is refused without OAuth actor evidence (allowlist of read-only handlers) (#103).
- `RemoteMemoryClient`: `l9-memory` lifecycle commands run against a hosted `MemoryService` with `--remote-url` / `L9_MEMORY_REMOTE_URL`, same argv, receipts and exit codes; no local store is opened (#100). It carries the signed-agent door's identity, which ADR-100 supersedes for the hosted service.

### HTTP and store hardening

- Hostile credentials and bodies are 4xx, never 500; bodies over 4 MiB refused; one 401 for unknown agent and bad signature (`4d2aa95`)
- NaN / Infinity request bodies refused (`efa9006`)
- Query strings kept out of the uvicorn access log (`c31f0fd`)
- First-time PostgreSQL schema initialization serialized by an advisory lock (`8eb6e6f`)
- Missing tool arguments are invalid params; `isError` tool results are not success; tool work on a bounded pool; health probes on their own pool (#103)
- Cross-process shared memory on PostgreSQL proven over loopback TCP, from source and from the installed wheel (`757cd1e`, #97). Not proven: TLS, a non-loopback path, any deployed host.

### OCI carrier and deployment profile (#101)

- `Dockerfile` builds `l9-memory-server` (`server` + `postgres` extras, linux/amd64, uid 10001, port 8200); dependencies install from wheels only; base images pinned by digest
- The entrypoint guard requires the PostgreSQL store and pins graph, active memory and projection off. Since #121 it admits only `L9_MEMORY_HTTP_AUTH_MODE=oauth` and refuses signed-agent, bearer and any other mode (ADR-100, ADR-102)
- `.l9/deployment.yaml`: v2 deployment profile targeting C1 with external ingress and a required external PostgreSQL; the hosted carrier is pinned to the OAuth door (#121)
- `.github/workflows/release-container.yml` reuses `l9-ci-core` `container-release@89c9bc4` behind the ADR-094 exact-release admission; carrier test failures fail the job
- C1 data plane: PostgreSQL 16 as an operator-provisioned external store on the `l9-runtime` network, a backup path that dumps from a pinned image on that network, and the cutover runbook to match (#117)
- Release workflows runnable for 3.0.0: the annotated-tag admission check, the admission interpreter, the nightly setup-uv gate, and third-party actions in `publish.yml` pinned to full SHAs (#115); `release-dispatch.yml` dispatches the container release as the repository bot so the requester and the production approver differ (#118)

### Admission and projection fixes

- Bare epochs and nine-digit identifiers are no longer stored as phone or SSN placeholders; ambiguous numerics are held redacted and escalate to a person; explicit evidence is server-decided, so caller-asserted `explicit` evidence quarantines instead of admitting (#104)
- Graphiti `isError` results are refused instead of unwrapped as a write; only the official queued-success shape is accepted; socket faults count on the circuit breaker and a stuck half-open breaker re-arms (#105)
- ADR-097 active-memory composition and five-family full-capability readiness, with positive probe evidence required (#91)
- 28 RECON-0 repositories registered as exact-remote namespaces; an exact remote match outranks enclosing path hints (#92)
- Phone and SSN redactors match only at alphanumeric token boundaries, so a digit run inside a hex identifier is no longer stored as a phone number (#123)

### Assurance

- ADR-099: inventory and `L9_META` enforcement retired; `candidate_integrity` is the tracked-byte digest compared after validation, `UNVERIFIED` when git cannot enumerate (#99)
- ADR-101: V-001 is derived from the run (no failures or errors, every collected node accounted for, skips on a committed allow-list, no node lost since the merge-base) instead of an exact pass count; missing input is `UNKNOWN`, never `PASS`. Release validation checks out full history (#109)
- Publication gated on the exact-release admission receipt read from the protected default branch (ADR-022 amendment, #98)
- Release wheel and sdist byte-reproducible through one build recipe, `scripts/build_release_artifacts.sh`, used by `publish.yml`, `release-container.yml` and `validate_release.sh`; build backend pinned to `setuptools==84.2.1` (ADR-022 amendment 2026-11-14, #125)
- ProductTopology rebound to `.github` Semantic Foundation v3.21.0, claiming the hosted-Memory product-kind exception (ADR-094 amendment, #97)
- A failing validation step prints its log (`cdf7fa5`); the alignment walk no longer races `git gc` (`4f1284a`)
- Admitted-tag release publication procedure documented (#88); 2.6.0 admission recorded (#87)
- ADR-104: Core repository execution V2 (`.l9/repo-workflow.json`, Core's `make-v1` facade as the root `Makefile`, recipes in `Repo.mk`); the alignment scan judges only this repository's files (#120)
- Six code-scanning findings on `main` cleared (#116)
- Release and hosted-door statements in the tracked documents made true for 3.0.0 (#112)
- Remaining-proof items RP-001 to RP-009 classified for the 3.0.0 release scope, package and hosted carrier separately, as CLOSED, NOT APPLICABLE TO THIS RELEASE, or OPEN — ACCEPTED RESIDUAL RISK. The classification is proposed for the decision owner's acceptance, and `VALIDATION.md` and the status documents follow it (`docs/REMAINING_PRODUCTION_PROOF.md`). Release evidence derives each external finding's blocking flag and `production_release_status` from `release-work/remaining-proof-classification.json` and fails closed; the non-blocked status is `ADMISSIBLE_WITH_ACCEPTED_RESIDUAL_RISK` (ADR-105). The 2026-10-27 source audit's 29 items are classified at 3.0.0 in the same document (#127)

### Dependencies

- `pyjwt` 2.13.0 → 2.15.0 (#93); `src/l9_graphite_memory/authz/oauth.py` imports it for OAuth token validation (#113)
- `[project]` dependencies unchanged since `v2.6.0`; the `server` extra gains `cryptography>=50.0,<51` and `PyJWT>=2.13,<3` (#113, #122), and the `dev` extra moves to `pytest-asyncio>=1.3,<2` (#122)
- New: container base images (digest-pinned) and `l9-ci-core` `container-release@89c9bc4` (#101)
- Known vulnerabilities cleared in `uv.lock`: cryptography 46.0.7 → 50.0.2 (constraint `>=50.0,<51`), certifi → 2026.10.23, pytest 8.4.2 → 9.0.3 with pytest-asyncio 1.3.0 (#122)
- Phase 6 operator pack `tools/phase6/requirements.txt` pins moved to the `uv.lock` versions: cryptography 46.0.4 → 50.0.2, PyJWT 2.13.0 → 2.15.0 (the file ships in no wheel, sdist or image)

## 3.0.1 — PyPI successor of the 3.0.0 container release

The `v3.0.0` GitHub Release wheel and sdist are real, and the container deploy of that tag succeeded. Publish run 43739890138 built those same digests, then `generate_validation_evidence.py` exited `checks_failed=1` and the PyPI upload was skipped. The one failure was V-001: `publish.yml` synced without `--extra zep`, eleven Zep shadow-target tests skipped, and the `ci` profile does not allow that skip (ADR-101). The log printed only the count. `#131` on `main` installs the `zep` extra. This version is the index package. The `v3.0.0` tag is not moved. A failing check now prints its id and result before the count.

## 3.1.0 — derived repository grants and the hook principal reach a release

`v3.0.1` (`96ed99e`) predates the authorization work merged to `main` on 2026-11-19 and 2026-11-20, so the hosted service still ran 3.0.0 code. On 2026-11-21 it refused the provisioned `l9-memory-hooks` client-credentials token with `401 invalid_token`, and it denied the operator's OAuth subject every repository outside a hand-typed nine-namespace list. This version is the first tag that carries:

- the derived `@l9-repositories` grant token, expanded from the `Quantum-L9/.github` repository projection (ADR-107, #132);
- envelope-bound client-credentials hook principals on the OAuth door (ADR-108, #132);
- `dot-github` as the `.github` repository's canonical namespace, with `quantum-l9-github` kept readable as its legacy namespace (#142).

It also carries:

- the repository corpus projection refreshed to `Quantum-L9/.github@9147cd1` (membership unchanged; verified with the projector's `--check`);
- `infisical-python` constrained to `!=2.3.6`, which ships no linux x86_64 wheel or sdist and failed the org CI pip-audit;
- a dry-run write receipt that names itself with the warning `dry_run: evaluated only; nothing was committed`. `status` stays the admission verdict and `record_id` the would-be id;
- the graph-qualification small model `gpt-5.6-luna`, replacing `gpt-4.1-nano`, which OpenAI shut down on 2026-10-23 (ADR-093 amendment).
- the open SonarCloud vulnerabilities fixed (31 in code). Every operator and agent CLI path in `tools/phase6/scripts`, `tools/assurance` and `scripts` is resolved and confined to the directory the tool was started from, following SonarSource's S8707 and S2083 guidance. The pack's own tests run from the temp root. Other fixes:
  - sdist member names and symlink targets cannot escape the archive root (S6096);
  - SSH arguments from the host-evidence config and the `--repo` value are allow-listed (S6350, S8705);
  - the deploy dispatch body goes to `gh` on stdin;
  - the OIDC verifier reads the token header only from the signature-verified `decode_complete` (S5659);
  - generated public keys are `0640` (S2612);
  - `scripts/create_issues.py` reads its data from `.github/`, where it lives.

  The five WIP-pack dependency manifests are stored as `package.overlay.json`. `apply.sh` places them as `package.json` in the target repository and then generates that repository's lockfile, so this tree has no installable `package.json` without a lockfile (S8564). The constellation job passes `--no-build` and builds only the lockfile-pinned Gate SDK, via `--no-binary-package constellation-node-sdk` (S8541).

The deployment profile admits only `refs/tags/v3.1.0`. Once that tag is deployed, the operator grant moves from the hand-typed list to `@l9-repositories` (RUNBOOK "Hosted Memory on C1", ADR-107 migration). Rollback: before redeploying a tag older than this one, put the explicit list back first, because an older release matches the token literally and silently denies every repository.

### Namespace for every repository (#142)

Operator decisions 2026-11-20, mirrored from Cursor-Governance; ADR-107 amendment 2026-11-20.

- **Quantum-L9/.github resolves to `dot-github`**, its registry id. The alias to `quantum-l9-github` is removed; that namespace is now a read-only legacy namespace (`namespace_binding.repository_legacy_namespaces`). `@l9-repositories` reaches it in read grants only, the registry entry carries it as `legacy_namespaces`, and `resolve_group` reports it as `legacy_group_ids`. Stored records are not moved or rewritten. Migration: a grant that lists `quantum-l9-github` explicitly for writes should add `dot-github`.
- **Unregistered repositories derive a namespace** from the origin remote's `owner/name` (`acme/My_Repo` → `acme-my-repo`, method `derived_from_remote`), writable, never a registered, legacy, workspace or forbidden namespace. Registry and explicit namespaces win; a checkout without a remote keeps the read-only fallback.
- **Repository corpus and group registry regenerated** from Quantum-L9/.github `main` `c788b99`: 34 → 61 projected repositories (adds `cognitive-engine-graphs` and `enrichment-inference-engine` among others); registry entries 44 → 64. Extras entries that the projection now carries are removed from `config/group_registry_extras.yaml`.

### Identity authority revision

`GLOBAL_IDENTITY_AUTHORITY_REVISION` moves from `9b27869` (3.0.1) to `d0d292721046cc5e6e5083ee798aa652728d9af1`, in two steps:

- `08b2d07` (#143): Quantum-L9/.github `08b2d07` admits Semantic Foundation v3.44.0 (ADR-041). Claude Code has exactly two surfaces, `claude-code-cli` and `claude-code-web`, and `claude-mobile` is a historical alias of `claude-code-web`.
- `d0d29272` (#202): Cursor-Governance#1270 re-projects `generated/governance/canonical_identity.yaml` at that revision, and the consumer copies the receipt's `projection.source_revision` into the assertion. Against the 3.0.1 wheel (pin `9b27869`), #1270's exact-head memory lifecycle proof failed three tests with `AuthenticationError: identity assertion governing coordinate global_identity_authority_revision is not 9b27869…`. A pin of `08b2d07` would refuse `d0d29272` the same way. `tests/unit/test_identity_authority_revision.py` holds a committed copy of the #1270 receipt fields, so a re-projection without a pin bump fails in this repository. Superseded revisions and a missing revision are refused. The golden assertion vector follows the pin. There is no contract change: no new environment variable, no new refusal code, no ADR-083 change. An operator-pinned receipt design is a follow-on.

A resolved identity assertion pinned to any other revision is refused once 3.1.0 is deployed. The identity bundle must be applied before the production deploy (decision D10).

### Layers 1–3 repair campaigns (#148–#193)

Three campaigns ran from 2026-11-22 to 2026-11-30 against the 3.1.0 base `16491ab`. Every confirmed finding was fixed on `main` with a regression test. The standalone handoff is `docs/campaigns/Memory_Layers_1-3_Repair_2026-11-30/` (#196): its `README.md` and each layer's `SESSION_BRIEF.md`. The final integration run, `main` + #193 on PostgreSQL 16 and Redis, reported 3246 passed, 0 failed and 0 PostgreSQL skips, with 1 test deselected (the phase-6 `/tmp` checkout defect, fixed by #194).

Layer 1, memory foundation (`layer1-memory-repair-v1`). Three external audits were verified by reproduction: 27 claims, 22 confirmed, 3 refuted and 1 operator-decided (F06). The CTO found CTO-A3-01.

- Procedural synthesis refuses source records outside the caller's tenant and namespace (CTO-A3-01, #148).
- Admission stamps the configured policy version on decisions (L1-003) and rejects content that normalizes to empty (L1-005) (#149).
- Contracts: idempotency key minimum length, one namespace length bound, actor and audit-subject bounds aligned, and a namespace grammar that rejects glob metacharacters (#153). Receipts and maintenance runs accept the longest audit subject (#171).
- Service: any non-empty `supersedes` requires MAINTAIN on the namespace, with no exception (F06, operator decision 2026-11-22). Also an opaque, bounded operation key (L1-001, L1-002), a dry-run warning (L1-004), bounded denial receipts (F12) (#151), tenant-scoped reads in callers (F13), a search truncation report and a deletion-completion delegator (#172), and graph evidence linking through the tenant-scoped read (#188).
- Store: the search window spans all three stores (F01), column-before-index DDL (A2-L1-05), a downgrade guard (F03), connection close (F04), a single init owner (A2-L1-06) (#154), the F04 test race fixed (#174), and verified-deletion completion carries the service write capability (F05, #187).
- PostgreSQL proof harness: DSN composition, a cold-start oracle, atomic rollback, idempotency across clients and durability across reopen (#150).

Layer 2, memory intelligence (`layer2-memory-intelligence-repair-v1`). Four audits gave 20 confirmed rows, 3 refuted and one CTO addition (CTO-L2-01). Operator decisions D1–D4 of 2026-11-22 follow.

- Maintenance: auto-supersede no longer retires true facts (M-01). It skips same-source pairs and deterministic-extractor assertions (D2). Every run is recorded, including one that raises an unexpected exception (M-02), and consolidation keeps consent (M-03). ADR-075 is amended (#152).
- Extraction: correct source lines (X-01). An over-long key no longer aborts a run (X-02). Also X-03, an honest `written_count` (X-04), provider grounding (X-05) and hard-wrapped sentences (X-06). The distill key is `distill:v2:<sha256>` without line numbers (D1; one-time duplicates are merged by dedupe). `memory.distill` is confined to a configured ingest root and disabled on HTTP when that root is unset (D4, S-01). ADR-048 is amended (#155).
- Retrieval: `/readyz` honours each projection target's `required` flag (R-01, D3). Also per-namespace starvation (R-02), the record-id pattern (R-03), silent truncation (R-05) and graph support truncation (G-02). ADR-097 is amended (#156). A search receipt names only the strategies that ran, with a deterministic tie order (R-04, #183).
- Projection erasure: a delivered-copy obligation is persisted before withdrawal, so deletion no longer completes while Graphiti holds the copy (P-01). Outbox claims are per aggregate, with a PostgreSQL advisory lock and a fresh-snapshot re-check (P-02). A pending ingest never dead-letters and surfaces `projection_pending_ingest_overdue` to operators (P-03). ADR-074 is amended (#193).

Layer 3, agent interaction (`layer3-memory-agent-interaction-repair-v1`). Three audits were compiled from 84 audit IDs into 58 work items. Operator decisions D1–D7 apply: group policy is enforced, the store issues and checks leases atomically (Redis Lua compare-and-set), Gate fails closed with a receipt, MCP tool failures return `isError`, key encoding changes without a migration, the human door stays a documented presence flag, and plaintext HTTP is refused only to public hosts.

- Gate: fail-closed receipts, typed dispatch errors, native lineage and principal attribution (GATE-01..11, #158).
- MCP: `isError` tool failures, notifications, a bearer and outcome-unknown `remote_client`, and the TypeScript client's HTTP policy (#159).
- Active memory: store-minted leases, atomic lifecycle scripts and injective keys (ADP-01..05, #160). Adapter parity, group authorization, typed errors and hardening (ADP-06..19, #161). The awareness-bus contract (ADP-20..26, #180). Session lifecycle, signals and group enforcement (SES-01..11, #181). Presence never outlives its lease (ADP-27, #184).
- Cross-layer: teardown tasks stay referenced until done and their failures are logged (XL-02, #170). Presence TTL must exceed the heartbeat, and context TTL must cover presence (XL-03, #168). ADR-097 is amended on active-memory bus health and group visibility (XL-07, #169). The RUNBOOK says Gate health is consumer-injected and the human door is a stdio presence flag (XL-08, #167).

Build and CI over the same period:

- Core's make-v2 facade with a bounded `repo-test-fast` (#157).
- Every action pinned by full commit SHA, Core references moved to `ff4d6c9` (v2), and Dependabot added (#165).
- Phase-6 temp paths resolved before `relative_to` (#164).
- The two Sonar installs left after the product scan closed (#173).
- Action bumps: `upload-artifact` 7.0.2 (#175), `setup-uv` 10.4.0 (#178), `setup-node` 7.1.0 (#179), CodeQL `init` and `analyze` together to 4.39.4 (#182), `sonarqube-scan-action` 8.5.0 (#185) and `checkout` 7.0.1 (#186).

### Last-mile campaign (`memory-last-mile-v1`)

The release set is `main` at `1c18d4f` plus #189, #190, #194, #196, #199, #200, #201, #202 and this entry's PR (decision D10). Merged on 2026-12-01: #189 (`b281894`), #190 (`40b3bc1`), #194 (`468906b`), #196 (`6550f2d`), #199 (`9391106`), #200 (`3c2080d`), #202 (`b233780`) and #201 (`caffc26`).

Decision D13 adds M-0 to the release set. M-0 is pending as #208, which has not merged. It covers `remote_client` response tolerance and refusal of `selector_canonicalization`, MCP refusal of unknown arguments, and `ControlPlaneCapabilities.search_selector_canonicalization`. This entry describes it once it merges. #206 (`5dc583e`, the MEM-STATE-01 executable spec under `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/`) is also on `main`. It changes documentation only.

- **Native Streamable HTTP managed Cursor entry (#201).** `l9-memory client cursor install` now writes a native HTTP entry by default. The entry's `url` is the Memory resource identifier, and Cursor static OAuth names the public `cursor-native` PKCE client (`auth.CLIENT_ID`) and the scopes `memory.read` and `memory.write`. No env, header, bearer, token or client secret can be represented. stdio stays available as an explicit opt-in (`--transport stdio`). The lifecycle (inspect, install, status, uninstall) is unchanged, with atomic `0600` writes and digest-bound backups. Receipts add `transport` and `server_url`. `verify` never claims proof for a remote entry. `config/mcp.json.example`, `tools/assurance/check_config_drift.py` and `scripts/{preflight,install,validate_release}.sh` follow the new default. ADR-064 and ADR-100 are amended, and `docs/CURSOR_INSTANTIATION.md` documents the entry.
- **Claude writes, Cursor reads over the OAuth wire (#200).** This is a test only. Over `serve(create_http_app(...))`, with authorization not mocked: a `write_agent` through the Claude client is admitted, and the Cursor client's `memory.get` and `memory.search` return the record with identical content and `provenance.source_agent_id == "claude-code"`. A Cursor-client dry run is admitted and commits nothing. A granted second subject reads the same record. An actor-bound subject without a read grant is refused with `AuthorizationError` on both get and search.
- **Active-memory identifier pattern (#199).** `deployment._IDENTIFIER_PATTERN` is applied as a full match. Before, its bare `$` matched before a trailing newline, so the pattern alone accepted `abc\n` and only a later whitespace check refused it (the Layer 3 residual nit at `deployment.py:64`).
- **Phase-6 confinement test isolated from the checkout location (#194).** The test now runs from its own private invocation directory, and its outside path is a copied config in a sibling directory. It no longer fails from a checkout under the system temp directory. This is a test-only change, with `tools/phase6/MANIFEST.sha256` updated to match.
- Action bumps: CodeQL `init` and `analyze` 4.39.4 → 4.39.5 (#189), and `sonarqube-scan-action` 8.5.0 → 8.5.1 (#190).

### Dependencies

- **redis-py floor raised to `redis>=6,<7`** (was `>=5,<7`) in the `active`, `all` and `dev` extras (#199, CTO choice C3). Only 6.4.0 is locked and tested, and 5.x reconnect behaviour on the Lua compare-and-set lease path was never tested (the Layer 3 residual risk).
- `infisical-python` is constrained to `!=2.3.6` (above).

### Not in 3.1.0

- #191 and #192 (graph-qualification reasoning effort and the configured model stack) belong to another owner and are not in this release (decision D1).
- #205 (G3, the headless OAuth client) moves to 3.1.1 (decisions D10, D13).
- #204 (G4, reader attribution) moves to 3.2.0, inside the MEM-STATE-01 L2 sequence (spec approved by decision D16).
- XL-06, the group-policy follow-on from Layer 3, and the Layer 2 follow-up audit (retrieval recall benchmark, Neo4j template confinement, concurrent maintenance runs, outbox lease fencing, and live Neo4j and Graphiti witnesses) are out of scope.

## 3.2.0 — MEM-STATE-01 day 1, hosted hook tags, and the configured model stack

Candidate on `main`. It is untagged and has no admission receipt yet. This entry is release preparation, not a release admission. It merges last, after the final release content, and the admission receipt is bound to that tree (decision D48 named this pull request as the last preparation step). The deployment profile admits only `refs/tags/v3.2.0`.

**Deploy precondition (decision D31).** Every Python consumer must pin `>=3.1.0` before 3.2.0 is deployed. Cursor-Governance's pin bump (CG-PIN) is the minimum. 3.1.0 carries M-0 (#208): the client tolerates response fields it does not know, and the server refuses tool arguments a tool does not declare. A client older than 3.1.0 fails `CONTRACT_MISMATCH` on any 3.2.0 response that adds a field.

**C1 must deploy 3.2.0 or later.** From 3.1.0, the hook envelope refused every caller tag starting `hook-surface:` before decision D25 judged it. Cursor-Governance's hosted carrier sends `memory.ingest` as the hook principal with its own envelope stamp, so 3.1.0 refuses every hosted hook write. #226 fixes this, so C1 skips 3.1.0. C1 serves 3.0.0 today and gets one deploy of the final release (decision D29).

Versions are unchanged: `MEMORY_SCHEMA_VERSION` stays `2.2.0`, and the control plane stays `memory-control-plane/v1`. No 3.2.0 PR changes either, #215 and #218 included. There is no DDL beyond indexes, and `_SCHEMA_VERSION` is not bumped (EXECUTABLE_SPEC §3).

### MEM-STATE-01 (`docs/campaigns/MEM_STATE_01_Memory_2026-12-01/EXECUTABLE_SPEC.md`)

- **Postgres search predicate from fixed fragments (#211, X5).** Search builds its statement from an ordered table of literal SQL fragments, one per selector, instead of one literal per selector combination. Behaviour is identical, as the store conformance suite shows. This is the prerequisite for M-C1.
- **Read selectors `author`, `recorded_after`, `idempotency_key` (#215, M-C1).** Search and hydrate select by writing agent, by transaction time after a point, or by operation key.
- **Trust capped per door and surface stamped server-side (#210, M-D, decision D14, ADR-044 amendment).** `provenance.source_trust` is capped per door, and a caller may lower it but never raise it. The OAuth surface is stamped as a server-reserved tag. A non-hook caller can no longer forge a `hook-surface:` tag.
- **Server-side credential redaction and class half-lives (#214, M-D).** Admission redacts GitHub, AWS, Slack and JWT credential shapes as well as OpenAI keys and Bearer values (`ADMISSION_POLICY_VERSION` `memory-admission/v3`). Decisions and constraints decay on their own class half-lives (`RETENTION_POLICY_VERSION` `memory-retention/v3`, ADR-040 amendment).
- **Governed candidates stored as their real class (#213, M-H1).** A governed-candidate type maps to its `MemoryClass` instead of always `semantic`, and an unknown type is refused with a typed error. The capability manifest lists `session_continuation` and declares its other producer (D20). The hook envelope checks the resolved class (D21).
- **Same-digest hint on the write receipt (#222, M-H2).** A write whose content already exists in the namespace under another operation gets an advisory `WriteReceipt.warnings` entry. Admission is unchanged (ADR-071).
- **Reader attribution (#204, G4).** Every get, search and hydrate writes one `l9.memory.access` log line. It names the reader's server-derived `agent_id` and surface, the records served and the receipt id, with no token, subject, client id or credential.
- **Identity authority from an operator-pinned receipt (#212, G2, ADR-083 amendment).** The identity authority revision comes from `L9_MEMORY_IDENTITY_AUTHORITY_RECEIPT_JSON`, the consumer's `l9.projection-receipt/v1`, instead of a package constant. Re-projecting identity no longer needs a memory release.
- **Nightly maintenance (#218, MAINT-SCHED1, D51).** The only schedule is `.github/workflows/nightly-maintenance.yml`. `maintain --all-granted` uses `L9_MEMORY_MAINTENANCE_GRANTS`. `L9_MEMORY_MAINTENANCE_NAMESPACES` is an optional narrowing override and cannot widen those grants. An unattended run is a dry run; apply names a verified backup id. The deployment profile does not add a second schedule. D15 and D26 remain history.

### Hosted hook writes and clients

- **Hook-surface tags judged by D25 (#226).** A hook principal's own `hook-surface:` tag is judged by decision D25 instead of being refused first by the envelope (see "C1 must deploy 3.2.0 or later" above).
- **OAuth access-token providers for the headless client (#205, G3).** `RemoteMemoryClient.from_environment` and `l9-memory --remote-url` can use a user-delegated OAuth access token, for Manus shell steps and for Codex or Gemini when their MCP client cannot do OAuth.

### Graph qualification

- **Model stack as a configured port, DeepSeek by default (#192, ADR-093 amendments 2026-11-30 and 2026-12-01).** Models, protocol and effort are repository variables. Defaults are DeepSeek `deepseek-v4-pro` (deep) and `deepseek-flash` (small), the embedder is OpenAI `text-embedding-3-large`/3072, and the reranker is OpenAI `gpt-5.6-luna`. Each role's Actions secret is named statically, and its endpoint must be `https` on that role's allow-listed host, or the run fails before any credential is used (auditor F1, test `tests/qualification/test_graph_qualification_workflow.py`, #229). Live qualification on DeepSeek was green (run 46736834506, 35 passed, none skipped). Moving the reranker and embedder defaults is deferred (GRAPH-ON (b), "Not in 3.2.0").
- **Accepted reasoning effort and refreshed corpus projection (#191).** The harness sends an OpenAI small model only a reasoning effort it accepts. The repository corpus projection is refreshed at `Quantum-L9/.github@d0d2927`, then by the scheduled projection (#228).

### Release, CI and tests

- **Automated release from a merged admission receipt (#221).** `.github/workflows/release.yml` runs from a merged receipt to the tag, the GitHub Release and verification. `publish.yml` stays the only PyPI publisher, behind the `release` environment approval. There is no deploy step (D29).
- **Merge-queue readiness (#225).** `ci.yml` runs its PR lane on `merge_group`. No queue, ruleset or branch protection is changed.
- **Corpus projection PR opened with the `GH_TOKEN` org secret (#220).** The scheduled refresh no longer fails at "Open projection pull request".
- **Test fixtures carry no secret shapes (#217, ADR-021 amendment 2026-12-01; #227, DOC-2B).** Test sources build credentialed URLs and token shapes at runtime. `tests/unit/test_fixture_secret_shapes.py` enforces this with no allowlist.
- **Five-actor proof kit (#209).** `docs/campaigns/Memory_Last_Mile_2026-12-01/PROOF_KIT.md` and `tools/assurance/memory_five_actor_proof.py` prove that claude-code, cursor, manus, codex and gemini each write with their own `source_agent_id` and that another actor reads each record.

### Merged

#211 (`197c7ae`), #212 (`365fe06`), #204 (`e3b4b25`), #209 (`ab06ffc`), #213 (`761d78e`), #205 (`e7ce83a`), #214 (`553f87e`), #210 (`3ef44c2`), #221 (`f013382`), #217 (`5bb87a3`), #191 (`f51d6ef`), #222 (`b9e48a5`), #225 (`76cdcf3`), #220 (`818cf49`), #228 (`583fec0`), #226 (`9c86242`), #227 (`7621e86`), #192 (`62a01af`, with #229), #215 (`df0b1bb`).

Pending in 3.2.0: #218 (D-MAINT). This entry's PR merges after it.

### Not in 3.2.0

Work on 3.3.0 is halted and deferred (operator decision DEFER33). Each deferred lane is recorded, with its state and campaign records, in `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/HANDOFF_3.3.0_DEFERRED.md`:

- #219 (lane L7, M-G hydrate sections and per-record attribution).
- #230 (lane L9, M-C2 `memory.list` keyset enumeration).
- #231 (lane L8, M-E correction records and superseded-pending ranking).
- #232 (lane SECRET-PII: credentials blocked at review, credentialed URLs redacted, `memory-admission/v4`; decisions D44, D49). 3.2.0's admission policy stays `memory-admission/v3` (#214).
- GRAPH-ON (b) and (c): the qualification reranker and embedder defaults, and the Graphiti projection and Neo4j graph backend on by default in the hosted profile. The carrier guard (`Dockerfile:100-107`) refuses both backends, so (c) needs a decision on that protected file.
- SONAR-CI: the SonarCloud Code Analysis check, which fails on `main` and every pull request ("SonarQube Cloud analysis failed").

## 3.3.0 — MEM-STATE-01 day-1 remainder: enumeration, hydrate sections, corrections, and review credentials

Candidate on `main`. It is untagged and has no admission receipt yet. This entry is release preparation, not a release admission. It merges last, after the final release content, and the admission receipt is bound to that tree. The deployment profile admits only `refs/tags/v3.3.0`.

**Deploy precondition (decision D31).** Every Python consumer pins `>=3.1.0` before the final release is deployed. Cursor-Governance's pin bump (CG-PIN, Quantum-L9/Cursor-Governance#1331) is the minimum. C1 serves 3.0.0 today and gets one deploy of the final release (decision D29); it must deploy 3.2.0 or later, because 3.1.0 refuses every hosted hook write (fixed in #226).

Versions: `MEMORY_SCHEMA_VERSION` stays `2.2.0`, and the control plane stays `memory-control-plane/v1`. `ADMISSION_POLICY_VERSION` moves to `memory-admission/v4` (#232, D44). The only DDL is an index: the `references` GIN index (#231), and `_SCHEMA_VERSION` is not bumped (EXECUTABLE_SPEC §3).

### MEM-STATE-01 (`docs/campaigns/MEM_STATE_01_Memory_2026-12-01/EXECUTABLE_SPEC.md`)

- **`memory.list` keyset enumeration (#230, M-C2).** A separate read operation walks one or more namespaces by a `(recorded_at, record_id)` keyset cursor, with the M-C1 selectors (`author`, `recorded_after`, `idempotency_key`) and tag filters, and no query or ranking; `search` still needs a query and drops zero-relevance records (spec correction X4). MCP schema/handler, CLI and remote client carry it, and the capability manifest lists it. Tests: `tests/conformance/test_store_list_page.py`, `tests/security/test_list_isolation.py`, `tests/unit/test_list_parity.py`.
- **Hydrate sections, deadline, and dropped-record attribution (#219, M-G).** `HydrationRequest.sections` restricts the search to the chosen memory classes and returns each as a section, even when empty. `deadline_ms` (1..120000) bounds the whole hydrate with one cooperative deadline: Postgres `SET LOCAL statement_timeout`, a SQLite progress handler, planner stage boundaries and per-record allocator checks. Only when the request carried a deadline can an exhausted one return a typed `OperationStatus.DEFERRED` instead of an empty success (option A, CTO answer; L9-UNKNOWN-001). Each section carries per-record attribution: author (`provenance.source_agent_id`), `recorded_at`, and the ranking trust factor as `effective_trust`. A class whose matching records were all dropped appears with its `dropped_record_ids` and an explicit warning. The CLI carries `--section`/`--deadline-ms` (exit 2 = deferred); the remote client sends the new arguments only when set (M-0).
- **Correction records and the current view (#231, M-E, R3 = AUTHORITY).** A write that carries `corrects:<record_id>` and names the target in `references` is checked at admission in `services/corrections.py`: the tag must be a canonical id, the id must be listed in `references`, and the target must be in the same tenant and namespace, checked only after authorization allows the write (F12). It needs only WRITE and retires nothing (ADR-007 unchanged, F06). Reverse lookup `RecordStore.list_referencing_records` on all three stores; Postgres uses `@> ANY(jsonb[])` on a new GIN index (`idx_records_references`). A hit named by an active correction gets one `matched_by` entry `superseded-pending:<correction id>` per correction and is stably ranked above what it corrects; scores are unchanged, and no response field is added (D22), so a 3.0.1 client parses the marks. Hydrate names each served superseded-pending record in warnings, which `result_digest` does not cover. `MemoryService.current_view` returns the newest active record for a `decision:<id>` or `constraint:<id>` key that no active correction names, as an ordinary authorized, logged search. Retirement stays with maintenance.
- **Credentials block at quarantine review; credentialed URLs redacted (#232, D44, D49).** Every credential type admission redacts now blocks an automated release of a quarantined record: a record carrying one goes to a person instead of an automated verdict. Credentialed URLs are redacted during normalization, so the content digest carries no secret.

### Merged

#219 (`47b70a7`), #232 (`357361a`), #231 (`cb02d67`), #230 (`e879240`).

### Not in 3.3.0

- SONAR-CI (#234, D50). The diagnostic pull request adds `-Dsonar.qualitygate.wait=true` so a failed SonarCloud Compute Engine task reaches the job log. The diagnostic succeeded at what it was built to show: the CE task fails server-side (`CE Task finished abnormally with status: FAILED`) on every attempt, so the wait turns a silently cancelled check into a red `validate` job. The wait is not merged until SonarCloud processes this project again; merging it now would make every pull request's `validate` red for a server-side cause.
- GRAPH-ON (c): the Graphiti projection and Neo4j graph backend on by default in the hosted profile. It stays design-only in this release: the carrier guard (`Dockerfile:100-107`) refuses both backends, and changing that protected file needs an operator ruling.
- 3.4.0: M-F export and M-H3 (D-MAINT). `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/EXECUTABLE_SPEC.md` §3 places them in 3.4.0.

## Unreleased — maintenance executes on C1 through l9-deploy (D-MAINT)

Not in 3.3.0: the released workflow ran the maintain job on `ubuntu-latest`, which cannot reach the canonical store (no published port; the name resolves only on C1's `l9-runtime`). The fix is a workflow-and-documentation change with no package code, so it needs no new tag to take effect; it is recorded here for the next release (3.4.0).

- `.github/workflows/nightly-maintenance.yml` remains the single schedule (MAINT-SCHED1) and the 02:00 America/New_York gate. It now runs on the repository's own C1 runner (labels `self-hosted, l9-memory`) and executes `l9-memory maintain --all-granted` inside the release container `l9-graphiti-memory-app-1` (`docker exec`), which carries the store DSN. The memory repository holds no database credential.
- `Quantum-L9/l9-deploy`'s `secondary-runner.yml` provisions that repository-scoped runner at `/opt/actions-runner-l9-memory`; the deployment runner at `/opt/actions-runner` is untouched. The maintenance job uploads its receipt as an artifact with 90-day retention (DMAINT1: first run is a release-sealed dry run; the master merges).
- ADR-075 gains the 2026-12-02 amendment; RUNBOOK "Nightly scheduled run" documents the runner labels and the maintenance environment settings. Tests: `tests/unit/test_nightly_maintenance_schedule.py`.
- The gate calls `python3`; C1 has no `python` on PATH. The first dry run reached the release container and was refused by the deployed 3.0.0 CLI, which predates `--all-granted`; full proof waits for the v3.4.0 C1 deploy.

### v3.4.0 scope amendment (GRAPH-ON)

The 2026-12-02 operator release specification amendment makes Graphiti projection and Neo4j graph intelligence a mandatory v3.4.0 release gate: a graph-enabled production carrier, exactly one active Graphiti projection, a continuously supervised outbox worker, a bounded Neo4j reader over a fresh Cursor-owned Neo4j 5.26.31 + GDS 2.13.13 substrate, and a native graph capability census with disposition and proof. M-F governed export is retained, D-MAINT remains the operational dependency, M-H3 is revised to a native-first residual, and the legacy graph is excluded. The amendment is incorporated in `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/EXECUTABLE_SPEC.md` (sections 3–6, 8, 10) and the 3.3.0 handoff.

### v3.4.0 build progress (2026-12-02)

The GRAPH-ON carrier is merged: the image installs the `graph-intelligence` extra and bakes `facts-v9.yaml` at `/etc/l9-memory/projections/`; the guard admits exactly two profiles (legacy graph-off, or manifest with a readable manifest, `NEO4J_URI` and `GRAPHITI_MCP_URL`); `.dockerignore` allow-lists the manifest. In manifest mode the carrier supervises the continuous worker (`l9-memory-worker --interval`, default 5 s) beside the server and stops the container if either exits; graph-off keeps the plain server exec. `/readyz` publishes `projection_runtime` and, when the reader exists, the `graph` block (G34-B/G34-08).

M-F governed export (G34-E, lane L14) ships in the same release: digest-bound as-of bundles over all record states, deletion winning over as-of, consent-bound and quarantined records excluded with counts, a ceiling that refuses rather than truncates, and `CheckpointIntegrity` sealing with optional HMAC (`L9_MEMORY_EXPORT_SIGNING_KEY`). It is reachable as `l9-memory export` and as the `memory.export` MCP tool (25 canonical tools), both converging on `MemoryService.export_bundle`.

G34-C (`docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md`) pins graphiti-core 0.30.2 and MCP server v0.30.2 and classifies all 13 MCP tools with dispositions. G34-E M-H3 (`M_H3_NATIVE_FIRST_ASSESSMENT.md`) closes the native-first review with evidence: no native feature meets the governed proposal requirement; the canonical residual's disposition is pending a CTO decision (no decision ID exists yet) and is not a release gate.

The deployment profile is not yet flipped: its exact delta is recorded in `PROFILE_DELTA_3.4.0_GRAPH_ON.md` and waits on the CTO-forwarded Cursor Neo4j/GDS substrate handoff. The same handoff unblocks G34-02/G34-04/G34-D live qualification, the release receipt, and the single C1 deploy.
