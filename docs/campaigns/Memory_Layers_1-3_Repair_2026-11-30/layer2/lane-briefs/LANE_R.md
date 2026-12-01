# Lane R: retrieval, readiness, graph support (launch brief)

Agent L2-r, `session_013kCcgNhc7C3nubtXzxRQrX`, launched 2026-11-22 19:03 UTC with the
[child system prompt](CHILD_SYSTEM_PROMPT.md). Outcome: PR #156, merged `96693f6`; R-04
followed as PR #183 ([`LANE_R04.md`](LANE_R04.md)).

```text
CAMPAIGN layer2-memory-intelligence-repair-v1 — LANE R. CTO: session_013kCcgKxhNRUhG92WYHzfFa.

REPOSITORIES: Quantum-L9/l9-graphiti-memory (write). Branch off fetched origin/main. PR targets main. No stacking.

SIBLING CAMPAIGN — DO NOT COLLIDE: Layer 1 owns contracts/ (incl. SearchReceipt), authz/, admission/, memory_service.py, record_store.py, adapters/*_store.py (incl. search_records), curation/procedural.py, tests/conftest.py, runtime.py init block, and will migrate get_record callers in graph/ and retrieval/. Lane X owns extraction/; Lane M owns maintenance/; a later Lane P owns outbox_worker.py and the remove path of graphiti_projection.py.

YOUR PATHS: graphiti_projection.py search paths only, retrieval/budget.py, runtime.py readiness() block only, neo4j_graph_templates.py support query (and neo4j_graph_intelligence.py only if required), graph/evidence.py docstring only, new tests/regression/test_l2_r_*.py. retrieval/planner.py is GATED (R-04).

FINDINGS:
- R-01 (P2): readiness sets projection required=projection_selected, ignoring each binding's required flag. Fix per D3.
- R-02 (P2): search splits limit by namespace count, serial calls. One multi-group call with a global cap where the dialect accepts group_ids lists (one tenant-bound group per authorized namespace); otherwise distribute without collapsing recall.
- R-03 (P3): record id taken from a regex over content/fact text. Trust metadata and the memory:<record_id> episode name.
- R-05 (P3): budget drops hits silently. Warn with the dropped count, no contract change.
- G-02 (P3): stale docstring (ADR-091); support ids truncated lexically at 50 before canonical filtering. Fix so truncation cannot hide admissible support.
- R-04 (P3) GATED until CTO GATE.
- REFUTED: no episode-identity contradiction in the adapter.

OPERATOR DECISION D3 (approved 2026-11-22): /readyz honours each target's required flag; optional outage stays ready with degraded detail; required stays not-ready; legacy follows projection_required.

Rule 95; fake transports, no conftest edits. Publish with PR_REMEDIATE=0 make pr.
```
