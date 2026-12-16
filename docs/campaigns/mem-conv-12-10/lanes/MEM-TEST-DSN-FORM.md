# Lane MEM-TEST-DSN-FORM — schema-bound test DSNs work in URI and keyword form

Brief-SHA256: a9e5614add913862d124ed727f030844fa54c0952557429832620e9914f33abb (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-TEST-DSN-FORM. This is a test-fixture defect only: no product code, no release.
- Problem: `make validate` on main 13973625 failed 14 tests and errored 11 when L9_MEMORY_POSTGRES_DSN is in URI form (postgresql://…), and passes with the keyword form. The fixtures append ` options=-csearch_path=<schema>` to the DSN (tests/integration/test_remote_mcp_postgres_multiprocess.py:131, tests/integration/test_projection_seams_live.py:192, and the same pattern in test_remote_consumer_postgres.py). That parses only as keyword form; with a URI it becomes part of the database name.
- Fix it at the existing test helper that builds schema-bound DSNs. tests/conftest.py already has `schema_bound_dsn`; reuse it everywhere instead of string-appending, so both DSN forms work.
- Tests: run those three files with both a URI DSN and a keyword DSN against PG16; both must pass.
- Use a fresh worktree off origin/main and `PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-TEST-DSN-FORM.md.
- Report `ready-to-merge #<n> <head>`.
<!-- brief:end -->

## Root cause

Three live-integration fixtures built the schema-bound DSN by appending
` options=-csearch_path=<schema>` as text. libpq parses that suffix only in the
keyword form. After a `postgresql://` URI it becomes part of the database name,
so every server process the fixtures started connected to a database that does
not exist. `tests/conftest.py` `schema_bound_dsn` already parses and recomposes
the conninfo through the driver (`psycopg2.extensions.parse_dsn` / `make_dsn`)
and keeps any existing `options`.

`test_remote_consumer_postgres.py` has no append of its own: it starts its
servers through `test_remote_mcp_postgres_multiprocess.server`, so fixing that
site fixes it too.

## Change (tests only)

| Site | Before | After |
|---|---|---|
| `tests/integration/test_remote_mcp_postgres_multiprocess.py` (`server`) | `f"{postgres_test_dsn()} options=-csearch_path={schema}"` | `schema_bound_dsn(postgres_test_dsn(), schema)` |
| `tests/integration/test_projection_seams_live.py` | `f"{dsn} options=-csearch_path={schema}"` | `schema_bound_dsn(dsn, schema)` |
| `tests/integration/test_full_capability_readiness_live.py` | same append (found by searching `tests/` for `csearch_path`) | `schema_bound_dsn(dsn, schema)` |

After the change, no file under `tests/` builds a search-path DSN by string
concatenation. The only remaining `csearch_path` text is in `conftest.py` and
in the conninfo conformance test that guards the helper.

## Verification (PostgreSQL 16)

The three named files, plus `test_full_capability_readiness_live.py`:

| Revision | DSN form | Result |
|---|---|---|
| main 13973625 | URI | 14 failed, 5 passed, 6 skipped, 11 errors |
| this lane | URI | 29 passed, 7 skipped |
| this lane | keyword | 29 passed, 7 skipped |

The skips are the live Neo4j, Redis and Graphiti legs, which this container
does not run. No product code changes, and no version changes.
