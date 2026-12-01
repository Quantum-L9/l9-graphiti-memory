# R-04: planner receipt and tie order (GATE brief)

Sent to L2-r on 2026-11-24 20:37 UTC after Layer 1 #172 merged. Outcome: PR #183,
merged `40e0c60`. CTO witness: 6 of 7 new tests fail at `e84e825`, all pass at `fede161`.

```text
GATE R-04 (Lane R). Base: fetched origin/main (e84e825). New branch, PR targets main, no stacking.
PATH: retrieval/planner.py ONLY, plus new tests/regression/test_l2_r_planner_receipt.py.
(a) lexical-ranking succeeded only once the lexical score was computed; temporal-filter only when a temporal selector was applied; a strategy that did not run never appears as succeeded; a classified strategy no target served is removed from attempted or given a failure outcome.
(b) add record_id as the final sort key, keeping score and recency order.
TESTS: store failure does not mark lexical-ranking succeeded; strategy failure is never a zero-result COMPLETE; no temporal selector → no temporal-filter; equal score and recorded_at give stable order. Fail at base, pass at fix. No SearchReceipt contract change.
```
