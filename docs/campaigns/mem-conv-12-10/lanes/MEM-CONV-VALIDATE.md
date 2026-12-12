# Lane MEM-CONV-VALIDATE — combined-main validation (evidence only)

Brief-SHA256: 9033cdef37d5dab023220ea8953477eb29d5feecf741365a171ecdcb40a9452e (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-CONV-VALIDATE: combined-main validation for OPERATOR DIRECTIVE MEM-PR-CONVERGENCE-2026-12-11 §11/§12. Evidence only; no code change.
Target: main 139736256c241ee2183712ccc1b228eb3eb5d715. It holds #334, #335, #336, #337, #338, #339, #341 and #344.

Steps, in a fresh worktree of that exact SHA:
1. Read AGENTS.md's validation surfaces. Run `make validate`.
2. Read scripts/validate_release.sh first. Run it only if it neither publishes, tags, nor writes a release; otherwise record NOT RUN with the reason.
3. Focused suites against real PG16 (the same DSN method as earlier lanes):
   - tests/deployment/release_automation/ (incl. test_release_idempotency.py, test_release_concurrency.py)
   - tests/unit/test_release_receipt_check.py
   - tests/regression/test_mem_fix_carry_pg_startup_bounds.py
   - tests/regression/test_mem_fix_carry_audit_init_statement_bound.py (if present)
   - tests/regression/test_mem_pg_prefilter_bounds.py
   - tests/regression/test_mem_pretrigram.py
   - tests/unit/test_mem_pg_settings.py
   - tests/unit/test_org_namespace.py
   - tests/unit/test_org_namespace_fixes.py
   - the migration, correction, remote-client and CLI tests
   - tools/assurance/validate_adrs.py
4. Record the main CI result for 13973625 from REST. Report the full suite as NOT RUN (gate), plus CI.
5. Map each to the §12 property it actually demonstrates:
   - release: repeated triggers converge, admission authoritative, digests verified;
   - PG: concurrent init, a stalled init bounded, bounds propagate, indexed and unindexed equivalent, failure and truncation receipts;
   - org-namespace: attribution, remote selectors, CLI, correction semantics, incomplete-migration exit codes, authz, legacy unchanged;
   - architecture integrity, by static checks only.
   Mark anything not demonstrated as NOT DEMONSTRATED. Never claim production qualification.
6. Publish docs/campaigns/mem-conv-12-10/evidence/CONVERGENCE-<UTC>.md (docs-only), from a fresh worktree off origin/main, with `PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-CONV-VALIDATE.md.
7. Report `ready-to-merge #<n> <head>` plus a per-suite PASS/FAIL line. If anything FAILs, report CTO-BLOCKER with the failing test and output; don't fix it yourself.
<!-- brief:end -->

## Result

Evidence: [CONVERGENCE-20261212T053749Z.md](../evidence/CONVERGENCE-20261212T053749Z.md). No code change.
