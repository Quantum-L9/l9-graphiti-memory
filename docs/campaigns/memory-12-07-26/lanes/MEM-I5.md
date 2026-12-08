Brief-Kind: builder

# CTO ASSIGN MEM-I5 to pool slot P1 (MEM-ISSUES) — reuse attribution distinguishes retrieval, delivery, influence, action and benefit (CG#1541, memory side)

Operator decision MEM3 (binding, verbatim excerpt): "Memory reuse attribution must distinguish retrieval, delivery, cognitive influence, resulting action and independently established benefit. … Do not bypass a denied operation or introduce another retrieval framework."

Facts at memory main (re-verify them):
- `MemoryReuseEvent` (`src/l9_graphite_memory/contracts/generated_data.py` around 291-297) has `event_id`, `record_id`, a free-text `outcome`, and an untyped `body` dict (`extra="allow"`). `GeneratedDataService.record_reuse` (`services/generated_data.py`) stores `outcome` and `body` in metadata. The attribution stages are therefore not distinguishable as typed data.
- Cursor-Governance already has a stage vocabulary in `environment/agents/generated-data/retrieval/reuse_recorder.py:50-95`: selected → injected → finalized, plus an outcome vocabulary. Read it at Cursor-Governance main. This lane must NOT invent a competing ladder. It adds the five MEM3 dimensions as optional typed evidence references, and the ADR maps the CG stages onto them.
- `docs/campaigns/SCU_2026_12_MEMORY/M6_SIGNAL_LINKAGE.md` (around 60-63) already notes that "changed behaviour" and "net benefit" are insufficient as asserted values. Benefit must be independently established, never self-reported.

## WORK
1. ADR `docs/adr/ADR-110-reuse-attribution-dimensions.md`, status **Proposed**. It defines five optional, typed attribution fields on a reuse event, each an evidence reference (a string id or URI) and never a boolean claim:
   - `retrieval_ref`: the search or hydrate receipt that returned the record;
   - `delivery_ref`: what put it in the agent's context;
   - `influence_ref`: the agent's stated use;
   - `action_ref`: the resulting change, such as a commit or PR;
   - `benefit_ref`: independent evidence, such as a test, an audit verdict or a metric, from an actor other than the reusing agent.
   An absent field means "not established". The ADR also states:
   - benefit cannot be established by the reusing principal alone;
   - the mapping of the CG `ReuseRecorder` stages onto these fields;
   - no ranking or retrieval-behaviour change;
   - no hook may call record_reuse (unchanged, ADR-108).
2. Contract: add the five fields to `MemoryReuseEvent` as `str | None = None`, keeping `extra="allow"` and `body` unchanged for backward compatibility.
3. Service: `record_reuse` persists the present fields in the record's metadata under one `attribution` key. It enforces the benefit rule: a `benefit_ref` is accepted only if its evidence names an actor different from the authenticated principal. If the existing data cannot verify that, the ADR states the check as a follow-up, and the service records the field as `benefit_ref_unverified` instead. Choose the honest option the code can actually support, and say which in the PR.
4. Tests in `tests/unit/test_reuse_attribution.py`:
   - each field round-trips;
   - absent fields stay absent and are not defaulted;
   - a reuse with only `retrieval_ref` is accepted;
   - a self-asserted benefit is not recorded as established;
   - existing record_reuse tests still pass unchanged.
5. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I5.md`, and add the ADR-110 index row to `docs/adr/README.md`, the single registering number in `tools/assurance/validate_adrs.py`, and the V-003 re-pin 109→110 in `tools/assurance/generate_validation_evidence.py`. These are pre-granted under precedent MEM-Q4/MEM-Q7: registration only, no loosening.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I5.md`
- `docs/adr/ADR-110-reuse-attribution-dimensions.md`
- `docs/adr/README.md`
- `tools/assurance/validate_adrs.py`
- `tools/assurance/generate_validation_evidence.py`
- `src/l9_graphite_memory/contracts/generated_data.py`
- `src/l9_graphite_memory/services/generated_data.py`
- `tests/unit/test_reuse_attribution.py`

## NON-GOALS
- No retrieval, ranking, hook, grant, namespace or MCP-envelope change. No new retrieval framework. No change in Cursor-Governance. No C1 action. Never a secret value. No edit to existing tests.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I5.md`
- ADR-110 has status Proposed, defines the five evidence-reference fields with "absent means not established", maps the CG ReuseRecorder stages onto them, and changes no ranking.
- MemoryReuseEvent carries the five optional fields, existing callers still validate, and each field round-trips into stored metadata, proven by tests.
- A benefit asserted only by the reusing principal is never recorded as established, proven by a test.
- Existing record_reuse tests pass unchanged, and the PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main (fetch fresh; #287 merged ADR-109). Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge. You still own #288 until it merges.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM19. MEM3 is quoted above.
