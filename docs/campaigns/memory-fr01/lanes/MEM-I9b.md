# CTO ASSIGN MEM-I9b — a search whose candidate window was never read reports truncation as unknown

Campaign MEM-FR01 (Memory CTO session_0144YsS1PeqpLHhHQpgMJLRH). Repository: Quantum-L9/l9-graphiti-memory.
This lane supersedes PR #305 (Program Execution output, red on gate V-001). Do NOT use Program Execution / PEC in any form (operator 2026-12-08: "PEC is broken"). You implement it yourself. Do not push to #305's branch; branch fresh from origin/main.

## Defect (re-verify)

When the canonical store window was not read (`search_record_window` raised, including a deadline interrupt), the planner stamps `SearchReceipt.candidate_window_truncated=False`, an unsupported "not truncated" claim. Prior attempt #305 implemented it but failed CI gate V-001: renaming the test removed 3 collected node ids (memory/postgres/sqlite backends of `tests/unit/test_mem_i9_truncated_window.py::test_a_failed_store_read_still_stamps_a_boolean`) without a declared removal in `tools/assurance/suite_declared_removals.json` (schema `l9.suite-declared-removals/v1`, loader `tools/assurance/generate_validation_evidence.py:700`). You may read #305's diff for reference.

## Required change (operator directive, immutable source `Cursor-Governance:docs/campaigns/ci-core-pec-2026-12/MEM-I9b-R/CAMPAIGN_SOURCE.yaml` `operator_directive.objective`)

1. Window not read (read FAILED) → `candidate_window_truncated=None`, never False. Window read → the store's explicit True/False exactly as on main. Status, hits, stores_failed, strategies and result_digest unchanged for every existing case.
2. `contracts/receipts.py` field comment: bool for every answered read, None only when the read FAILED.
3. In `tests/unit/test_mem_i9_truncated_window.py` change ONLY `test_a_failed_store_read_still_stamps_a_boolean`: rename to `test_a_failed_store_read_stamps_no_window_claim`, keep its FAILED-status assertion, assert `receipt.candidate_window_truncated is None` and `receipt.model_dump(mode="json")["candidate_window_truncated"] is None`, docstring updated. Every other test in that file byte-identical.
4. Add the 3 removed node ids (exactly as V-001 reports them; get them from `pytest --collect-only -q` on main) to `tools/assurance/suite_declared_removals.json`, reason citing MEM-Q32 (reversed expectation, renamed to test_a_failed_store_read_stamps_no_window_claim).
5. `docs/campaigns/memory-fr01/MEM-I9b/REPORT.md`: the reversed expectation and why (MEM-Q32: on a FAILED read nothing was observed about the window).
6. Commit this brief's lane text verbatim as the spec at `docs/campaigns/memory-fr01/lanes/MEM-I9b.md` (first commit).

## WRITE PATHS
- `docs/campaigns/memory-fr01/lanes/MEM-I9b.md`
- `docs/campaigns/memory-fr01/MEM-I9b/REPORT.md`
- `src/l9_graphite_memory/` (the planner/search module stamping the field, and `contracts/receipts.py`)
- `tests/unit/test_mem_i9_truncated_window.py`
- `tools/assurance/suite_declared_removals.json`

## NON-GOALS
- No change to tests/qualification, tests/integration/test_neo4j_graph_on_isolation.py, docs/graph-intelligence/**, or any carrier/release/deployment file (Dockerfile, .l9/deployment.yaml, pyproject version). No deploy, no C1.
- No skipped, xfail or weakened test. Do not run the full suite in chat (gate refuses it): run the owning tests, `ruff check .`, `mypy src/l9_graphite_memory`, and the V-001 evidence generator if runnable locally; report full suite as NOT RUN (gate) and let CI run it.

## SPEC
- `docs/campaigns/memory-fr01/lanes/MEM-I9b.md`
- A FAILED store read yields `candidate_window_truncated is None` in the receipt and in its JSON dump, proven by the renamed test.
- An answered read (OK/EMPTY) still carries the store's explicit bool, never null on the wire, proven by the unchanged tests.
- Gate V-001 passes: the 3 removed node ids are declared in `tools/assurance/suite_declared_removals.json`.
- All required CI checks (Analyze (central Core), validate (3.12)) are green at the PR head.
- The PR diff touches only the WRITE PATHS.

## PUBLISH
Scoped commits, then `python3 ops/autonomy/l4_local.py begin --contract-id MEM-I9b` (if not begun), `authorize-release`, then `PR_REMEDIATE=0 make pr` as a separate call (from the l9-graphiti-memory checkout: `make -C "$HOME/.cursor-governance" pr WS="$PWD"`). PR title names MEM-I9b and "supersedes #305". Then write `CTO-STATUS: published <repo>#<n> <head>`. Drive CI to green; report every red check with its cause. Fix-first: any red check, required or not, is yours to fix.
