# Lane M: maintenance safety (launch brief)

Agent L2-m, `session_013kCcgP2vxKgfS22YpurkTU`, launched 2026-11-22 19:02 UTC with the
[child system prompt](CHILD_SYSTEM_PROMPT.md). Outcome: PR #152, merged `fe8f6c8`.

```text
CAMPAIGN layer2-memory-intelligence-repair-v1 — LANE M (maintenance safety). CTO: session_013kCcgKxhNRUhG92WYHzfFa.

REPOSITORIES: Quantum-L9/l9-graphiti-memory (write). Branch off fetched origin/main. PR targets main. No stacking.

SIBLING CAMPAIGN — DO NOT COLLIDE: Layer 1 owns contracts/, authz/, admission/, memory_service.py, record_store.py, adapters/*_store.py, curation/procedural.py, tests/conftest.py, runtime.py. Lane X owns extraction/.

YOUR PATHS: maintenance/planner.py, maintenance/service.py, new tests/regression/test_l2_m_*.py, an ADR-071/ADR-075 amendment for D2.

FINDINGS:
- M-01 (P1, reproduced): two true sentences of one document; maintenance SUPERSEDED the earlier. Fix per D2.
- M-02 (P2): run() catches only StoreError/AuthorizationError/AdmissionError; any other exception aborts after earlier actions committed and no run receipt is saved. Capture every Exception per action (PARTIAL) and persist the receipt in all outcomes.
- M-03 (P2): consolidation carries only the newest source's consent. Refuse to consolidate sources whose consent differs; report it, do not merge silently.
- REFUTED (do not touch): the watermark does not drop failed actions.

OPERATOR DECISION D2 (approved 2026-11-22): auto-supersede never retires (a) records sharing provenance.source_digest, (b) a deterministic-extractor assertion unless the source states its own valid_from. Agent-written facts with explicit times keep auto-supersede. Conflicts are reported by reconcile. D1 context: dedupe must keep merging identical duplicates from the key change.

Use fields already on MemoryRecord; CTO-QUESTION before any contract field. Rule 95; SQLite and in-memory tests. Publish with PR_REMEDIATE=0 make pr.
```

Later: CTO ASSIGN L2-CI-MV2 (see [`LANE_L2-CI-MV2.md`](LANE_L2-CI-MV2.md)), retired.
