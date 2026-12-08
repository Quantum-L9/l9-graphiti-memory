# CTO ASSIGN MEM-I9 to pool slot P4 (MEM-CAMPAIGN): a truncated window is never reported as proven-empty

Repo: Quantum-L9/l9-graphiti-memory. Use a fresh worktree from origin/main, separate from your CG#1649 work.

Authority:
- MEM-AUDIT follow-up findings F1 and F2 (2026-12-08 11:38Z).
- MEM5: no new semantic primitives, and no weakened verification.

## Findings (auditor, against v3.4.5 e2784039; re-verify at fresh main)
- **F1.** `retrieval/planner.py:338-345,469` reports a capped candidate window that yields no hits as NO_HITS. `contracts/receipts.py:297-315` `HydrationResult` carries no truncation signal. See also `retrieval/budget.py:145,154-165`. The consumer reads NO_HITS as proven-empty memory.
- **F2.** `contracts/receipts.py:255-259`: `candidate_window_truncated` defaults to False, so False means either "not truncated" or "not reported".

## WORK
1. Re-verify F1 and F2 at fresh main. Cite file:line. If either no longer holds, say so in the spec and drop it.
2. **F1, with no new status and no new field if avoidable.** When the candidate window was truncated, search and hydrate must not report NO_HITS:
   - Report the existing PARTIAL status, with the reason in the existing warnings or `stores_failed` field, the way MEM-I8b reports refused rows.
   - If hydrate's result really cannot express this with existing fields, STOP and send a CTO-QUESTION naming the smallest option.
3. **F2: make "not reported" distinguishable from "not truncated".**
   - Preferred: the planner always stamps `candidate_window_truncated` explicitly on every receipt it produces, and the field's default becomes `None`, meaning "not reported".
   - Before changing the default, list every in-repo consumer, plus the wire/MCP schema, that reads this field. Changing its type is a contract change: describe it in the spec and append an ADR note with status Proposed.
   - If a schema change is unavoidable, it must be additive and backward-readable. Say in the PR exactly what a consumer sees for an old receipt.
4. **Witnesses:**
   - a truncated window with zero hits gives PARTIAL, never NO_HITS, for both search and hydrate;
   - a complete window with zero hits still gives NO_HITS;
   - every planner-produced receipt carries an explicit True or False;
   - an unstamped receipt reads as "not reported".
5. Write this lane text plus the re-verification as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I9.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I9.md`
- `src/l9_graphite_memory/retrieval/planner.py`, `retrieval/budget.py`
- `src/l9_graphite_memory/contracts/receipts.py`
- `services/memory_service.py`, only for the hydrate status mapping
- the matching ADR (append only, status Proposed)
- new test files under `tests/unit`. Existing tests stay unchanged; ask before changing any.

## NON-GOALS
- The Cursor-Governance consumer change: CG `proven_empty` accepting only an explicit False. That lane belongs to the CG CTO, and I will route it. Name it in the spec.
- No new retrieval framework. No grant, namespace or admission change. No release. No C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I9.md`
- A truncated window never yields NO_HITS from search or hydrate, proven by tests.
- `candidate_window_truncated` distinguishes "not reported" from False, and every planner-produced receipt stamps it explicitly, proven by tests.
- Any contract change is additive and documented in an ADR note. No existing test is changed without a grant.
- The PR touches only the WRITE PATHS.

## PUBLISH
1. Make a scoped commit.
2. Run `begin`, then `authorize-release`, as separate calls.
3. Run `PR_REMEDIATE=0 make pr`. Base: main.
4. Subscribe to the PR, repair CI at the root, and resolve every thread.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM24.

---

## Re-verification at main abcccc3 (2026-12-08)

- **F1 holds.** `NO_HITS` is not a status in this repository; it is the Cursor-Governance consumer's reading of a `COMPLETE` receipt with no hit (CG `ops/memory/control_plane_client.py` `_read_status`, MEM-G1). At main, `retrieval/planner.py:352-357` sets the status from store and strategy failures only: a window the store reported truncated (`planner.py:222`, stamped at `:481`) with no failure ends `COMPLETE`, and with no hit it reads as proven-empty. `retrieval/budget.py:145` passes `search.status` through to `HydrationResult`, so hydrate inherits the same `COMPLETE`.
- **F2 holds.** `contracts/receipts.py:255-259` declares `candidate_window_truncated: bool = False`; ADR-039 (lines 104-106) records False as "not proven truncated". A receipt built without a window report is indistinguishable from one whose window was not full.

## F1 resolution (no new status, no new field)

- `retrieval/planner.py`: after ranking, when the window was truncated, no hit is returned and the status would be `COMPLETE`, the planner records `stores_failed["candidate-window"]` (`TRUNCATED_WINDOW_STORE_KEY`) with the reason and the status becomes `PARTIAL`, through the same `stores_failed` path MEM-I8b uses for refused rows. A truncated window that served hits keeps its status; the field still flags it.
- `retrieval/budget.py`: hydrate already carries the search status, so it is `PARTIAL` too; it adds a warning naming the truncation to its existing `warnings`. `HydrationResult` can express this with existing fields, so `services/memory_service.py` is unchanged.
- Witnesses: `tests/unit/test_mem_i9_truncated_window.py` (search and hydrate, truncated and complete windows, every store backend). Four fail with the planner change reverted.

## F2 resolution (CTO answer MEM-Q27)

- **Readers of the field:**
  - `retrieval/planner.py`, the only producer: it builds every `SearchReceipt` (`planner.py:467`).
  - `retrieval/budget.py` (new MEM-I9 warning).
  - `remote_client.py:1130`, which parses `SearchReceipt` from the wire with the pydantic model.
  - The tests `tests/regression/test_l1_sto_f01_search_window.py`, `tests/regression/test_l1_svc2_tenant_reads_truncation_deletion.py:363,376` and `tests/conformance/test_store_contract.py:335`.
  - ADR-039 and ADR-007.
  - There is no checked-in JSON or MCP schema; the wire schema is the pydantic model.
- **Contract change:** `candidate_window_truncated: bool | None = None`, where `None` means "not reported". Recorded as an ADR-039 amendment (2026-12-08, status Proposed).
- **Stamp:** the planner stamps an explicit `True` or `False` on every receipt, `FAILED` and `DEFERRED` included. So the wire never carries `null` from it, and an older client whose field is plain `bool` still validates every receipt.
- **What a consumer sees for an old receipt:** a receipt without the field reads as `None` ("not reported"); one with `False` reads as `False`. Cursor-Governance already treats a missing value as unknown and accepts only an explicit `False` as proven-complete (MEM-G1).
- **The one granted test change:** in `test_l1_sto_f01_search_window.py`, `test_search_receipt_truncation_defaults_to_not_truncated` became `test_search_receipt_truncation_defaults_to_not_reported`. Its assertion changed from `assert receipt.candidate_window_truncated is False` to `assert receipt.candidate_window_truncated is None`.
- **Witnesses** (`tests/unit/test_mem_i9_truncated_window.py`):
  - every planner receipt carries a boolean, on the complete, partial and failed paths and in its JSON form;
  - an unstamped receipt reads `None`;
  - a stamped `False` reads `False`.

## Pre-existing finding (not this lane)

In a combined run of `tests/unit tests/regression tests/conformance tests/integration -k "search or receipt or remote or mcp or contract or hydrat or schema or cli"`, two tests fail with `JSONDecodeError`:
- `tests/integration/test_remote_consumer.py::test_every_lifecycle_command_reaches_the_hosted_service`
- `::test_another_agent_sees_the_record_but_keeps_its_own_grant`

The same two fail with main's source restored, and both pass when the file runs alone (21/21). The failure depends on test order: state leaks from an earlier test. It was reported to the CTO and not changed here.

## Consumer change routed elsewhere (non-goal)

Cursor-Governance `ops/memory/receipts.py` `SearchReceipt.proven_empty` already treats an absent or non-boolean `candidate_window_truncated` as unknown and accepts only an explicit `False` (MEM-G1, CG#1622). Any further consumer change belongs to the CG CTO.
