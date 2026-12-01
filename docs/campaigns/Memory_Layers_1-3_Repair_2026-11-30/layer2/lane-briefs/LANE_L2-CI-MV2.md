# L2-CI-MV2: make-v2 facade migration (retired)

Assigned to L2-m on 2026-11-22 21:16 UTC under operator decision (a). Retired the same
evening unpublished: Layer 1 published the same migration as #157 (merged `483e8e7`),
and the publish-time overlap gate stopped this lane. Its local commit `b885546` was later
shown to contain nothing beyond #157.

```text
CTO ASSIGN L2-CI-MV2. GOAL: clear REPO_TEST_FULL for every PR by moving the repository from Core facade make-v1 to make-v2.
PATHS: .l9/repo-workflow.json, Makefile (regenerated from Core, never hand-edited), Repo.mk (new bounded repo-test-fast with literal paths; repo-test stays the full suite).
WITNESS: Core's judge locally, verdict lines in the PR; no REPO_TEST_FULL. Existing CI stays green; no workflow edits without a CTO-QUESTION.
```
