# ADR-039: Retrieval Planning and Tier Fusion

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-039-retrieval-planning-and-tier-fusion.md
layer: adr
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-11
/L9_META -->


**Date:** 2026-07-21
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2+

## Status

Accepted

## Context

Later L9 code introduced a PipelineRouter for episodic, semantic, and procedural tiers with query rewriting. It still defaulted caller identity and hid some failures.

## Decision

Retrieval planning is deterministic first: authorized temporal canonical search, optional projection scores, class-aware ranking, and bounded hydration. Graph and semantic projection strategies execute independently and emit per-strategy receipts. Query rewriting and neural reranking remain optional future adapters that must provide the same evidence.

## Alternatives Considered

- Mandatory LLM query rewriting
- One global vector search
- Parallel tier services with independent authorization

## Rejected Alternatives

The alternatives above are rejected because they duplicate authority, hide failure, couple the package to one runtime or provider, or cannot be validated without weakening the canonical contracts.

## Invariants

- Authorization occurs before all retrieval
- Optional enrichers cannot widen result sets beyond canonical records without verification
- Each tier failure is reported

## Consequences

Positive: behavior has one owner, failures are observable, and adapters can evolve without redefining memory law.

Negative: the design requires explicit contracts, receipts, and migration work instead of relying on provider defaults or convenient shortcuts.

## Security Impact

This decision reduces implicit authority and makes security-relevant state inspectable. Threat modeling must cover tenant isolation, identity spoofing, replay, secret exposure, and failure-mode confusion where applicable.

## Migration Impact

Migration is compatibility-first: preserve externally valid command and protocol behavior, translate legacy data through versioned adapters, and cut over only after deterministic regression and installed-artifact validation.

## Validation Requirements

- Tier filter tests
- Projection fusion tests
- Future rewriter fault tests

## Rollback Conditions

Disable optional rewrite/rerank adapters and use canonical lexical-temporal ranking.

## Supersedes / Superseded By

Harvests PipelineRouter shape without its identity and failure defects.

No later ADR supersedes this decision as of 2026-07-21.

## Amendment 2026-11-22 — Tag selection inside the canonical candidate window

Campaign `layer1-memory-repair-v1`, lane STO, finding F01. Everything above
stands; this amendment changes only where the tag selector is applied and how
the canonical candidate window is sized and reported.

**Defect.** The canonical stores cut their recency window over tenant,
namespace, state, class, confidence and time only. The tag selector (ADR-082)
and lexical relevance ran afterwards in the planner. The window was
`limit * 20` in SQLite and PostgreSQL but `limit * 10` in memory. One record
tagged `session_continuation` followed by 401 newer untagged records produced
zero hits for a tag-selected search, and no signal.

**Decision.**

- The tag selector is part of every store's predicate, applied before the
  window is cut. Every requested tag must be on the record: PostgreSQL
  `tags_json::jsonb @> $tags::jsonb`, SQLite `NOT EXISTS` over `json_each`, and
  in memory a set inclusion. That is the planner's own `_matches_tags` rule,
  which stays as a harmless second check.
- One window policy, `SEARCH_CANDIDATE_WINDOW_FACTOR = 20`, is defined once in
  `ports/record_store.py` and used by all three stores. The in-memory window
  therefore grows from `limit * 10` to `limit * 20`.
- `RecordStore.search_record_window` returns a `SearchCandidateWindow` with
  the records, the window size, and `truncated`. A store proves truncation by
  reading one row past the window; it never estimates. `search_records` keeps
  its list signature for existing callers.
- `SearchReceipt.candidate_window_truncated` carries the signal. It defaults to
  `False`, meaning not proven truncated, so existing serialized receipts still
  validate. Wiring the planner to `search_record_window` and populating the
  field belongs to the service lane.
- Lexical selection is **not** pushed into the stores. Relevance is the
  ranking policy's tokenizer (`[A-Za-z0-9_-]{2,}`, lowercased, plus assertion
  fields). Reproducing it in two SQL dialects would give lexical semantics a
  second owner, and case folding differs between Python, PostgreSQL
  collations and SQLite. A search whose window filled is instead reported as
  truncated, so an older lexical-only match beyond the window is disclosed,
  never silently lost. Projection hits outside the window are already re-read
  from canonical state.

**Invariants added.** A tag-selected record that matches every other
store-side selector is always inside the window, whatever the number of newer
untagged records. All stores use one window for one request.

**Validation.** `tests/regression/test_l1_sto_f01_search_window.py`, on the
in-memory, SQLite and PostgreSQL stores.

## Amendment 2026-12-08 — A truncated window is never proven-empty (MEM-I9)

**Status: Accepted (2026-12-12).** It shipped in #298 (`b3d8e1cb`, merged
2026-12-08) and was released in 3.4.7 (`docs/receipts/l9-memory-release-3.4.7.md`:
admitted source `f7e3df4f`, merged pull requests #298 and #309). #309 (MEM-I9b,
`e86307a1`, CTO answer MEM-Q32) narrows the last decision bullet below: an
answered read stamps the store's explicit `True` or `False`, and a read that
raised stamps `None`, because nothing was observed about its window
(`docs/campaigns/memory-fr01/MEM-I9b/REPORT.md`). On `main`:
`SearchReceipt.candidate_window_truncated: bool | None = None`
(`contracts/receipts.py`), `TRUNCATED_WINDOW_STORE_KEY = "candidate-window"`
(`retrieval/planner.py`), validated by
`tests/unit/test_mem_i9_truncated_window.py`.

**Context.** Two gaps in the 2026-11-22 amendment, found by the memory-12-07-26
audit (MEM-AUDIT F1, F2):

- A search whose candidate window was full and that found no match ended
  `COMPLETE` with no hit. Consumers read that as proven-empty memory, although
  a match may lie beyond the window. Hydrate inherited the same status.
- `SearchReceipt.candidate_window_truncated` defaulted to `False`. So `False`
  meant either "the window was not full" or "nothing was reported".

**Decision.**

- When the window was truncated and the search returns no hit, the planner
  records `stores_failed["candidate-window"]` and reports `PARTIAL`. This is
  the existing `stores_failed` path that unreadable rows use (MEM-I8b). No new
  status or field. A truncated window that served hits keeps its status; the
  field still flags it.
- Hydrate carries that `PARTIAL` through and adds a warning naming the
  truncation to its existing `warnings`.
- `candidate_window_truncated` becomes `bool | None`, default `None`, meaning
  "not reported". The planner, the only producer, stamps an explicit `True` or
  `False` on every receipt, including `FAILED` and `DEFERRED` ones, whose
  status already says there is no answer.

**Compatibility.** The change is additive and backward-readable:

- Every receipt the planner produces carries a boolean on the wire, so a
  client built against `bool` still validates it.
- A receipt that lacks the field now reads as `None`, not `False`.
- A receipt that carries `False` still reads as `False`.

The one test that pinned the old default
(`test_search_receipt_truncation_defaults_to_not_truncated`, now
`..._not_reported`) was changed under CTO answer MEM-Q27.

**Validation.** `tests/unit/test_mem_i9_truncated_window.py`, on the in-memory,
SQLite and PostgreSQL stores.

## Amendment 2026-12-11 — Lexical pre-filter in the store window (MEM-WINDOW-LEXICAL)

**Status: Accepted (2026-12-11).** The pre-filter shipped in #325. MEM-PG-PREFILTER
bounds its PostgreSQL read with a timeout and records the index as a follow-up;
see *Bounding the unindexed read* below.

**Context.** On hosted 3.4.7 a search for
`Quantum Cobalt Ledger acceptance marker` with `limit` 2 returned
`candidate_window_truncated: true`, and the exact match came back only because
the projection's by-id hydration rescued it. The store reads the newest
`limit * 20` candidates that match its selectors and only then ranks them
lexically. A namespace that receives hundreds of hook records a day fills that
window with records that share no query term, so a lexically exact older
record falls outside it.

**Decision.** Each store's `search_record_window` applies a lexical
**pre-filter** before it cuts the window. The pre-filter only narrows the
candidate set. It never scores a record.

- **Terms.** `search_lexical_terms` (`ports/record_store.py`) derives the
  terms from the ranking policy's own tokenizer (`RankingPolicy.tokens`). The
  terms are deduplicated and sorted, so every store composes the same
  predicate. It returns `()`, meaning no pre-filter, in three cases: the query
  yields no token, a token is not ASCII (a defensive check), or the request
  carries an identity selector (tags, author or idempotency key). Records
  matched by an identity selector are returned whatever their text.
- **Predicate.** A row is kept when any needle is a substring of its
  ASCII-lower-cased `content` or of its serialized `assertion_json`. The
  needles are the terms plus U+0130 and U+212A. Those are the only non-ASCII
  characters whose Python lower case contains an ASCII letter, so the phrase
  bonus can match content that holds one of them. An ASCII-only `lower`
  leaves both characters unchanged, and `assertion_json` escapes all
  non-ASCII text, so a fold needle matches exactly the content that holds
  one.
- **Why it is a superset.** Lexical scoring reads `content` (token overlap
  and the phrase bonus) and the assertion's subject, predicate and object.
  Every scoring token is a maximal ASCII run in those fields. That run
  survives JSON serialization and ASCII lower-casing unchanged, so every
  record that scores lexical above zero passes the pre-filter.
- **Stores.** PostgreSQL appends one literal fragment with one bound
  `text[]`: `strpos(lower(content COLLATE "C"), needle) > 0` or the same test
  on `COALESCE(assertion_json, '')`. Under the "C" collation `lower` folds
  ASCII only, whatever the database collation. SQLite uses `instr(lower(...))`
  over `json_each(?)`; its built-in `lower` is ASCII-only. The in-memory store
  calls `lexical_prefilter_admits`. All three keep the literal-fragment,
  bound-value composition.
- Truncation is still proven by reading one row past the window. It now counts
  only records that pass the pre-filter.

This **narrows** the 2026-11-22 bullet "Lexical selection is **not** pushed
into the stores". Its two objections still hold, and the design respects
both:

- **One owner of lexical semantics.** Token derivation stays in the ranking
  tokenizer. The store does only ASCII substring containment.
- **Case folding.** It is fixed to ASCII by `COLLATE "C"`, by SQLite's
  built-in `lower`, and by an explicit ASCII map in Python.

Ranking scores are unchanged, and so is projection by-id hydration. A record
reached only by projection is still read back by id.

**Residual.**

- Noise that shares a term can still fill the window. Truncation is then still
  reported, and MEM-I9's `PARTIAL` still applies.
- No index serves the predicate, so the filtered read scans the namespace's
  selector-matched rows. A `pg_trgm` GIN index is deferred to a separate
  decision.
- A refused row (MEM-I8b) is reported only when it passes the pre-filter,
  because only then is it a candidate of the window.

**Validation.** `tests/regression/test_l1_sto_f01_search_window.py`, on the
in-memory, SQLite and PostgreSQL stores. The tests cover:

- an exact older match behind `limit * 20 + 5` unrelated newer records;
- truncation still reported when the noise shares a term;
- an identity selector bypassing the pre-filter;
- mixed-case content matched by a lower-case term.

Three suites changed their fixtures, because noise that shares no text with
the query is no longer a candidate:

- `tests/unit/test_mem_i9_truncated_window.py` and
  `tests/regression/test_l1_svc2_tenant_reads_truncation_deletion.py` now
  bury the match behind noise that passes the pre-filter but scores zero.
- `tests/unit/test_row_read_isolation.py` now gives its refused row the query
  term.

### Bounding the unindexed read (MEM-PG-PREFILTER, 2026-12-11)

**Decision: timeout now, index later.** The PostgreSQL pre-filter stays
unindexed in 3.4.9. A `pg_trgm` GIN index on `lower(content)` and
`lower(assertion_json)` would serve it. C1 runs the official `postgres:16`
image (`.l9/deployment.yaml`), which ships `pg_trgm`, and the extension is
trusted from PostgreSQL 13, so a role with `CREATE` on the database can create
it. Whether the hosted application role holds that privilege is not observable
from the repository. A migration that issued `CREATE EXTENSION` without it would
fail at startup. The index is therefore a recorded follow-up. It needs the
role's privilege confirmed on C1, or the extension created by the operator,
before it ships.

**Index where the extension exists (MEM-PRETRIGRAM, 2026-12-12).** The index
now ships, but only where pg_trgm is already installed. Memory never runs
`CREATE EXTENSION`.

- **Predicate.** The EXISTS-over-`unnest` form with `strpos` could not be
  served by any index. The PostgreSQL pre-filter is now
  `lower(content COLLATE "C") LIKE ANY (%s::text[])`, or the same on
  `COALESCE(assertion_json, '')`, over one bound array of `%term%` patterns.
  Each term's backslash, `%` and `_` are escaped, so `LIKE` is exact
  substring containment, the same test as `strpos(...) > 0`. The two
  Unicode-fold needles (U+0130, U+212A) are single characters with no
  trigram. In the array, they would turn every indexed search into a
  full-index scan (#337 review). They are therefore tested by their own arm,
  `content ~ '[İK]'`, built from the fold constant. Raw content is the same
  test as before: an ASCII-only `lower` leaves both characters unchanged, and
  the serialized assertion never holds them unescaped. The superset semantics
  above are unchanged.
- **Index.** Schema initialization looks for pg_trgm in `pg_extension`. If it
  is present, initialization creates `idx_records_content_trgm` and
  `idx_records_assertion_trgm`, GIN indexes on exactly those two expressions
  with the extension schema's `gin_trgm_ops`. It also creates
  `idx_records_prefilter_fold`, a partial index on `recorded_at` holding only
  the rows that match the fold arm. Every arm therefore has an index, and the
  planner can combine them in one bitmap OR. A term of two characters (the
  tokenizer's minimum) has no trigram either. A search with such a term still
  returns the same candidates, but its trigram scan reads the whole index;
  dropping the term would break the superset rule. The build runs under a
  savepoint: a build that fails or that `statement_timeout` cancels is rolled
  back and logged, and startup continues without the index. If pg_trgm is
  absent, nothing is created and the search read keeps the statement-timeout
  bound below.
- **Privilege, corrected.** `RUNBOOK.md` provisions the service role
  `l9_memory` as owner of database `l9_memory` (`CREATE DATABASE l9_memory
  OWNER l9_memory`). An owner holds `CREATE` on its database, and pg_trgm is a
  trusted extension, so per the runbook the service role can create it.
  Whether C1 matches the runbook is still not observed. Turning the index on
  is one operator statement in `l9_memory`: `CREATE EXTENSION pg_trgm`. The
  next start of the service builds the index.
- Validation: `tests/regression/test_mem_pretrigram.py`, against PostgreSQL 16
  in a throwaway database per case. With pg_trgm, the three indexes are
  created, and a plan of the store's own fragment, bound by the production
  binder, reaches all three with no sequential scan. Without it, no index is
  created and search returns the same hits. A record holding U+0130 stays in
  the candidate window with or without the indexes. Escaped patterns agree
  with `strpos` on `_`, `%` and `\`.

The read is bounded instead, and no wait in the PostgreSQL store is unbounded:

- **Connect.** `PostgresRecordStore` passes `connect_timeout`
  (`connect_timeout_s`, default 10 s) to libpq. The keyword takes precedence
  over a DSN value.
- **Locks.** Every session sets `lock_timeout` (`lock_timeout_ms`, default
  10 000 ms) beside the existing session `statement_timeout` (30 000 ms).
- **Search read.** `search_record_window` runs under its own `SET LOCAL
  statement_timeout` (`search_statement_timeout_ms`, default 10 000 ms). When a
  retrieval deadline (M-G) is active, the tighter of the two bounds applies. A
  cancel caused by the deadline stays `DeadlineExceeded` (`DEFERRED`). A cancel
  caused by the search bound is a `StoreError`. The planner reports it as it
  reports any canonical-store failure: `stores_failed["postgres"]` and
  `strategies_failed["lexical-ranking"]`, with status `FAILED`. The caller gets
  a receipt within the bound rather than waiting out the session timeout. A
  lock wait cancelled by `lock_timeout` is reported the same way.
- Zero and negative values are refused (`ConfigurationError`). PostgreSQL and
  libpq read zero as "no limit".

The bounds are constructor arguments with the defaults above
(`DEFAULT_CONNECT_TIMEOUT_S`, `DEFAULT_LOCK_TIMEOUT_MS`,
`DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS` in `adapters/postgres_store.py`). Exposing
them as `L9_MEMORY_POSTGRES_*` settings belongs to the configuration owner.

The superset semantics above are unchanged: the predicate, its needles and the
one-row-past truncation proof are untouched. `tests/regression/test_mem_pg_prefilter_bounds.py`
runs against PostgreSQL 16 and covers:

- the session's `connect_timeout`, `lock_timeout` and `statement_timeout`;
- the search read's own `statement_timeout`;
- a search blocked by a held table lock, which fails within each bound with
  the failure in the receipt;
- bounded and wide reads returning the same hits.

### Startup, error class and settings (MEM-FIX-CARRY, 2026-12-12)

From the master's audit of #330 (comment 7636800428):

- **Startup waits for a concurrent initializer.** Schema initialization takes
  two blocking advisory locks on purpose: the schema-init lock and the
  schema-9 backfill lock. A second process therefore waits for the first.
  Under the session `lock_timeout`, a slow first initializer made the second
  fail startup with `StoreError`. The initialization transaction now runs
  `SET LOCAL lock_timeout = 0`. The waiting lock statement itself is also
  exempt from `statement_timeout` (audit F1 on #335): with only
  `lock_timeout` lifted, the 30 s session `statement_timeout` still cancelled
  a second initializer waiting longer than that. `_wait_for_startup_lock`
  runs the wait alone under `startup_lock_timeout_ms` (default 600 000 ms,
  MEM-CONV-335 F02) and restores the session value at once, so every DDL, migration and backfill statement after it stays
  bounded. Every other transaction keeps the session `lock_timeout`. The governed-write snapshot lock
  (`_require_phase_lock_snapshot`) is not a startup path and stays bounded.
- **The startup wait is finite (MEM-CONV-335 F02).** Nothing outside the
  process bounds a stalled initializer: the image `HEALTHCHECK` only marks the
  container unhealthy, the compose `restart: unless-stopped` policy reacts to an
  exit, never a hang, and the carrier loop restarts only an exited process. A
  lock holder that never releases, such as a session idle in transaction,
  would hold a restarting container unready forever. Each advisory-lock wait
  therefore runs under `startup_lock_timeout_ms` (default 600 000 ms, a
  positive integer like every other bound): long enough for a legitimate
  migration, after which startup fails with `StoreError` and the process
  exits for the restart policy to act on.
- **Error class.** A statement cancelled by `lock_timeout` or
  `statement_timeout` outside an active retrieval deadline surfaces as the base
  `StoreError`, not `StoreConnectionError`. A failed or timed-out connect
  surfaces as `StoreConnectionError`. A remote consumer cannot retry its way
  past either within the call. The Cursor-Governance client (CG-HOSTED-HARDEN
  S1) must treat both as `UNAVAILABLE`, never as an empty result.
- **Settings.** The bounds remain constructor arguments. Exposing them as
  `L9_MEMORY_POSTGRES_*` settings touches the configuration models, the loader
  and the store factory, so it is a follow-up for the configuration owner.

`tests/regression/test_mem_fix_carry_pg_startup_bounds.py` covers this section
against PostgreSQL 16:

- an initializer waits out a held schema-init lock and a held backfill lock;
  without the exemption both failed at a 200 ms `lock_timeout`;
- ordinary reads keep the session `lock_timeout`;
- a connect to a server that accepts TCP and never answers fails within
  `connect_timeout`, where an unbounded connect is still waiting after 15 s.

### Settings (MEM-PG-SETTINGS, 2026-12-12)

This supersedes the **Settings** bullet above, which recorded the work as a
follow-up. The PostgreSQL bounds are now settings, loaded like
`L9_MEMORY_POSTGRES_STATEMENT_TIMEOUT_MS` and passed by `build_store`:

| Environment | Setting | Default | Range |
|---|---|---|---|
| `L9_MEMORY_POSTGRES_CONNECT_TIMEOUT_S` | `postgres_connect_timeout_s` | 10 | 1–300 |
| `L9_MEMORY_POSTGRES_LOCK_TIMEOUT_MS` | `postgres_lock_timeout_ms` | 10 000 | 100–600 000 |
| `L9_MEMORY_POSTGRES_SEARCH_STATEMENT_TIMEOUT_MS` | `postgres_search_statement_timeout_ms` | 10 000 | 1 000–600 000 |
| `L9_MEMORY_POSTGRES_STARTUP_LOCK_TIMEOUT_MS` | `postgres_startup_lock_timeout_ms` | 600 000 | 1 000–3 600 000 |

The defaults equal the store's `DEFAULT_*` constants, so an unset deployment is
unchanged. A value outside its range, zero included, or a value that is not
an integer fails startup with `ConfigurationError`. Zero is refused because
PostgreSQL and libpq read it as "no limit". The search bound still never
exceeds `postgres_statement_timeout_ms` for a read (the `_cursor` rule from
the #330 review). `tests/unit/test_mem_pg_settings.py` covers
the defaults, the environment values reaching the store through `build_store`,
and the refused values.
