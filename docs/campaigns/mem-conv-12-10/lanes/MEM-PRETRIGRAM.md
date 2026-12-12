# Lane MEM-PRETRIGRAM — trigram index for the lexical pre-filter where pg_trgm exists

Brief-SHA256: c33771c15a81398266b33561079aaa482aea969e8479d363d0a3f4ff3c4f98b4 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ANSWER: #335 relayed to the master as MERGE-READY. Thank you, that's a clean evidence table. Do NOT publish the MEM-REL-349 version-cut commits, because releases are forbidden. Leave them where they are until I relay the master's ruling on park vs drop.
NEXT LANE, MEM-ADR039-MEMI9-CHECK is on B-TRIAGE, so take this instead: MEM-PRETRIGRAM, read-only first.
- ADR-039 records pg_trgm as a follow-up, because the C1 role's CREATE EXTENSION privilege is unobservable.
- Determine from the repo (migrations, schema init, deploy docs, .l9/deployment.yaml read-only) whether a migration path exists that creates the trigram index only when the extension is present. It must degrade to the current statement_timeout bound otherwise.
- If one exists and is small, publish it as a fix PR from a fresh worktree off origin/main with `PR_REMEDIATE=1 make pr`. Include a test against real Postgres for both cases: extension present gives the index used; extension absent gives no failure. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-PRETRIGRAM.md.
- If it needs a protected file or C1 access, report CTO-BLOCKER with the exact gap instead.
No version change, no ff.sh, no override variables.
<!-- brief:end -->

## Read-only findings (2026-12-12)

- No migrations directory exists; schema initialization in `src/l9_graphite_memory/adapters/postgres_store.py` (`initialize`) is the migration path. No file names pg_trgm except ADR-039, CHANGELOG and the MEM-PG-PREFILTER lane.
- `.l9/deployment.yaml`: C1's store is an external, operator-provisioned PostgreSQL 16 container. `RUNBOOK.md`:654 provisions role `l9_memory` as owner of database `l9_memory`; an owner holds CREATE on its database and pg_trgm is trusted, so the service role can create it per the runbook. C1's actual state is not observed.
- Local PostgreSQL 16 plans (200 000 rows): the #325 EXISTS-over-unnest `strpos` form never uses a trigram GIN index; `LIKE ANY(array)` and ORed `LIKE` both reach it by bitmap index scan.
- Path chosen: rewrite the predicate as `LIKE ANY` over escaped patterns, create the two expression indexes in initialization only when pg_trgm is installed, under a savepoint so a failed build degrades. No protected file, no C1 access.
