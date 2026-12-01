> **Reconstructed 2026-12-01.** The container was reset and the scratchpad copy was lost. This file was rebuilt by replaying, from the CTO session transcript, the original write (2026-11-22) and the three edits that succeeded (status and decisions update, D1–D7 rulings, §10 swarm roster). One edit failed in the original session and is not applied. Content is otherwise verbatim; section numbering and the "57 work items" count are as compiled (one item, ADP-27, was added later, see `PR166_VERDICT.md`). The status line reflects the moment of launch.

# Layer 3 campaign execution pack v2: `l9-graphiti-memory` agent-interaction repair

| Field | Value |
|---|---|
| Campaign id | `layer3-memory-agent-interaction-repair-v1` |
| Pack revision | v2 (hardened 2026-11-22 after an independent review: 2 BLOCKER, 12 MAJOR, 6 MINOR defects in v1, all dispositioned in §9) |
| Base | `origin/main` `16491ab` (release 3.1.0) · Gate_SDK pinned `constellation-node-sdk` 1.0.1 @ `a770e85` (`uv.lock:467-469`) |
| CTO | `CTO - Memory Layer 3` · campaign type: **memory patch and repair** (not CI) |
| Inputs | Audit 1 "Deep" (14) · Audit 2 "Fable" (41: 12 duplicates, 29 new) · Audit 3 "Opus" (28: 19 duplicates, 9 new) = 84 IDs, all mapped (§1) |
| Status | D1–D7 RULED (operator 2026-11-22: "accept suggestions … keep it surgical") · **BLOCKED ON**: L1 collision confirmation (§6) |

## 0. Hard constraints (apply to every lane)

1. **Layer 3 only.** It does not edit, rebase or block any L1/L2 PR. The open PRs are #147–#156, with file list at audit time in `openpr_files.txt`.
2. **Forbidden files** (owned by open PRs). Any change needed there goes to the hand-off lane XL (§3), never to a coding lane:
   - `runtime.py` (#154, #156)
   - `config/models.py`, `config/loader.py` (#155)
   - `contracts/**` (#153, #154)
   - `authz/policy.py` (#153)
   - `services/memory_service.py` (#151)
   - `tools/assurance/render_active_memory_redis_acl.py` (#147)
   - `docs/adr/ADR-097-*` (#156)
   - `tests/conftest.py` (#150)
   - `tests/unit/test_active_memory_runtime.py` (#156)
   - `tests/unit/test_mcp_tool_key_error_mapping.py` (#155)
3. **No new ADR numbers.** `tools/assurance/validate_adrs.py:66` pins ADR-001..108, and L1 is contesting ADR-109. Every contract change is a dated `## Amendment — … (2026-11-22)` section on an existing ADR, which is the repo's convention (e.g. `ADR-098:252,290`). An amendment changes no README index row. If the L1 CTO rules that a change must supersede rather than amend, it allocates the number and the README row.
4. **Existing tests** that a ruled contract change makes obsolete may be edited, but only those named for the lane in §3. Every fix also adds a new regression test `tests/regression/test_l3_<lane>_<id>.py`, or `tests/conformance/active/test_l3_*.py` for adapter-parity contracts. The new test must be red on `16491ab` and green on the branch.
5. **Compatibility.**
   - Public exception types keep their old bases as mixins: `ValueError` stays catchable (A-19).
   - Public signatures keep their arity unless the ADR amendment names the break.
   - The Redis key and channel layout stays inside the deployed ACL patterns `{prefix}:v1:{hash}:agent:*|group:*|role:*` and `{chan}.v1.{hash}.global|group.*` (`resources/active_memory_redis_capabilities.yaml:15-21`).
7. **Surgical rule (operator, 2026-11-22).** No fix may create work for anyone else. Specifically:
   - It must not change how agents reach or use memory. That covers: MCP tool names and arguments; authorization-refusal codes (`-32001`/`-32010`, which stay as they are); the hook and CLI paths; the Python package API that Cursor-Governance consumes (pinned `l9-graphite-memory==3.0.1`); and the bots' vendored TS clients (SEO-Bot, Website-Bot, LLM-Router).
   - Every PR proves this: existing tests outside the lane's named edit list pass **unmodified**.
   - A lane that finds a fix needs more changes elsewhere stops and writes `CTO-QUESTION:`. It does not widen the fix.
   - Evidence: the active-memory API has no consumer outside this repo (org code search, 2026-11-22). The TS consumers vendor their own copy and connect via `L9_MEMORY_URL`.
8. **Make targets** come from `main` at publish time: PR #157 (Core V2, `Makefile`/`Repo.mk`) is open. If it merges first, use its equivalent of `make validate`.
6. **Change requirements** (AGENTS.md "Change requirements"). Every PR body states contract impact, migration impact, exact wiring path, tests, the ADR amendment, and the rollback condition.

## 1. Finding register: 84 IDs → 57 work items

Verdicts come from source reads at `16491ab` and four read-only reviewers. Nothing was reproduced live except two regex and parser checks.

### 1a. Work items

ID key: `L3-0xx` = audit 1; `A-/B-/G-/S-` = audit 2; `AM-/AB-/GT-/SDK-/MCP-/XC-` = audit 3. The "Dups" column lists the folded duplicate IDs.

**Lane ADP**: active adapters (redis, inmemory, null, models, ports, errors, deployment, credentials)

| WI | Dups | Sev | Defect · decisive evidence | PR |
|---|---|---|---|---|
| ADP-01 | A-02, AM-001 | **P0** | `register` overwrites a live foreign lease (`redis_adapters.py:296-309`, `inmemory.py:150-152`); the instance id is discoverable via `list_active`/events. The fix is D2: the store mints the lease and `register` refuses a live foreign lease | ADP-1 |
| ADP-02 | L3-002, A-09, AM-003 | P1 | Lease checked outside the CAS (`redis:373` vs `_CAS :188`); register 4 commands, renew 5, unregister 3, with a renew/unregister resurrection race. Fix: one Lua script per lifecycle op, carrying lease id, expiry and version | ADP-1 |
| ADP-03 | L3-001, AM-008, A-18 | P1 | Ambiguous `:` join (`redis:210-217`, `models.py:34`). Fix (D5): injective length-prefixed segments **under `agent:`** (ACL-compatible, no `v1` bump) | ADP-1 |
| ADP-04 | A-18 | P3 | `_ID_PATTERN.match` accepts a trailing `\n` (`models.py:75`) → use `fullmatch` | ADP-1 |
| ADP-05 | A-10 | P2 | `unregister` with no stored lease still deletes (`redis:356`, `inmem:201`); stays idempotent without the deletion | ADP-1 |
| ADP-06 | L3-003, A-08 | P2 | CAS version restarts after TTL eviction in Redis only | ADP-2 |
| ADP-07 | L3-004, A-16, AM-009 | P2 | Adapter parity: `instance_id=None` reads, cursor format, ordering, `presence_version` scope, `put_context` on expired presence (`inmem:131,307,103,224` vs `redis:451,459,286,374`) | ADP-2 |
| ADP-08 | A-07 | P2 | `renew` never extends context TTL (60 s, `config/models.py:160`); `get_context` ignores presence | ADP-2 |
| ADP-09 | A-04 (store part) | P2 | Presence status stays `STARTING`; add a port status-update operation (SES calls it) | ADP-2 |
| ADP-10 | L3-005, A-13, AM-006 (store part) | P2 | Redis filters after paging over a re-scored ZSET (`redis:459-470`); page server-side by scope | ADP-2 |
| ADP-11 | A-01, AM-002, B-04 (store part) | P1 | Per D1′: the `ActiveStore`/`AwarenessBus` ports accept an authorized group set; `AgentScope` (`models.py:338-354`, one `group_id`) is extended; the global leg carries no group-private metadata | ADP-2 |
| ADP-12 | A-11 | P2 | No Redis timeouts (`redis:202,559`). **Store**: connect and socket timeouts. **Bus**: connect timeout plus `health_check_interval`, **no read `socket_timeout`**, which would kill an idle `listen()` | ADP-2 |
| ADP-13 | L3-012, A-12 | P2 | `MAX_CONTEXT_BYTES` (`models.py:36`) is never enforced | ADP-2 |
| ADP-14 | A-15 | P2 | Null store reads return empty, against its docstring (`null_adapters.py:16-19` vs `:81-95`) | ADP-2 |
| ADP-15 | A-19 | P3 | Error taxonomy: `DeploymentIdentityError` (`deployment.py:32`), `LifecycleTransitionError` (`lifecycle.py:24`), `CredentialResolutionError` (`credentials.py:47`) gain the `ActiveMemoryError` base and keep `ValueError`; lease mismatch gets its own type; ADP co-owns those three lines. SES and CONN no longer exist as owners of them | ADP-2 |
| ADP-16 | A-20(5) | P2 | `RedisHealth.authentication="authenticated"` default (`redis:160`) proves auth on a no-auth server | ADP-2 |
| ADP-17 | L3-009, A-17 | P2 | Password-file URL built unescaped and unvalidated (`credentials.py:144-148`): percent-encode userinfo, handle IPv6, call `_validate_redis_url` | ADP-2 |
| ADP-18 | A-21 | P3 | cjson `{}` and float precision: regression test only | ADP-2 |
| ADP-19 | `ports.py:16` | P3 | Docstring names a non-existent `active.adapters` package | ADP-2 |
| ADP-20 | L3-007, B-02, AB-001 (bus part) | P2 | `group=None`: wildcard in-memory vs `.global`-only in Redis (`redis:564`, `inmem:353-358`). One defined contract on both adapters | ADP-3 |
| ADP-21 | L3-008, B-01, AB-002 | P2 | Malformed frame → raw `ValueError`/`KeyError` ends the stream (`redis:595-607`) | ADP-3 |
| ADP-22 | B-06, AB-003 | P2 | redis-py 6.x silently reconnects pub/sub (`redis 6.4 asyncio/client.py:894-905,964-967`); emit the typed error or catch-up marker required by `ports.py:155-161` | ADP-3 |
| ADP-23 | B-07, AB-004 (in-mem part) | P3 | In-memory bus `close()` (`inmem:404-406`) leaves subscribers blocked; `set_unavailable` (`inmem:349-351`) never signals running iterators | ADP-3 |
| ADP-24 | B-08 | P3 | `publish` catches every `Exception`, masking `_dump` bugs (`redis:567-570`); health never probes SUBSCRIBE (`resources/active_memory_redis_capabilities.yaml:29`) | ADP-3 |
| ADP-25 | AB-005 | P3 | `publish` does not check `event.deployment_id` against the bound deployment | ADP-3 |
| ADP-26 | B-05, AB-004, L3-006 (bus part) | P2 | Port-level subscribe-ready signal (eager subscribe) so SES can guarantee no loss before first iteration (`ports.py:150`) | ADP-3 |

**Lane SES**: session facade (`active/client.py`, `active/lifecycle.py` except line 24, `active/__init__.py`)

| WI | Dups | Sev | Defect · evidence | Depends |
|---|---|---|---|---|
| SES-01 | A-02 (client part) | P0 | Client stops minting leases (`client.py:378-385`) and consumes the store-issued lease | ADP-01 |
| SES-02 | A-01, AM-002, B-04 (client part) | P1 | D1′ enforcement: peer reads, `list_active` and `subscribe` are limited to the session's authorized groups (`client.py:544-593`) | ADP-11 |
| SES-03 | L3-005, A-13, AM-006 (client part) | P2 | `list_active` drains cursor pages with a bound (`client.py:576`) | ADP-10 |
| SES-04 | L3-006, B-05, AB-004 (client part) | P2 | `subscribe`: state guard (CLOSED/FAILED/NEW refused), uses the ready signal, `close()` terminates owned iterators | ADP-26 |
| SES-05 | A-04 (client part) | P2 | Session publishes ACTIVE/DRAINING status via the port op | ADP-09 |
| SES-06 | A-05 | P2 | `close()` from REGISTERING/RESYNCHRONIZING/RE_REGISTERING reaches CLOSED (`client.py:617-642`; `lifecycle.py:44-70`), and the cancel-after-register orphan lease is released | — |
| SES-07 | A-06, AM-007 | P2 | Unexpected heartbeat exception ends the loop permanently (`client.py:433-442`); bounded restart, or transition to FAILED with a typed signal | — |
| SES-08 | A-14, AM-005 | P2 | Re-registration silently drops context and resets the version: emit UNREGISTERED for the old instance and raise a typed signal to the consumer | — |
| SES-09 | B-03, AB-001 (client part) | P2 | Fan-out legs share one logical `event_id` (or carry a de-dup key) (`client.py:401-412`) | ADP-20 |
| SES-10 | B-09 | P3 | `replace_context` cannot set `observations`/`graph_references` (`client.py:510-539`) | ADP-13 |
| SES-11 | A-20(1,2,3,7), XC-001 | P3 | Unused `resync_backoff_seconds` (`client.py:72,120,223`); `ActiveAgentClient.close` skips bus close on a store error (`:269-270`); binding `health` "never raise" catches one type (`:150,178-181`); `assert` guards (`:449,533`) | — |

**Lane GATE**: `integrations/gate_client.py`, `integrations/constellation.py`, `integrations/transport_packet.py`, `integrations/session.py`, `services/generated_data.py` (line 62 only), `sdk.py`

| WI | Dups | Sev | Defect · evidence |
|---|---|---|---|
| GATE-01 | L3-010, G-01, GT-001 | P1 | D3: a missing, empty, non-mapping or unknown status, or a contradictory `accepted`, raises `GateMalformedReceiptError` (`gate_client.py:102-104,123`). Evidence: `{}`, `None` and `{'error':..}` → `accepted=True`; `{'status':'garbage'}` → `accepted=False` |
| GATE-02 | G-02, GT-001 | P2 | D3: the bridge raises on `accepted=False` (`constellation.py:124-134`) |
| GATE-03 | L3-011, G-03, GT-002 | **P1** (audit-3 rating kept) | Correlation: require `response.header.correlation_id == request.header.correlation_id`. SDK v1.0.1 defaults it to `str(packet_id)` (`packet.py:282`) and `derive` preserves it (`packet.py:121`). Stop synthesizing `receipt.packet_id` from the request |
| GATE-04 | GT-004 | P2 | Lineage check is tautological (`transport_packet.py:125-156`, `constellation.py:105-114`); read the SDK-native `TransportLineage` root_id/generation (`packet.py:38,141-144`) |
| GATE-05 | G-06, GT-006 | P2 | Error classes (`gate_client.py:60,84-93`): pre-send policy `ValueError` → a new pre-send error; 404/429 split from unavailable; add "outcome unknown" for timeout/5xx after send; wrap receipt `ValidationError`; map `TransportValidationError` and stray `OSError` |
| GATE-06 | G-08 | P2 | Pass `idempotency_key` (`packet.py:258`) from the request into the packet (`transport_packet.py:182-187`). `packet_id` stays `uuid4` per SDK (`packet.py:264`); de-duplication is by key, and no stable `packet_id` is promised |
| GATE-07 | G-09 | P3 | `ahealth` reads the body's `ok`/`status` (`gate_client.py:228-242`) |
| GATE-08 | G-10 | P3 | Normalize or reject a padded `trace_id` once, in `dispatch_root` (`constellation.py:93,121` vs `transport_packet.py:186,197`) |
| GATE-09 | G-11 | P2 | Principal attribution wins: `integrations/session.py:68` and `services/generated_data.py:62`. Check fixtures carrying `source_agent_id` (e.g. `tests/fixtures/control_plane/continuation_candidate.json`) for idempotency or fingerprint movement |
| GATE-10 | GT-003, G-04 | P2 (re-opened) | Evaluate SDK `provenance: RoutingProvenance` (`packet.py:261`) against ADR-026:61-65. Attach it if it fits; otherwise close with a written ADR-026 amendment stating per-agent authority does not cross the boundary |
| GATE-11 | S-01 | P3 | `MemorySDK.principal` is publicly rebindable (`sdk.py:62`) → read-only property |

**Lane MCP**: `server.py` (`MCPServer.handle`, `_human_door_principal` docstring only), `remote_client.py` (whole file), `clients/typescript/**`, `docs/REMOTE_MCP_CONTRACT.md`, a coordinated Cursor-Governance PR

| WI | Dups | Sev | Defect · evidence |
|---|---|---|---|
| MCP-01 | L3-014 | P1 | TS client sends a Bearer token over plaintext HTTP to any host (`index.ts:107,231`). Fix per D7: refuse `http:` **only to public hosts**. Plaintext stays allowed for loopback, single-label service names (`http://memory:8080`), `.local`/`.internal`/`.lan`, and RFC1918/ULA IPs. The repo's own `http://memory.local` tests and the bots' Docker-network URLs keep working. TS 3.0.0 → 3.0.1 |
| MCP-02 | L3-013, MCP-002 | P2 | D4, surgical: only input-value and domain execution failures (`ValueError`/`TypeError` from a handler, non-authorization `L9MemoryError`) become `{isError:true}` results (`server.py:170-189`). **Authorization/authentication refusals keep `-32010`/`-32001`**, and the envelope and unknown-tool errors keep `-32602`/`-32601`. Same PR: `remote_client.py` maps the new `isError` results to the **same** typed exceptions it raises today, so `RemoteMemoryClient` callers see no change. Cursor-Governance `tests/ops/memory/test_cross_repo_lifecycle.py:1292` (authorization refusal) stays valid unmodified |
| MCP-03 | SDK-001 | P1 | The in-repo client cannot reach the hosted OAuth door (`remote_client.py:223-298`; ADR-100 via `ARCHITECTURE.md:29-43`). Add a bearer token-provider credential source (callable, no refresh logic in this campaign) |
| MCP-04 | SDK-002 | P2 | Add `RemoteFailureKind.OUTCOME_UNKNOWN` (`remote_client.py:134-147`) for a timeout or 5xx after send, and generate `idempotency_key` client-side for writes that lack one |
| MCP-05 | MCP-003 | P3 | Any request without `id` (a notification) returns None; currently only `notifications/initialized` does (`server.py:158`) |
| MCP-06 | MCP-001 | P3 | D6 docs: `_human_door_principal` docstring (`server.py:295-313`) plus an ADR-083 amendment; RUNBOOK lines go to XL |

**Lane XL**: cross-layer hand-off, held. It runs only after the L1 CTO ruling (§6), and either goes to the owning L1/L2 lane or lands after that PR merges.

| WI | Dups | Sev | Item | Blocked file (owner) |
|---|---|---|---|---|
| XL-01 | A-20(6) | P2 | `build_runtime` leaks the active binding on service-init failure (`runtime.py:318-325`) | `runtime.py` (#154) |
| XL-02 | A-20(4) | P3 | `_run_sync` keeps no task reference (`runtime.py:98-106`) | `runtime.py` (#154/#156) |
| XL-03 | AM-004 | P2 | Validator `presence_ttl > heartbeat_interval` (and context ≥ presence) (`config/models.py:332-336`) | `config/models.py` (#155) |
| XL-04 | A-03 | P2 | `ActiveMemoryBinding.store/.bus` made private (`client.py:114-115`), with `adapters/factory.py:165-173,231-239` and the test edits `tests/unit/test_active_memory_runtime.py:53-54` (#156) and `tests/integration/test_active_memory_redis_live.py:263`. The `client.py` half lands in SES after the ruling | test file (#156) |
| XL-05 | MCP-02 tail | P2 | Assertions in `tests/unit/test_mcp_tool_key_error_mapping.py:57,71` that D4 obsoletes | test file (#155) |
| XL-06 | D1′ boundary | P1 | If D1′ = B: bind groups to the authenticated principal (`authz/policy.py`, #153) and per-group ACL rendering (`render_active_memory_redis_acl.py`, #147) | #153, #147 |
| XL-07 | B-08, D1 | P3 | ADR-097 amendment (bus health includes SUBSCRIBE; group visibility per D1′) | ADR-097 (#156) |
| XL-08 | G-05, D6 | P3 | `RUNBOOK.md:1169-1171` (`HealthReport.gate` overclaim) and the human-door wording | none (clear). Kept in XL only to keep RUNBOOK single-owner |

### 1b. Closed: no repair

| ID | Reason |
|---|---|
| G-05 (code) | Intended: Gate is a library surface the consumer injects (`docs/REMAINING_PRODUCTION_PROOF.md:41`). Docs fix in XL-08 |
| G-07, GT-005 | The loop-safety concern is refuted: the SDK makes a new `httpx.AsyncClient` per call (`client.py:82,102` at v1.0.1). An async bridge is a feature: out of scope |
| SDK-003 | The admin and maintenance tools are absent from `MemorySDK` by surface choice: out of scope |
| S-01 (rest) | `health()` without a principal, no async form, graph import cost: scope choices |
| MCP-004 | Refuted by its own auditor (KeyError classification is correct) |
| SDK-002 (server part) | Server-side cancellation of `run_in_executor` (`server.py:216-234`) is out of scope; the client-side outcome-unknown kind (MCP-04) covers the consumer |

Coverage: all 84 audit IDs appear in §1a or §1b (checked mechanically).

## 2. Decisions

| # | Decision | Status |
|---|---|---|
| D1 | Groups are an authorization boundary inside a deployment | DECIDED yes (2026-11-22), **refinement D1′ required**, see below |
| D2 | The store mints and verifies leases atomically; `register` refuses a live foreign lease | DECIDED yes |
| D3 | Gate: a missing, unknown or contradictory status, or `accepted=False`, raises | DECIDED yes |
| D4 | MCP tool failures → `isError` results, with the client updated in the same PR | DECIDED yes, **surgical scope**: authorization refusals keep their codes; no Cursor-Governance change (MCP-02) |
| D5 | Injective key encoding, no migration | DECIDED yes. The encoding must stay inside the deployed ACL patterns (no `v1` bump), proven by a new case in `tests/unit/active/test_redis_acl_renderer.py` |
| D1′ (**RULED A**) | Where the group authority comes from. Today `group_ids`/`principal_id` are caller arguments (`client.py:233,291,303`; `models.py:116` "Requested … group scopes") and the Redis ACL grants the whole deployment prefix, so client- or store-side checks bind only SDK callers, not holders of the deployment credential | **A (ruled):** enforce D1 in the store and bus ports and the session as SDK policy (ADP-11, SES-02), and record in the ADR-065 amendment that it is not a credential-level boundary. **B (follow-on, XL-06):** principal-bound groups plus per-group ACLs, which needs #153 and #147 merged |
| D6 (**RULED**) | `L9_MEMORY_HUMAN_DOOR_SECRET` grants admin on presence alone | Keep it as a documented local-stdio presence flag (MCP-06, XL-08). HTTP already ignores it (`server.py:401-415`), and Cursor-Governance strips it from agents (`ops/memory/agent_assertion.py:13`) |
| D7 (**RULED, surgical**) | MCP-01 must not break existing users | Refuse plaintext `http:` to **public** hosts only; private, local and service-name hosts are unchanged (MCP-01). No opt-in flag, no breaking change, TS 3.0.1 |

## 3. Lanes: fixed pool of five

| Slot | Lane | Owns (exclusive) | Existing tests it may edit | PRs and base |
|---|---|---|---|---|
| 1 | ADP | `active/redis_adapters.py`, `active/inmemory.py`, `active/null_adapters.py`, `active/models.py`, `active/ports.py`, `active/errors.py`, `active/deployment.py`, `active/credentials.py`, `lifecycle.py:24` (single line, A-19) | `tests/conformance/active/test_store_contract.py` (D2 register signature), `tests/conformance/active/*` bus contract, `tests/unit/active/test_credentials.py`, `tests/unit/active/test_redis_acl_renderer.py` (new case only) | **ADP-1** (P0: ADP-01..05) on `main` → **ADP-2** stacked → **ADP-3** stacked |
| 2 | SES | `active/client.py`, `active/lifecycle.py` (except line 24), `active/__init__.py` | `tests/unit/active/test_lifecycle.py`, `tests/unit/active/test_public_subscription.py` | **SES** stacked on ADP-3 |
| 3 | GATE | the GATE files above | `tests/unit/test_canonical_gate_client.py`, `tests/unit/test_constellation_bridge.py`, `tests/unit/test_canonical_transport_packet.py`, the fixtures in GATE-09 | **GATE** on `main` |
| 4 | MCP | the MCP files above (no Cursor-Governance edit: §0.7) | `tests/integration/test_remote_mcp_http.py:497,585,591,1185`, `tests/integration/test_remote_mcp_oauth.py:325`, `tests/unit/test_remote_client.py`, `clients/typescript/tests/**` | **MCP** on `main` |
| 5 | XL | nothing until the §6 ruling | as ruled | per ruling |

Each lane amends its own ADRs (dated sections, no new numbers):

| Lane | ADR amendments |
|---|---|
| ADP | ADR-065 (D1′ scope), ADR-067 (D2 port change, error taxonomy), ADR-068 (key encoding within the ACL patterns) |
| SES | ADR-067 (lifecycle edges REGISTERING/RESYNC/RE_REG→CLOSED, re-registration signal, subscribe guard; `docs/ACTIVE_MEMORY_SDK.md`) |
| GATE | ADR-026 (D3 fail-closed, error kinds, provenance decision), ADR-060 (native lineage) |
| MCP | ADR-014, ADR-098, ADR-103, ADR-108 (D4 wire shape), ADR-083 (D6 wording); `docs/REMOTE_MCP_CONTRACT.md:345-368` |

The ADP and SES lanes both amend ADR-067, so their amendments are serialized by the stack: SES appends after ADP-2.

**Merge order:** ADP-1 → ADP-2 → ADP-3 → SES; GATE and MCP in parallel; XL per ruling.
The P0 ships first: ADP-1 is deliberately small so the takeover fix is not held behind the other 21 ADP items.

## 4. Evidence and done criteria

Per PR:
1. Each WI has a new regression test, red on `16491ab` and green on the branch, named in the PR body.
2. `make validate` passes. It runs `repo-check`, `pytest tests/unit/active tests/conformance/active tests/external_runtime`, and `scripts/validate_release.sh`, as AGENTS.md requires.
3. **ADP and SES:** `tests/conformance/active` runs with `L9_MEMORY_TEST_REDIS_URL` set (`tests/conformance/active/conftest.py:39-47`), so the Redis leg executes rather than skips. The parity contract is asserted on both adapters with identical expectations.
4. **GATE:** the receipt and bridge logic are tested with SDK-free fakes, because CI syncs no `constellation` extra (`Repo.mk` UV_SYNC_EXTRAS). One recorded run with `uv sync --extra constellation` against SDK 1.0.1 must pass. A new skip must match an existing `tools/assurance/suite_skip_allowlist.json` entry, or V-001 (ADR-101) fails.
5. **MCP:** `npm run verify:all` in `clients/typescript`. Also run Cursor-Governance `tests/ops/memory/test_cross_repo_lifecycle.py` **unmodified** against the branch's server (read-only proof, no CG commit).
6. The PR body states contract impact, migration impact, wiring path, ADR amendment and rollback condition.
7. Publication is `authorize-release`, then `PR_REMEDIATE=0 make pr`. The lane owns its PR to merge-ready, and an Analyze failure after Core `95643948` is real.

Campaign done:
- Every WI in §1a is merged, or re-dispositioned by the CTO with evidence.
- The XL items are ruled and either landed or handed to the named L1/L2 owner, with that owner's acknowledgement.
- No L1/L2 PR was edited, rebased or blocked.
- The CTO runs an integration check of the merged stack in its own session, with the conformance suite on both adapters.
- The final integrated report lists each PR with its merge SHA and residual risk. Remaining risk: B-06 depends on the redis-py 5.x behaviour, which is not installed; GATE-10 depends on the provenance decision.

## 5. Child brief (delta per lane)

Launch is via `cto_mode.py launch-spec --lane-repo Quantum-L9/l9-graphiti-memory` (MCP adds Cursor-Governance read-only, for its §4.5 proof), using the governance session source and the rendered child prompt. The task prompt for each lane contains:
- its §1a rows;
- its §3 ownership row;
- the §0 constraints;
- its §4 criteria;
- the decisions D1–D7 as ruled.

Forbidden in every task prompt: any file outside the lane's ownership, new ADR numbers, editing an open L1/L2 PR, and merging. A lane hitting a file outside its scope stops and writes `CTO-QUESTION:` in its transcript.

## 6. Pre-launch gates (in order)

1. ✅ D1–D7 ruled.
2. ✅ Operator OK to start, given 2026-11-22, conditional on the L1 check.
3. The CTO sends the §3 ownership map plus §0.2 to `CTO - Memory Layer 1` (that session only) and asks it to:
   - (a) confirm no collision with L1/L2, now that their current PR file lists may have grown since the audit snapshot;
   - (b) rule on XL-01..XL-07: absorb into the L1/L2 lane, or L3 lands it after merge;
   - (c) confirm that amendments-only ADR handling is acceptable.
4. Before launch, the CTO re-fetches the open-PR file lists and re-checks §0.2.
5. The CTO launches four coding agents (ADP, SES, GATE, MCP) in one sitting. SES starts on the ADP-1 base and stacks as ADP lands. XL is launched only if the ruling assigns it work.

## 9. Review dispositions (v1 → v2)

| # | Sev | Defect | Disposition |
|---|---|---|---|
| 1 | BLOCKER | D1 has no authority source; client-only enforcement | D1′ added; store/port enforcement ADP-11; follow-on XL-06 |
| 2 | BLOCKER | "new tests only" makes D2, A-03 and D4 impossible | Named per-lane existing-test edits; A-03 and the #155 test tail moved to XL |
| 3 | MAJOR | ADR README / amend-vs-supersede; ADR-097 collision | Amendments only (§0.3); ADR-097 → XL-07; per-lane ADR list |
| 4 | MAJOR | A-19 spans three lanes | ADP-15 single owner (co-owns 3 lines), `ValueError` kept as mixin |
| 5 | MAJOR | SES depends on the bus | Order ADP-1→2→3→SES; A-04, L3-005 and L3-006 split |
| 6 | MAJOR | MCP lane too narrow; rows out of sync | MCP owns all of `remote_client.py` + REMOTE_MCP_CONTRACT + TS tests; tables rebuilt |
| 7 | MAJOR | Wrong `generated_data.py` path | `services/generated_data.py:62` + fixture check |
| 8 | MAJOR | SDK absent in CI | SDK-free fakes + one constellation-extra run + skip allowlist |
| 9 | MAJOR | G-08 promised a stable packet_id | Corrected to key-based de-dup |
| 10 | MAJOR | L3-011, GT-004 and GT-003 are resolvable from the pinned SDK | GATE-03 / GATE-04 concrete; GATE-10 re-opened |
| 11 | MAJOR | D5 vs deployed ACLs | Encoding constrained to the existing patterns + renderer test |
| 12 | MAJOR | Wrong gates, Redis leg skipped, TS untested, version | `make validate`, `L9_MEMORY_TEST_REDIS_URL`, `npm run verify:all`, D7 |
| 13 | MAJOR | Read timeout breaks pub/sub | ADP-12 split store/bus timeouts |
| 14 | MAJOR | Cursor-Governance asserts -32010 | Authorization refusals keep their codes (MCP-02); CG test run unmodified as proof |
| 15–18, 20 | MINOR | Citations, severity drift, `ports.py:16` | Fixed in §1a (GATE-01 evidence, SES-02 scope cite, ADP-23 wording, GATE-03 kept at P1, ADP-19) |
| 19 | MINOR | P0 held behind the whole ADP batch | ADP-1 is the minimal P0 PR, first in order |

## 10. Swarm roster (launched 2026-11-22 ~21:56Z)

L1 CTO clearance was GRANTED 2026-11-22, with these conditions:
- server.py edits stay inside handle() L143-189 and L295-313;
- GATE fixtures live only in new test files;
- XL-01 is dropped (already fixed by #154);
- XL-02 lands after #154 and #156; XL-03 and XL-05 after #155; XL-04 is one PR after #156; XL-07 after #156;
- the file list of every PR goes to the L1 CTO for a merge-tree check before publish;
- #157 merges first.

| Lane | Session | Branches |
|---|---|---|
| ADP | session_013kCcgKpyHoRZaFzNiry6wQ | l3/adp-1 → adp-2 → adp-3 |
| SES | session_013kCcgNwayqkAvQzc7WcPXR | l3/ses (merges adp-N on CTO DIRECTIVE) |
| GATE | session_013kCcgNHq8PZmtHxLx6hHVQ | l3/gate |
| MCP | session_013kCcgPjncFjXiiKrfCBuNq | l3/mcp |
| XL | not launched | after #154, #155 and #156 merge |
