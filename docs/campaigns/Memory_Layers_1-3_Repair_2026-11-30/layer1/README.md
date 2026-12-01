# Layer 1: `layer1-memory-repair-v1`

Start with [`SESSION_BRIEF.md`](SESSION_BRIEF.md).

| File                                                                 | Content                                                                                                                                |
| -------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| [`CAMPAIGN_SPEC.md`](CAMPAIGN_SPEC.md)                               | campaign as compiled on 2026-11-22: lanes, owned paths, constraints, done-criteria                                                     |
| [`FINDINGS_REGISTER.md`](FINDINGS_REGISTER.md)                       | every audit claim with the CTO's verdict, severity and evidence, and the pool roster                                                   |
| [`ARBITRATION_AND_MERGE_LEDGER.md`](ARBITRATION_AND_MERGE_LEDGER.md) | path locks, ADR ownership, cross-layer arbitration, check-ins and the merge train, timestamped                                         |
| [`lane-briefs/`](lane-briefs/)                                       | launch brief for SEC, SVC, ADM, CON, STO and P                                                                                         |
| [`inputs/`](inputs/)                                                 | the three external audits at `16491ab`                                                                                                 |
| [`repro/`](repro/)                                                   | reproductions used to verify findings (the cross-tenant repro is withheld; its regression test is in `tests/regression/test_l1_sec_*`) |
| session, friction, swarm briefs and close-out receipt                | as in Cursor-Governance #1191                                                                                                          |

The ledger is a working log written during the campaign; later entries supersede
earlier ones (for example, make-v2 ownership changed twice on 2026-11-22).
