# Lane MEM-PG-SETTINGS — PostgreSQL bounds as settings (stacked on #335)

Brief-SHA256: 481c84dc95ea2a4b66f87084a342f1c702f42bf2fa637baa3b54c58537b767ef (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-PG-SETTINGS (K4 for real). #335 and #337 are both HELD for the operator's review; don't touch either branch.
Goal: expose the Postgres bounds as settings, not only constructor kwargs. #335 recorded this as a follow-up.
- adapters/factory.py:54-57 passes only statement_timeout_ms. Wire connect_timeout and lock_timeout (and the search statement timeout, if not already) from the settings/config owner, using the existing settings pattern and the env names ADR-039 names (L9_MEMORY_POSTGRES_*).
- Invalid values fail closed with ConfigurationError, like the constructor.
- Tests: settings reach the store; an invalid value is refused; defaults are unchanged.
- This overlaps #335 (factory, ADR-039, maybe CHANGELOG), so stack it: start a fresh worktree from origin/main, merge origin/agent/claude-mem348/MEM-FIX-CARRY into it (no rebase), add the change, and publish with `PR_STACK=auto PR_REMEDIATE=1 make pr` so it bases on #335 as one chain.
- If PR_STACK=auto refuses because the chain is ambiguous (#337 also touches postgres_store.py), report the refusal verbatim. Don't use PR_OVERLAP=ignore.
- Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-PG-SETTINGS.md. No version change.
Report `ready-to-merge #<n> <head>`. It will be held with #335 for the operator.
<!-- brief:end -->
