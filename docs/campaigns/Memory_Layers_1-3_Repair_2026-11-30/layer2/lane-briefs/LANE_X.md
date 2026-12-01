# Lane X: extraction integrity (launch brief)

Agent L2-x, `session_013kCcgMNQgMJpA8TketBRRK`, launched 2026-11-22 19:01 UTC with the
[child system prompt](CHILD_SYSTEM_PROMPT.md). Outcome: PR #155, merged `ce2aee4`.
Task prompt as sent, followed by the in-flight directive and answer.

```text
CAMPAIGN layer2-memory-intelligence-repair-v1 — LANE X (extraction integrity). CTO: session_013kCcgKxhNRUhG92WYHzfFa.

REPOSITORIES: campaign set = Quantum-L9/l9-graphiti-memory (write; your lane repo). Cursor-Governance and Quantum-L9/.github are read-only. Branch off fetched origin/main (audited base 16491ab). PR targets main. Stacking: none.

SIBLING CAMPAIGN — DO NOT COLLIDE: layer1-memory-repair-v1 owns contracts/, authz/, admission/, services/memory_service.py, ports/record_store.py, adapters/*_store.py, curation/procedural.py, tests/conftest.py, runtime.py, and mcp_tools.py:1144-1156. Never edit those files; if a fix seems to need them, CTO-QUESTION.

YOUR PATHS: extraction/atomic.py, extraction/distiller.py, mcp_tools.py `_distill` only (~1133-1140) and any setting it reads, a new ingest-root setting in config/models.py + config/loader.py (additive only), new tests/regression/test_l2_x_*.py, and an ADR amendment if needed.

FINDINGS (verified by CTO at 16491ab; regression test failing at base, passing at fix, for each):
- X-01 (P1): line coordinates counted by split fragments; separator regex eats newlines. Fix: physical coordinates from character offsets in the untouched input; digest unchanged.
- X-02 (P1): idempotency key embeds full content; >300 chars raises ValidationError mid-loop, earlier candidates committed, no receipt. Fix with D1 key; catch per-candidate construction errors into rejected_items.
- X-03: key embeds line coords; resolved by D1.
- X-04 (P2): written_count counts any receipt with record_id (dry run reports 1; replay reports duplicates). Count only committed admissions and not dry_run; explicit duplicate and quarantine counts.
- X-05 (P2, latent): provider grounding is casefolded substring only; assertion ungrounded; class/confidence provider-chosen. Content must be the excerpt or a full clause; assertion grounded or dropped; provider confidence capped below 0.85. No LLM dependency.
- S-01 (P2): mcp_tools._distill reads any server path. Fix per D4.

OPERATOR DECISIONS (approved 2026-11-22): D1 key `distill:v2:<sha256 of namespace | document digest | normalized sentence>`, no line numbers, no compat window. D4 ingest folder; refused outside it with a named rejection; HTTP with no folder → disabled; local stdio CLI keeps working.

CONSTRAINTS: AGENTS.md invariants; rule 95; SQLite and in-memory tests; do not edit tests/conftest.py. Publish with PR_REMEDIATE=0 make pr. First CTO-STATUS carries the coding-agent mode JSON.
```

In flight (2026-11-22): CTO directive adding audit 4's five coordinate vectors, X-06
(hard-wrapped sentences, same PR so the D1 re-key happens once), and the provider
assertion rule (derive from content, or reject on mismatch); CTO answer approving the
`server.py:119` wiring, the `distill_ingest_root` constructor parameter and one
fixture fix. See [`../DECISIONS_AND_COORDINATION_LEDGER.md`](../DECISIONS_AND_COORDINATION_LEDGER.md).
