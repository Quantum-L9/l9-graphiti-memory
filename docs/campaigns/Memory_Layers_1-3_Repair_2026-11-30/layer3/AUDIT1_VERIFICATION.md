> **Reconstructed 2026-12-01** from the CTO session transcript (original written 2026-11-22). Verbatim. Verification of audit 1 only; audits 2 and 3 were verified directly into §1 of [`CAMPAIGN_SPEC.md`](CAMPAIGN_SPEC.md), which is the findings register for all three audits.

# Layer 3 — Audit 1/3 verification ledger

Audit: `Deep_-_layer3-audit-16491abad7e5.tar.gz` (14 findings, revision 16491ab)
Verified against: `origin/main` = `16491ab` (unchanged since audit), 2026-11-22
Verifier: CTO - Memory Layer 3 (source reads, this session)

| ID | Sev | Verdict | Evidence (origin/main) | Note |
|---|---|---|---|---|
| L3-001 | P1 | CONFIRMED | `active/redis_adapters.py:210-217` `f"{prefix}:agent:{a}:{i}:…"`; `active/models.py:34` `_ID_PATTERN` allows `:` | `("a:b","c")` and `("a","b:c")` → same key |
| L3-002 | P1 | CONFIRMED | `redis_adapters.py:373` `_require_lease` then `:188` `_CAS` Lua checks presence key only; `renew` `:317`, `unregister` `:354` GET-then-mutate | TOCTOU across awaits |
| L3-003 | P2 | CONFIRMED | `_CAS` `local v=0` on missing key; `inmemory.py:228` counter survives until unregister (`:211`) | version resets after TTL in Redis only |
| L3-004 | P2 | CONFIRMED | `redis_adapters.py:426` returns None; `inmemory.py:265-272` newest live candidate | adapter divergence |
| L3-005 | P2 | CONFIRMED | `active/client.py:576` one page `limit=100`, `next_cursor` dropped | |
| L3-006 | P2 | CONFIRMED | `client.py` `subscribe` unregistered; `close` cancels heartbeat + lease only | |
| L3-007 | P2 | CONFIRMED | `redis_adapters.py:564` group=None → `.global` only; in-memory `_matches` wildcard | |
| L3-008 | P2 | CONFIRMED | `redis_adapters.py:595-607` unguarded `json.loads`/`AgentEvent(...)`; except catches `redis_error_cls` only | |
| L3-009 | P2 | CONFIRMED | `active/credentials.py:144-148` raw userinfo in netloc, no quote, no `_validate_redis_url` on this branch | |
| L3-010 | P1 | CONFIRMED | `integrations/gate_client.py:104` default `"accepted"`; `:123` status OR `accepted is True`; status overrides `accepted: false` | fabricated admission |
| L3-011 | P2 | CONFIRMED (fix needs SDK contract) | `gate_client.py:134` packet_id from request; `:140` correlation copied, never compared | resolve Gate_SDK semantics first (`Gate_SDK/src/constellation_node_sdk/gate/client.py:112-248`) |
| L3-012 | P2 | CONFIRMED | `MAX_CONTEXT_BYTES` defined `models.py:36`, referenced nowhere else in `src/` | |
| L3-013 | P2 | CONFIRMED (cross-consumer) | `server.py:179-182` -32010 / -32602 for tool execution | consumers: `remote_client.py:568-570` maps -32010; `remote_client.py:672`, TS `index.ts:224`, Cursor-Governance `ops/memory/hosted_hook_transport.py:627` already read `isError` |
| L3-014 | P1 | CONFIRMED | `clients/typescript/src/index.ts:107` http/https any host; `:231` always Bearer | |

Result: 14/14 CONFIRMED at source level. 0 refuted, 0 already fixed. No live reproduction.

## Collision map vs open L1/L2 PRs (10 open: #147–#156)

| L3 surface | Open-PR overlap | Risk |
|---|---|---|
| `active/redis_adapters.py`, `inmemory.py`, `models.py`, `client.py`, `credentials.py` | none | clear |
| `integrations/gate_client.py` | none | clear |
| `clients/typescript/**` | none | clear |
| `server.py` `MCPServer.handle` (~L143-185) | #155 (L2-x, L116-120), #156 (L2-r, ~L810) | same file, disjoint hunks — confirm with L1 CTO |
| `remote_client.py` | none | clear |
| `tests/unit/test_mcp_tool_key_error_mapping.py` | #155 | L3-013 must add a new test file, not edit this one |
| `tests/unit/test_active_memory_runtime.py` | #156 | L3 adds new test files only |
| `docs/adr/` numbering | L1 lanes contesting ADR-109/110 | L3 ADR numbers must come from L1 CTO |

## Draft lane cut (pending audits 2 and 3)

| Lane | Findings | Files owned |
|---|---|---|
| L3-ACT | 001, 002, 003, 004, 007, 008, 012 | `active/redis_adapters.py`, `active/inmemory.py`, `active/models.py` |
| L3-SES | 005, 006 | `active/client.py` |
| L3-CRED | 009 | `active/credentials.py` |
| L3-GATE | 010, 011 | `integrations/gate_client.py`, constellation bridge |
| L3-MCP | 013, 014 | `server.py` handle(), `remote_client.py`, `clients/typescript/**` |
