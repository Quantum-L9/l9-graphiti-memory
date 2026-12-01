# Lane P: projection erasure integrity (ASSIGN and GATE)

Assigned to L2-x on 2026-11-24 21:54 UTC; GATE sent 21:56 after Layer 1 #187 (F05)
merged. Hunks cleared in advance by the Layer 1 CTO. Outcome: PR #193, merged
`1c18d4f` (head `3170b1e`).

```text
CTO ASSIGN L2-P. GATE: no branch or code until `GATE L2-P <main sha>`.
BRANCH: from fresh origin/main at the gated sha (12effc6), e.g. l2-p/projection-erasure. PR targets main.
PATHS (cleared by the Layer 1 CTO):
- services/outbox_worker.py inside run_once only: project, retire and erase branches, exception settlement. Not the imports, __init__ or the self.service.complete_verified_deletion(...) call (Layer 1 F05).
- adapters/postgres_store.py, sqlite_store.py, in_memory_store.py: claim_outbox only.
- adapters/graphiti_projection.py: remove path only (retire, erase, _resolve_episode_uuids, _delete_projected).
- new tests/regression/test_l2_p_*.py; dated ADR-074 and/or ADR-084 amendment.
- ports/record_store.py only after a CTO-QUESTION; tests/conftest.py read-only.
FINDINGS:
- P-01 (P1): orphan provider copy on a lifecycle race. A queued copy's post-race retire fails "not found", the retry skips the non-active record and reports delivered with no link, erase is a no-op, deletion completes while the copy remains. Fix: persist the obligation (link) for a delivered copy before withdrawing it; drop it only after the provider confirms removal; verified deletion stays pending meanwhile.
- P-02 (P1 with more than one worker): claim_outbox has no per-aggregate serialization. Exclude any aggregate with an event already PROCESSING, identically in all three stores.
- P-03 (P2): not-yet-ingested shares the dead-letter budget with confirmed rejection. Classify pending ingest as retryable; DEAD and truncated listings never report erased.
TESTS: delete during project with a delayed listing; interleaved claims for one aggregate across two claimers (in-memory, SQLite, PostgreSQL); missing episode stays retry, later appearance deletes once, truncated listing never erased, provider error never delivered. Fail at base, pass at fix; zero PostgreSQL skips.
```

In flight: one approved test-defect change in `tests/security/test_legacy_projection_erasure.py`
(mid-race DELETED → DELETION_PENDING) and an added `projection_pending_ingest_overdue`
warning; see the ledger. The agent stalled on a usage limit from 2026-11-24 22:25 to
2026-11-30 and finished after reset.
