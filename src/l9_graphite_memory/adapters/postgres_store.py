# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/adapters/postgres_store.py
#   layer: adapter
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""PostgreSQL canonical store for shared, durable, multi-agent deployments."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from pydantic import ValidationError

from l9_graphite_memory.contracts import (
    LEGACY_PROVIDER_TYPE,
    ArchiveReceipt,
    ConflictLinkReceipt,
    DeletionReceipt,
    DeletionStatus,
    GraphCutoverReceipt,
    LegacyProjectionReleaseReceipt,
    LifecycleTransitionReceipt,
    MaintenanceRunReceipt,
    MemoryRecord,
    MemorySearchRequest,
    MemoryState,
    MemoryStatusEvent,
    OutboxEvent,
    OutboxStatus,
    PhaseLockReceipt,
    ProjectionLink,
    ProjectionRebuildReceipt,
    ProjectionRetirementReceipt,
    WriteReceipt,
)
from l9_graphite_memory.contracts.generated_data import (
    RevalidationRequirement,
    SourceInvalidationEvent,
    SourceSelectorRecord,
    source_selectors_for_record,
)
from l9_graphite_memory.contracts.listing import (
    NO_LIST_SELECTORS,
    ListPosition,
    ListSelectors,
    RecordPage,
    RefusedRow,
)
from l9_graphite_memory.errors import (
    ConfigurationError,
    IdempotencyConflict,
    PhaseLockSnapshotConflict,
    ProjectionLinkConflict,
    StoreConnectionError,
    StoreError,
    UnsupportedSchemaVersion,
)
from l9_graphite_memory.ports.phase_lock import PhaseLockPrecondition, snapshot_digest
from l9_graphite_memory.ports.record_store import (
    LEXICAL_PREFILTER_UNICODE_FOLDS,
    REFERENCE_LOOKUP_LIMIT,
    RecordList,
    SearchCandidateWindow,
    require_reference_lookup,
    search_candidate_window,
    search_lexical_terms,
)
from l9_graphite_memory.ports.service_capability import (
    ServiceWriteCapability,
    require_service_write_capability,
)
from l9_graphite_memory.redaction import STORE_UNAVAILABLE, redact_connection_error
from l9_graphite_memory.retrieval.deadline import (
    POSTGRES_QUERY_CANCELED,
    DeadlineExceeded,
    store_timeout_ms,
)
from l9_graphite_memory.schema import schema_registry

# Register built-in migrations.
from l9_graphite_memory.schema import upcasters as _upcasters  # noqa: F401

if TYPE_CHECKING:  # pragma: no cover - typing only
    from psycopg2.extensions import connection as _Connection
else:  # pragma: no cover - runtime alias
    _Connection = Any

_SCHEMA_VERSION = 9

# Connection and read bounds (MEM-PG-PREFILTER). Each is a constructor
# argument of PostgresRecordStore; these are the documented defaults.
#: libpq ``connect_timeout``: seconds to wait for the server to answer a connect.
DEFAULT_CONNECT_TIMEOUT_S = 10
#: Session ``lock_timeout``: a statement waiting this long on a lock fails.
DEFAULT_LOCK_TIMEOUT_MS = 10_000
#: ``statement_timeout`` for one search-window read; tighter than the
#: session-wide ``statement_timeout`` because the lexical pre-filter is unindexed.
DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS = 10_000
#: ``statement_timeout`` for each startup advisory-lock wait (schema init and
#: schema-9 backfill). Long, so a concurrent initializer migrating a large
#: store finishes first; finite, so a holder that never releases fails startup
#: with ``StoreError`` instead of hanging it. Neither the container healthcheck
#: nor the restart policy bounds a stalled initializer (MEM-CONV-335 F02).
DEFAULT_STARTUP_LOCK_TIMEOUT_MS = 600_000

log = logging.getLogger("l9.memory.store.postgres")


# Fixed query text. A search statement is composed only from the literal
# fragments below, so no value is ever formatted into a statement: every value
# travels as a bound parameter.
_SEARCH_RECORDS_PREDICATES = (
    "SELECT record_id, record_json FROM memory_records "
    "WHERE tenant_id = %s AND namespace IN %s AND state IN %s "
    "AND confidence_score >= %s AND valid_from <= %s "
    "AND (valid_to IS NULL OR valid_to > %s) AND recorded_at <= %s"
)
_SEARCH_RECORDS_ORDER = " ORDER BY recorded_at DESC LIMIT %s"
# The tag selector is part of the predicate, so the recency window is cut over
# tag matches only and newer untagged records cannot displace one (ADR-039 amendment 2026-11-22).
# Containment of a JSON array of strings is exact element equality, the same
# rule the planner applies.
_SEARCH_BY_CLASS = " AND memory_class IN %s"
_SEARCH_BY_TAGS = " AND tags_json::jsonb @> %s::jsonb"
# M-C1 read selectors. The author term is written exactly as the expression
# index ``idx_records_source_agent`` so the planner can use it.
_SEARCH_RECORDED_AFTER = " AND recorded_at > %s"
_SEARCH_BY_AUTHOR = " AND (provenance_json::jsonb->>'source_agent_id') = %s"
_SEARCH_BY_IDEMPOTENCY_KEY = " AND idempotency_key = %s"
# The lexical pre-filter (ADR-039 amendment 2026-12-11): keep a row only when a
# needle is a substring of its lower-cased content or assertion, so the window
# is cut over records that could score lexical relevance. ``lower`` under the
# "C" collation folds ASCII only, whatever the database collation, as the
# pre-filter requires. One bound text array of escaped `%needle%` patterns,
# bound to both placeholders; the needles never enter the SQL. `LIKE ANY` is
# the form a pg_trgm GIN index on the same expressions can serve
# (MEM-PRETRIGRAM); the EXISTS-over-unnest form it replaces never could.
#
# The Unicode-fold needles (U+0130, U+212A) are single characters, which have
# no trigram: inside the LIKE ANY array they would turn every indexed search
# into a full-index scan (#337 review). They are tested by their own arm
# instead, a regular-expression class over the raw content, which a small
# partial index serves. Raw content is equivalent to the old test: an
# ASCII-only lower leaves both characters unchanged, and the serialized
# assertion escapes every non-ASCII character, so a fold needle never matched
# assertion_json. The class is built from the constant, so it cannot drift.
_FOLD_CLASS = "[" + "".join(LEXICAL_PREFILTER_UNICODE_FOLDS) + "]"
_FOLD_ARM = f"content ~ '{_FOLD_CLASS}'"
_SEARCH_LEXICAL_PREFILTER = (
    ' AND (lower(content COLLATE "C") LIKE ANY (%s::text[]) '
    "OR lower(COALESCE(assertion_json, '') COLLATE \"C\") LIKE ANY (%s::text[]) "
    "OR " + _FOLD_ARM + ")"
)
# The two LIKE expressions above, indexed when the database has pg_trgm. The
# operator class is qualified by the extension's schema at run time.
_TRIGRAM_INDEXES: tuple[tuple[str, str], ...] = (
    ("idx_records_content_trgm", 'lower(content COLLATE "C")'),
    ("idx_records_assertion_trgm", "lower(COALESCE(assertion_json, '') COLLATE \"C\")"),
)
# The fold arm's index: only rows holding a fold character, so it stays tiny.
_FOLD_INDEX = "idx_records_prefilter_fold"
# M-E as-of read (F1): recorded by then, and in an admitted state *then*. The
# state at T is the new_state of the record's last status event at or before T
# (a legacy row with none: the previous_state of its first later event, else
# its current state), the rule ``state_as_of`` states for every store.
_SEARCH_AS_OF_RECORDED = " AND recorded_at <= %s"
_STATE_AS_OF_SQL = """COALESCE(
    (SELECT e.new_state FROM memory_status_events e
      WHERE e.record_id = memory_records.record_id AND e.occurred_at <= %s
      ORDER BY e.occurred_at DESC, e.event_id COLLATE "C" DESC LIMIT 1),
    (SELECT e.previous_state FROM memory_status_events e
      WHERE e.record_id = memory_records.record_id AND e.occurred_at > %s
      ORDER BY e.occurred_at ASC, e.event_id COLLATE "C" ASC LIMIT 1),
    memory_records.state)"""
_SEARCH_AS_OF_STATE = " AND " + _STATE_AS_OF_SQL + " IN %s"
_RECORD_STATES_AS_OF_SQL = (
    "SELECT record_id, " + _STATE_AS_OF_SQL + " AS state_then FROM memory_records "
    "WHERE tenant_id = %s AND record_id IN %s AND recorded_at <= %s"
)


@dataclass(frozen=True)
class _SearchSelector:
    """One optional search selector: a literal SQL fragment and its bound value.

    ``fragment`` is a module literal holding one or more ``%s`` placeholders,
    all bound to the same value. ``bind`` returns that parameter, or ``None``
    when the request does not use the selector, in which case the fragment is
    omitted.
    """

    fragment: str
    bind: Callable[[MemorySearchRequest], Any | None]


def _bind_memory_classes(request: MemorySearchRequest) -> Any | None:
    if not request.memory_classes:
        return None
    return tuple(item.value for item in request.memory_classes)


def _bind_tags(request: MemorySearchRequest) -> Any | None:
    if not request.tags:
        return None
    return _json(list(request.tags))


def _bind_recorded_after(request: MemorySearchRequest) -> Any | None:
    return request.recorded_after


def _bind_author(request: MemorySearchRequest) -> Any | None:
    return request.author


def _bind_idempotency_key(request: MemorySearchRequest) -> Any | None:
    return request.idempotency_key


def _like_substring_pattern(needle: str) -> str:
    """A LIKE pattern matching exactly the strings that contain ``needle``.

    The default LIKE escape character is the backslash, so a backslash, a
    percent sign or an underscore in the needle is escaped and matches only
    itself. Substring containment is then the same test ``strpos(...) > 0``
    made before MEM-PRETRIGRAM.
    """

    escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _bind_lexical_prefilter(request: MemorySearchRequest) -> Any | None:
    # The terms only; the fold needles are the fragment's own arm (_FOLD_ARM).
    return [_like_substring_pattern(term) for term in search_lexical_terms(request)] or None


def _bind_as_of(request: MemorySearchRequest) -> Any | None:
    return request.as_of


def _compose_as_of_state(request: MemorySearchRequest) -> tuple[str, list[Any]]:
    """The as-of state term: one literal fragment, three bound values."""

    if request.as_of is None:
        return "", []
    states = tuple(item.value for item in request.as_of_states)
    return _SEARCH_AS_OF_STATE, [request.as_of, request.as_of, states]


# The fixed, ordered selector table. A statement is the base predicate, then the
# fragment of each selector the request uses in this order, then the order and
# limit clause; parameters follow the same order. A new selector is a new row,
# never a new statement per combination.
_SEARCH_SELECTORS: tuple[_SearchSelector, ...] = (
    _SearchSelector(fragment=_SEARCH_BY_CLASS, bind=_bind_memory_classes),
    _SearchSelector(fragment=_SEARCH_BY_TAGS, bind=_bind_tags),
    _SearchSelector(fragment=_SEARCH_RECORDED_AFTER, bind=_bind_recorded_after),
    _SearchSelector(fragment=_SEARCH_BY_AUTHOR, bind=_bind_author),
    _SearchSelector(fragment=_SEARCH_BY_IDEMPOTENCY_KEY, bind=_bind_idempotency_key),
    _SearchSelector(fragment=_SEARCH_AS_OF_RECORDED, bind=_bind_as_of),
    _SearchSelector(fragment=_SEARCH_LEXICAL_PREFILTER, bind=_bind_lexical_prefilter),
)


def _compose_search(request: MemorySearchRequest) -> tuple[str, list[Any]]:
    """Return the selector SQL suffix and its bound values for ``request``.

    The suffix is a concatenation of literal fragments from
    :data:`_SEARCH_SELECTORS` only; request values never enter it.
    """
    fragments: list[str] = []
    values: list[Any] = []
    for selector in _SEARCH_SELECTORS:
        value = selector.bind(request)
        if value is None:
            continue
        fragments.append(selector.fragment)
        values.extend([value] * selector.fragment.count("%s"))
    return "".join(fragments), values


# memory.list (M-C2): the same literal selector fragments as search, over a
# base predicate without the search-only coordinates (confidence, valid time),
# then an exclusive keyset position and ascending order. record_id is TEXT,
# compared and sorted under the "C" collation so its order is the byte order of
# the canonical UUID text on every database, as in the other stores.
_LIST_PAGE_PREDICATES = (
    "SELECT record_id, recorded_at, record_json FROM memory_records "
    "WHERE tenant_id = %s AND namespace IN %s AND state IN %s"
)
_LIST_PAGE_AFTER = ' AND (recorded_at > %s OR (recorded_at = %s AND record_id COLLATE "C" > %s))'
_LIST_PAGE_ORDER = ' ORDER BY recorded_at ASC, record_id COLLATE "C" ASC LIMIT %s'


@dataclass(frozen=True)
class _ListSelector:
    """One optional list selector: a search fragment literal and its bound value."""

    fragment: str
    bind: Callable[[ListSelectors], Any | None]


_LIST_SELECTORS: tuple[_ListSelector, ...] = (
    _ListSelector(
        fragment=_SEARCH_BY_CLASS,
        bind=lambda s: tuple(item.value for item in s.memory_classes) or None,
    ),
    _ListSelector(fragment=_SEARCH_BY_TAGS, bind=lambda s: _json(list(s.tags)) if s.tags else None),
    _ListSelector(fragment=_SEARCH_RECORDED_AFTER, bind=lambda s: s.recorded_after),
    _ListSelector(fragment=_SEARCH_BY_AUTHOR, bind=lambda s: s.author),
    _ListSelector(fragment=_SEARCH_BY_IDEMPOTENCY_KEY, bind=lambda s: s.idempotency_key),
)


def _compose_list(selectors: ListSelectors) -> tuple[str, list[Any]]:
    """The selector SQL suffix and bound values for one list page.

    Like :func:`_compose_search`, the suffix is built only from literal
    fragments; request values travel as bound parameters.
    """
    fragments: list[str] = []
    values: list[Any] = []
    for selector in _LIST_SELECTORS:
        value = selector.bind(selectors)
        if value is None:
            continue
        fragments.append(selector.fragment)
        values.append(value)
    return "".join(fragments), values


_LIST_RECORDS_PREDICATES = (
    "SELECT record_id, record_json FROM memory_records WHERE tenant_id = %s AND namespace = %s"
)
_LIST_RECORDS_SQL = _LIST_RECORDS_PREDICATES + _SEARCH_RECORDS_ORDER
_LIST_RECORDS_BY_STATE_SQL = _LIST_RECORDS_PREDICATES + " AND state IN %s" + _SEARCH_RECORDS_ORDER
# Unbounded variants for callers that must see the complete namespace, such as
# the phase-lock snapshot the service digests before a governed write.
_LIST_RECORDS_UNBOUNDED_SQL = _LIST_RECORDS_PREDICATES + " ORDER BY recorded_at DESC"
_LIST_RECORDS_BY_STATE_UNBOUNDED_SQL = (
    _LIST_RECORDS_PREDICATES + " AND state IN %s ORDER BY recorded_at DESC"
)
# Unbounded and unordered on purpose: the phase-lock snapshot must digest
# every active record in the namespace, and snapshot_digest sorts itself.
_PHASE_LOCK_SNAPSHOT_SQL = _LIST_RECORDS_PREDICATES + " AND state = %s"
# Structured selector lookup (ADR-095): equality through the selector indexes,
# joined to the owning record for tenant and lifecycle state.
_SELECTOR_MATCH_SQL = (
    "SELECT DISTINCT s.record_id FROM memory_source_selectors AS s "
    "JOIN memory_records AS r ON r.record_id = s.record_id "
    "WHERE s.selector_type = %s AND s.selector_value = %s AND s.active "
    "AND r.tenant_id = %s AND r.state = %s"
)
_SELECTOR_MATCH_ORDER = " ORDER BY s.record_id"


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _parse_timestamp(value: str) -> datetime:
    """Read an ISO-8601 timestamp from a stored JSON payload.

    Record payloads carry two spellings of UTC: ``+00:00`` from
    ``datetime.isoformat()`` and ``Z`` from pydantic's JSON mode. Python 3.10's
    ``fromisoformat`` accepts only the first, so the suffix is normalised here
    rather than trusting whichever writer last touched the payload.
    """

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _driver() -> Any:
    """Import the driver lazily so the base package stays dependency-light."""

    try:
        import psycopg2
        import psycopg2.extras
    except ModuleNotFoundError as exc:  # pragma: no cover - environment dependent
        raise ConfigurationError(
            "the postgres store backend requires the 'postgres' extra "
            "(pip install 'l9-graphite-memory[postgres]')"
        ) from exc
    return psycopg2


class PostgresRecordStore:
    """Shared canonical store.

    Semantics match :class:`SQLiteRecordStore` exactly -- the conformance suite
    runs both against the same contract. The difference is deployment shape: one
    PostgreSQL instance is the single canonical authority for every agent and
    worker, where a SQLite file is authoritative only for the process that can
    reach that file.
    """

    name = "postgres"

    def __init__(
        self,
        dsn: str,
        *,
        statement_timeout_ms: int = 30_000,
        connect_timeout_s: int = DEFAULT_CONNECT_TIMEOUT_S,
        lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
        search_statement_timeout_ms: int = DEFAULT_SEARCH_STATEMENT_TIMEOUT_MS,
        startup_lock_timeout_ms: int = DEFAULT_STARTUP_LOCK_TIMEOUT_MS,
    ) -> None:
        if not dsn or not dsn.strip():
            raise ConfigurationError("postgres store requires a non-empty DSN")
        # Every bound is a positive integer. Zero means "no limit" to
        # PostgreSQL and libpq, which is exactly the unbounded wait these
        # settings exist to remove (MEM-PG-PREFILTER), so it is refused.
        for name, value in (
            ("statement_timeout_ms", statement_timeout_ms),
            ("connect_timeout_s", connect_timeout_s),
            ("lock_timeout_ms", lock_timeout_ms),
            ("search_statement_timeout_ms", search_statement_timeout_ms),
            ("startup_lock_timeout_ms", startup_lock_timeout_ms),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ConfigurationError(f"postgres store {name} must be a positive integer")
        self.dsn = dsn
        self.statement_timeout_ms = statement_timeout_ms
        self.connect_timeout_s = connect_timeout_s
        self.lock_timeout_ms = lock_timeout_ms
        self.search_statement_timeout_ms = search_statement_timeout_ms
        self.startup_lock_timeout_ms = startup_lock_timeout_ms
        self._local = threading.local()
        # Every connection any thread opened, so close() can release them all.
        # The thread-local slot alone let close() reach only the calling
        # thread's connection and leaked one server backend per worker thread
        # (F04).
        self._connections_lock = threading.Lock()
        self._connections: list[Any] = []
        self._initialized = False

    # -- connection management ------------------------------------------------

    def _redact(self, text: str) -> str:
        return redact_connection_error(text, self.dsn)

    def _connection(self) -> Any:
        connection = getattr(self._local, "connection", None)
        if connection is None or connection.closed:
            psycopg2 = _driver()
            try:
                # ``connect_timeout`` bounds the wait for an unreachable
                # server; without it libpq waits on the operating system's TCP
                # timeout. The keyword takes precedence over a value in the
                # DSN (psycopg2 >= 2.7), so the bound always holds.
                connection = psycopg2.connect(self.dsn, connect_timeout=self.connect_timeout_s)
            except psycopg2.Error as exc:
                # The driver's text and its traceback quote the DSN (URI form)
                # or the host, port and user it tried, so neither the message
                # nor the chained cause may leave this frame (U-011).
                raise StoreConnectionError(
                    f"postgres connection failed ({type(exc).__name__}): {self._redact(str(exc))}",
                    driver_error=type(exc).__name__,
                ) from None
            connection.autocommit = False
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = %s", (self.statement_timeout_ms,))
                # A statement waiting on a lock fails after lock_timeout
                # instead of queueing behind a long transaction until the
                # statement timeout (MEM-PG-PREFILTER).
                cursor.execute("SET lock_timeout = %s", (self.lock_timeout_ms,))
            connection.commit()
            with self._connections_lock:
                self._connections = [item for item in self._connections if not item.closed]
                self._connections.append(connection)
            self._local.connection = connection
        return connection

    @contextmanager
    def _cursor(self, *, read_timeout_ms: int | None = None) -> Iterator[Any]:
        """Read cursor. Reads run in their own transaction and never leave one open.

        Under an active retrieval deadline (M-G) the read is bounded by the time
        left: ``SET LOCAL statement_timeout`` scopes the bound to this read's
        transaction only, and a query the server cancels for it is reported as
        :class:`DeadlineExceeded`.

        ``read_timeout_ms`` is a read's own bound (the search window passes
        :attr:`search_statement_timeout_ms`). The tighter of it and the
        deadline applies. A query cancelled by the read's own bound is a store
        failure, :class:`StoreError`, never a deadline: the caller reports it
        and the search degrades instead of waiting out the session's statement
        timeout (MEM-PG-PREFILTER). Without either bound nothing changes.
        """

        psycopg2 = _driver()
        # Checked before any statement: an expired deadline never opens a read.
        deadline_ms = store_timeout_ms()
        bounds = [value for value in (deadline_ms, read_timeout_ms) if value is not None]
        # ``SET LOCAL statement_timeout`` replaces the session value for this
        # transaction rather than adding a second bound, so the session's own
        # ``statement_timeout_ms`` is included: a per-read bound may only
        # tighten the configured limit, never relax it.
        timeout_ms = min(*bounds, self.statement_timeout_ms) if bounds else None
        connection = self._connection()
        try:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                if timeout_ms is not None:
                    cursor.execute("SET LOCAL statement_timeout = %s", (timeout_ms,))
                yield cursor
            connection.commit()
        except psycopg2.Error as exc:
            self._rollback(connection)
            if timeout_ms is not None and getattr(exc, "pgcode", None) == POSTGRES_QUERY_CANCELED:
                if deadline_ms is not None and deadline_ms == timeout_ms:
                    raise DeadlineExceeded("postgres query") from exc
                raise StoreError(
                    f"postgres read exceeded its statement timeout ({timeout_ms} ms)"
                ) from exc
            raise StoreError(f"postgres read failed: {self._redact(str(exc))}") from exc

    @contextmanager
    def _transaction(self) -> Iterator[Any]:
        psycopg2 = _driver()
        connection = self._connection()
        try:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                yield cursor
            connection.commit()
        except Exception as exc:
            self._rollback(connection)
            # A connection the server dropped (PostgreSQL restarted under an open
            # connection) surfaces as a raw driver error from whichever call
            # first uses it. Report it as the store's connection failure, so
            # callers that handle StoreError (the continuous outbox worker)
            # recover; the next use reconnects because the connection is closed.
            # Every other driver error (integrity, query cancelled, ...) is
            # re-raised unchanged for the caller's own handling. The driver text
            # quotes connection values, so only its redacted form travels (U-011).
            if self._connection_lost(exc, connection):
                raise StoreConnectionError(
                    f"postgres connection failed ({type(exc).__name__}): {self._redact(str(exc))}",
                    driver_error=type(exc).__name__,
                ) from None
            raise

    @staticmethod
    def _connection_lost(exc: BaseException, connection: Any) -> bool:
        """True when ``exc`` means the connection itself is gone, not the statement."""

        psycopg2 = _driver()
        if isinstance(exc, psycopg2.InterfaceError):
            return True
        return isinstance(exc, psycopg2.OperationalError) and bool(connection.closed)

    @staticmethod
    def _rollback(connection: Any) -> None:
        """Roll back unless the server already closed the connection.

        A rollback on a connection the server dropped raises its own driver
        error, which would replace the StoreError the caller handles (a probe
        answered 500 instead of 503 while the database was down). A closed
        connection has nothing to roll back; the next use reconnects.
        """

        if connection.closed:
            return
        try:
            connection.rollback()
        except _driver().Error:
            if not connection.closed:
                raise

    # -- lifecycle ------------------------------------------------------------

    def _wait_for_startup_lock(
        self, tx: Any, statement: str, params: tuple[Any, ...] | None = None
    ) -> None:
        """Wait, under the long startup bound, for a startup advisory lock.

        The schema-init and schema-9 backfill locks make a second initializer
        wait for the first on purpose. A first initializer migrating a large
        store can hold them past the ordinary bounds, so neither
        ``lock_timeout`` (exempted for the whole initialization transaction)
        nor the session ``statement_timeout`` may cancel this one statement.
        It runs under ``startup_lock_timeout_ms`` instead: long enough for a
        legitimate migration, finite so a holder that never releases fails
        startup with ``StoreError`` rather than hanging it, since nothing
        outside the process restarts a stalled initializer (MEM-CONV-335 F02).
        The session value is restored at once, so every DDL, migration and
        backfill statement after the wait stays bounded (MEM-FIX-CARRY, audit
        F1 on #335).
        """

        tx.execute("SET LOCAL statement_timeout = %s", (self.startup_lock_timeout_ms,))
        tx.execute(statement, params)
        tx.execute("SET LOCAL statement_timeout = %s", (self.statement_timeout_ms,))

    def initialize(self) -> None:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS memory_records (
                record_id TEXT PRIMARY KEY,
                schema_version TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                memory_class TEXT NOT NULL,
                content TEXT NOT NULL,
                assertion_json TEXT,
                valid_from TIMESTAMPTZ NOT NULL,
                valid_to TIMESTAMPTZ,
                recorded_at TIMESTAMPTZ NOT NULL,
                source_observed_at TIMESTAMPTZ,
                superseded_at TIMESTAMPTZ,
                provenance_json TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                confidence_json TEXT NOT NULL,
                confidence_score DOUBLE PRECISION NOT NULL,
                state TEXT NOT NULL,
                tags_json TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                normalized_digest TEXT NOT NULL,
                original_digest TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                supersedes_json TEXT NOT NULL,
                references_json TEXT NOT NULL DEFAULT '[]',
                conflicts_with_json TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                record_json TEXT NOT NULL,
                UNIQUE (tenant_id, namespace, idempotency_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_records_namespace_time ON memory_records(tenant_id, namespace, valid_from, valid_to)",
            "CREATE INDEX IF NOT EXISTS idx_records_state_class ON memory_records(state, memory_class)",
            "CREATE INDEX IF NOT EXISTS idx_records_digest ON memory_records(tenant_id, namespace, normalized_digest)",
            # M-C1 read selectors: index-only DDL, no schema version bump. The
            # idempotency selector reuses the existing unique index.
            "CREATE INDEX IF NOT EXISTS idx_records_source_agent ON memory_records(tenant_id, ((provenance_json::jsonb->>'source_agent_id')))",
            "CREATE INDEX IF NOT EXISTS idx_records_recorded ON memory_records(tenant_id, namespace, recorded_at)",
            # M-E reverse lookup (which records reference this id): index-only,
            # so a rollback to an earlier release still starts on this store.
            "CREATE INDEX IF NOT EXISTS idx_records_references ON memory_records USING GIN ((references_json::jsonb) jsonb_path_ops)",
            """
            CREATE TABLE IF NOT EXISTS memory_status_events (
                event_id TEXT PRIMARY KEY,
                record_id TEXT NOT NULL REFERENCES memory_records(record_id),
                previous_state TEXT,
                new_state TEXT NOT NULL,
                reason TEXT NOT NULL,
                actor TEXT NOT NULL,
                occurred_at TIMESTAMPTZ NOT NULL,
                receipt_id TEXT,
                event_json TEXT NOT NULL
            )
            """,
            # M-E as-of read: a record's status events by time. Index-only.
            "CREATE INDEX IF NOT EXISTS idx_status_events_record_time ON memory_status_events(record_id, occurred_at)",
            """
            CREATE TABLE IF NOT EXISTS operation_receipts (
                receipt_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                aggregate_id TEXT,
                status TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                receipt_json TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS outbox_events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                aggregate_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL,
                next_attempt_at TIMESTAMPTZ NOT NULL,
                last_error TEXT,
                created_at TIMESTAMPTZ NOT NULL,
                delivered_at TIMESTAMPTZ,
                lease_id TEXT,
                lease_owner TEXT,
                lease_expires_at TIMESTAMPTZ,
                event_json TEXT NOT NULL
            )
            """,
            # A pre-lease outbox table gains its lease columns before any index
            # that names them is created (A2-L1-05).
            "ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS lease_id TEXT",
            "ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS lease_owner TEXT",
            "ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ",
            "CREATE INDEX IF NOT EXISTS idx_outbox_due ON outbox_events(status, next_attempt_at)",
            "CREATE INDEX IF NOT EXISTS idx_outbox_lease ON outbox_events(status, lease_expires_at)",
            # One row per durable provider copy, keyed by target identity
            # (ADR-084).
            """
            CREATE TABLE IF NOT EXISTS projection_links (
                record_id TEXT NOT NULL REFERENCES memory_records(record_id),
                target_identity TEXT NOT NULL,
                projection_name TEXT NOT NULL,
                provider_type TEXT NOT NULL,
                namespace TEXT NOT NULL,
                locator TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                link_json TEXT NOT NULL,
                PRIMARY KEY (record_id, target_identity)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_projection_links_locator ON projection_links(projection_name, locator)",
            "CREATE INDEX IF NOT EXISTS idx_projection_links_target ON projection_links(target_identity, locator)",
            """
            CREATE TABLE IF NOT EXISTS maintenance_runs (
                run_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                status TEXT NOT NULL,
                applied BOOLEAN NOT NULL,
                watermark TIMESTAMPTZ NOT NULL,
                started_at TIMESTAMPTZ NOT NULL,
                completed_at TIMESTAMPTZ,
                receipt_json TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_maintenance_runs_namespace ON maintenance_runs(tenant_id, namespace, applied, watermark)",
            """
            CREATE TABLE IF NOT EXISTS maintenance_actions (
                action_digest TEXT NOT NULL,
                run_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                operation TEXT NOT NULL,
                applied BOOLEAN NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                PRIMARY KEY (tenant_id, namespace, action_digest)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS phase_locks (
                lock_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                task_signature TEXT NOT NULL,
                granted BOOLEAN NOT NULL,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                receipt_json TEXT NOT NULL,
                UNIQUE(tenant_id, namespace, task_signature)
            )
            """,
            # Schema 9: structured source selectors, applied source
            # invalidations, and their revalidation requirements (ADR-095).
            """
            CREATE TABLE IF NOT EXISTS memory_source_selectors (
                selector_id TEXT PRIMARY KEY,
                record_id TEXT NOT NULL REFERENCES memory_records(record_id),
                repository TEXT NOT NULL,
                selector_type TEXT NOT NULL,
                selector_value TEXT NOT NULL,
                active BOOLEAN NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                deactivated_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_selector_repository_value ON memory_source_selectors(repository, selector_type, selector_value, active)",
            "CREATE INDEX IF NOT EXISTS idx_selector_record_active ON memory_source_selectors(record_id, active)",
            "CREATE INDEX IF NOT EXISTS idx_selector_type_value ON memory_source_selectors(selector_type, selector_value, active)",
            """
            CREATE TABLE IF NOT EXISTS source_invalidation_events (
                tenant_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                request_digest TEXT NOT NULL,
                event_type TEXT NOT NULL,
                repository TEXT,
                matched INTEGER NOT NULL,
                transitioned INTEGER NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                event_json TEXT NOT NULL,
                PRIMARY KEY (tenant_id, event_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS revalidation_requirements (
                requirement_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                record_id TEXT NOT NULL REFERENCES memory_records(record_id),
                invalidation_event_id TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                requirement_json TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_revalidation_record ON revalidation_requirements(record_id, status)",
        ]
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                # Initialization waits for a concurrent initializer on purpose:
                # the schema-init and schema-9 backfill advisory locks below
                # are blocking waits, and a migration on a large store can hold
                # them past the session lock_timeout. The session bound would
                # then fail startup with StoreError although the other
                # initializer is making progress. This transaction alone runs
                # with no lock_timeout. The two advisory-lock waits run under
                # the long startup_lock_timeout_ms (_wait_for_startup_lock);
                # every other statement in it keeps the session
                # statement_timeout (MEM-FIX-CARRY, #330 audit and #335 audit
                # F1; MEM-CONV-335 F02).
                tx.execute("SET LOCAL lock_timeout = 0")
                # Concurrent `CREATE ... IF NOT EXISTS` races in the catalog:
                # two processes cold-starting on one empty schema would fail
                # with a pg_type unique violation. The transaction-scoped
                # advisory lock, keyed to the schema, makes the second
                # initializer wait and then find the tables in place.
                self._wait_for_startup_lock(
                    tx,
                    "SELECT pg_advisory_xact_lock(hashtextextended("
                    "'l9-memory-schema-init:' || coalesce(current_schema(), ''), 0))",
                )
                # Fails closed before any DDL on a newer schema (F03). On the
                # current or an older one every statement below re-asserts its
                # object, so initialization also repairs drift.
                self._refuse_newer_schema(tx)
                self._migrate_phase_locks_to_tenants(tx)
                self._migrate_projection_links_to_targets(tx)
                for statement in statements:
                    tx.execute(statement)
                self._backfill_source_selectors(tx)
                self._ensure_trigram_indexes(tx)
                tx.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (%s, %s) "
                    "ON CONFLICT (version) DO NOTHING",
                    (_SCHEMA_VERSION, datetime.now(timezone.utc)),
                )
        except psycopg2.Error as exc:
            raise StoreError(
                f"postgres schema initialization failed: {self._redact(str(exc))}"
            ) from exc
        self._initialized = True

    def _ensure_trigram_indexes(self, tx: Any) -> bool:
        """Index the lexical pre-filter when pg_trgm is installed; never install it.

        MEM-PRETRIGRAM (ADR-039 amendment 2026-12-11). With the extension
        present, a GIN index on each pre-filter expression serves the
        ``LIKE ANY`` predicate. Without it, nothing is created and the search
        read stays bounded by its statement timeout (MEM-PG-PREFILTER).
        Creating the extension is the database owner's decision, so this
        method only looks for it.

        The build runs under a savepoint. A build the session
        ``statement_timeout`` cancels, or one that fails for any other reason,
        is rolled back to the savepoint and logged, and initialization goes on
        without the index; the pre-filter's results do not depend on it.
        Returns whether both indexes are in place.
        """

        from psycopg2 import sql

        psycopg2 = _driver()
        tx.execute(
            "SELECT n.nspname AS schema FROM pg_extension e "
            "JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'pg_trgm'"
        )
        row = tx.fetchone()
        if row is None:
            log.info("pg_trgm is not installed; the lexical pre-filter stays unindexed")
            return False
        opclass = sql.SQL("{}.gin_trgm_ops").format(sql.Identifier(row["schema"]))
        tx.execute("SAVEPOINT l9_trigram_indexes")
        try:
            for name, expression in _TRIGRAM_INDEXES:
                create_trigram_index = sql.SQL(
                    "CREATE INDEX IF NOT EXISTS {} ON memory_records USING gin (({}) {})"
                ).format(sql.Identifier(name), sql.SQL(expression), opclass)
                tx.execute(create_trigram_index)
            create_fold_index = sql.SQL(
                "CREATE INDEX IF NOT EXISTS {} ON memory_records (recorded_at) WHERE {}"
            ).format(sql.Identifier(_FOLD_INDEX), sql.SQL(_FOLD_ARM))
            tx.execute(create_fold_index)
            tx.execute("RELEASE SAVEPOINT l9_trigram_indexes")
        except psycopg2.Error as exc:
            tx.execute("ROLLBACK TO SAVEPOINT l9_trigram_indexes")
            log.warning(
                "trigram index build skipped; the lexical pre-filter stays unindexed: %s",
                self._redact(str(exc)),
            )
            return False
        return True

    def _backfill_source_selectors(self, tx: Any) -> None:
        """Schema 8 -> 9: derive selectors from existing structured metadata.

        Identical in meaning to the SQLite backfill: the lossless
        ``source_selectors_for_record`` mapping only, deterministic selector
        ids inserted with ``ON CONFLICT DO NOTHING``, skipped once schema 9 is
        recorded. A transaction-scoped advisory lock serializes concurrent
        initializers (ADR-095).
        """

        self._wait_for_startup_lock(
            tx, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("schema-9-backfill",)
        )
        tx.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (_SCHEMA_VERSION,))
        if tx.fetchone() is not None:
            return
        now = datetime.now(timezone.utc)
        tx.execute(
            "SELECT record_json FROM memory_records WHERE state NOT IN (%s, %s)",
            (MemoryState.DELETED.value, MemoryState.DELETION_PENDING.value),
        )
        for row in tx.fetchall():
            record = self._row_to_record(row)
            active = record.state is MemoryState.ACTIVE
            for selector in source_selectors_for_record(record):
                self._insert_selector(
                    tx,
                    selector.model_copy(
                        update={"active": active, "deactivated_at": None if active else now}
                    ),
                )

    @staticmethod
    def _insert_selector(tx: Any, selector: SourceSelectorRecord) -> None:
        tx.execute(
            """
            INSERT INTO memory_source_selectors(
                selector_id, record_id, repository, selector_type, selector_value,
                active, created_at, deactivated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (selector_id) DO NOTHING
            """,
            (
                selector.selector_id,
                str(selector.record_id),
                selector.repository,
                selector.selector_type,
                selector.selector_value,
                selector.active,
                selector.created_at,
                selector.deactivated_at,
            ),
        )

    @staticmethod
    def _recorded_schema_version(tx: Any) -> int | None:
        """Highest schema version the ledger records, or None on an empty schema."""

        tx.execute("SELECT to_regclass('schema_migrations') IS NOT NULL AS present")
        if not tx.fetchone()["present"]:
            return None
        tx.execute("SELECT max(version) AS version FROM schema_migrations")
        row = tx.fetchone()
        return None if row is None or row["version"] is None else int(row["version"])

    @classmethod
    def _refuse_newer_schema(cls, tx: Any) -> None:
        """Fail closed before any DDL when a newer release owns this schema (F03).

        Read inside the initialization transaction, under the schema advisory
        lock, so the check and the DDL it guards see one ledger. An older
        release must never reshape, backfill, or write into tables a newer one
        migrated: their meaning is not something this code can know.
        """

        recorded = cls._recorded_schema_version(tx)
        if recorded is not None and recorded > _SCHEMA_VERSION:
            raise StoreError(
                f"postgres store schema version {recorded} is newer than this release "
                f"supports ({_SCHEMA_VERSION}); refusing to initialize"
            )

    @staticmethod
    def _migrate_phase_locks_to_tenants(tx: Any) -> None:
        """Schema < 7: drop the legacy phase-lock table keyed without a tenant.

        Schema 7 keyed locks by ``(tenant_id, namespace, task_signature)``;
        earlier tables lack ``tenant_id`` and ``CREATE TABLE IF NOT EXISTS``
        would keep them, so every later lock insert would fail. Identical in
        meaning to the SQLite migration: outstanding legacy locks are
        invalidated rather than assigned an invented tenant owner. A phase
        lock is a short-lived precondition, never canonical memory.
        """

        tx.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'phase_locks'"
        )
        columns = {str(row["column_name"]) for row in tx.fetchall()}
        if columns and "tenant_id" not in columns:
            tx.execute("DROP TABLE phase_locks")

    @staticmethod
    def _projection_link_columns(tx: Any) -> set[str]:
        tx.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'projection_links'"
        )
        return {str(row["column_name"]) for row in tx.fetchall()}

    @classmethod
    def _migrate_projection_links_to_targets(cls, tx: Any) -> None:
        """Rekey schema-7 links from projection name to target identity.

        Identical in meaning to the SQLite migration: every existing row keeps
        its locator and link JSON, gains the projection name it was keyed by as
        its target identity, and the primary key becomes
        ``(record_id, target_identity)``. The table is locked and re-inspected
        first so concurrent initializers cannot both migrate (ADR-084).
        """

        columns = cls._projection_link_columns(tx)
        if not columns or "target_identity" in columns:
            return
        from psycopg2 import sql

        tx.execute("LOCK TABLE projection_links IN ACCESS EXCLUSIVE MODE")
        if "target_identity" in cls._projection_link_columns(tx):
            return
        tx.execute("SELECT COUNT(*) AS count FROM projection_links")
        original = int(tx.fetchone()["count"])
        tx.execute("ALTER TABLE projection_links ADD COLUMN target_identity TEXT")
        tx.execute("ALTER TABLE projection_links ADD COLUMN provider_type TEXT")
        tx.execute(
            "UPDATE projection_links SET target_identity = projection_name, provider_type = %s",
            (LEGACY_PROVIDER_TYPE,),
        )
        tx.execute("ALTER TABLE projection_links ALTER COLUMN target_identity SET NOT NULL")
        tx.execute("ALTER TABLE projection_links ALTER COLUMN provider_type SET NOT NULL")
        tx.execute(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'projection_links'::regclass AND contype = 'p'"
        )
        primary = tx.fetchone()
        if primary is not None:
            # The constraint name is read from pg_constraint and composed only as a
            # quoted psycopg2 Identifier; it is never spliced in as raw text.
            drop_primary = sql.SQL("ALTER TABLE projection_links DROP CONSTRAINT {}").format(
                sql.Identifier(str(primary["conname"]))
            )
            tx.execute(drop_primary)
        tx.execute("ALTER TABLE projection_links ADD PRIMARY KEY (record_id, target_identity)")
        tx.execute(
            "SELECT COUNT(*) AS count FROM projection_links "
            "WHERE target_identity = projection_name AND provider_type = %s",
            (LEGACY_PROVIDER_TYPE,),
        )
        migrated = int(tx.fetchone()["count"])
        if migrated != original:
            raise StoreError(
                f"projection link migration rekeyed {migrated} of {original} links; aborted"
            )

    def close(self) -> None:
        """Close every connection this store opened, on whichever thread.

        A thread that uses the store afterwards finds its slot closed and
        reconnects, exactly as after a server-side disconnect.
        """

        with self._connections_lock:
            connections, self._connections = self._connections, []
        errors: list[BaseException] = []
        for connection in connections:
            if connection.closed:
                continue
            try:
                connection.close()
            except Exception as exc:  # noqa: BLE001 - close the rest first
                errors.append(exc)
        self._local.connection = None
        self._initialized = False
        if errors:
            raise StoreError(
                f"postgres store close failed for {len(errors)} connection(s): "
                f"{self._redact(str(errors[0]))}"
            )

    def health(self) -> dict[str, Any]:
        try:
            with self._cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM memory_records")
                row = cursor.fetchone()
            return {
                "name": self.name,
                "healthy": self._initialized,
                "records": int(row["count"]) if row else 0,
                "schema_version": _SCHEMA_VERSION,
            }
        except StoreError as exc:
            # The probe answer carries a stable reason code, never the
            # exception text; the detail goes to the log, redacted (U-011).
            log.warning("canonical store health probe failed: %s", self._redact(str(exc)))
            return {"name": self.name, "healthy": False, "reason": STORE_UNAVAILABLE}

    # -- serialization --------------------------------------------------------

    @staticmethod
    def _record_values(record: MemoryRecord) -> tuple[Any, ...]:
        payload = record.model_dump(mode="json")
        return (
            str(record.record_id),
            record.schema_version,
            record.tenant_id,
            record.namespace,
            record.memory_class.value,
            record.content,
            _json(record.assertion.model_dump(mode="json")) if record.assertion else None,
            record.temporal.valid_from,
            record.temporal.valid_to,
            record.temporal.recorded_at,
            record.temporal.source_observed_at,
            record.temporal.superseded_at,
            _json(record.provenance.model_dump(mode="json")),
            _json([item.model_dump(mode="json") for item in record.evidence]),
            _json(record.confidence.model_dump(mode="json")),
            record.confidence.score,
            record.state.value,
            _json(record.tags),
            _json(record.metadata),
            record.normalized_digest,
            record.original_digest,
            record.idempotency_key,
            _json([str(item) for item in record.supersedes]),
            _json([str(item) for item in record.references]),
            _json([str(item) for item in record.conflicts_with]),
            record.created_by,
            record.created_at,
            _json(payload),
        )

    @staticmethod
    def _row_to_record(row: Any) -> MemoryRecord:
        return schema_registry.read_record(json.loads(str(row["record_json"])))

    @staticmethod
    def _decode_rows(rows: list[Any]) -> tuple[list[MemoryRecord], tuple[RefusedRow, ...]]:
        """Decode rows one at a time; a refused row is reported, not fatal (MEM-I8b).

        ``SchemaRegistry.read_record`` refuses a row it cannot upcast or
        validate (``UnsupportedSchemaVersion``, or a validation error). That
        row is returned as a ``RefusedRow`` so the rest of the namespace still
        reads; any other failure still propagates.
        """

        records: list[MemoryRecord] = []
        refused: list[RefusedRow] = []
        for row in rows:
            try:
                records.append(PostgresRecordStore._row_to_record(row))
            except (UnsupportedSchemaVersion, ValidationError):
                refused.append(RefusedRow.of(row["record_id"], str(row["record_json"])))
        return records, tuple(refused)

    def _require_phase_lock_snapshot(self, tx: Any, expected: PhaseLockPrecondition) -> None:
        """Serialize on the namespace, then re-verify the snapshot in-transaction.

        A plain ``SELECT ... FOR UPDATE`` would lock only the rows that already
        exist, so a concurrent governed write inserting a *new* record would not
        be excluded. The transaction-scoped advisory lock serializes governed
        writers on the namespace itself and is released on commit or rollback.
        The re-read then also catches non-governed writers, which never take the
        advisory lock but do change the digest.
        """

        tx.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"{expected.tenant_id}/{expected.namespace}",),
        )
        tx.execute(
            _PHASE_LOCK_SNAPSHOT_SQL,
            (expected.tenant_id, expected.namespace, MemoryState.ACTIVE.value),
        )
        # The same representation the service digests (MEM-I8b): decoded
        # records plus each refused row's stored-JSON digest.
        records, refused = self._decode_rows(tx.fetchall())
        current = snapshot_digest(records, refused)
        if current != expected.expected_snapshot_digest:
            raise PhaseLockSnapshotConflict(
                "namespace changed after phase-lock verification: "
                f"expected={expected.expected_snapshot_digest} current={current}"
            )

    def _insert_record(self, tx: Any, record: MemoryRecord) -> None:
        tx.execute(
            """
            INSERT INTO memory_records (
                record_id, schema_version, tenant_id, namespace, memory_class, content,
                assertion_json, valid_from, valid_to, recorded_at, source_observed_at,
                superseded_at, provenance_json, evidence_json, confidence_json,
                confidence_score, state, tags_json, metadata_json, normalized_digest,
                original_digest, idempotency_key, supersedes_json, references_json,
                conflicts_with_json, created_by, created_at, record_json
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            self._record_values(record),
        )

    @staticmethod
    def _insert_operation_receipt(
        tx: Any,
        *,
        receipt_id: UUID,
        kind: str,
        aggregate_id: str | None,
        status: str,
        created_at: datetime,
        payload: dict[str, Any],
    ) -> None:
        tx.execute(
            """
            INSERT INTO operation_receipts(receipt_id, kind, aggregate_id, status, created_at, receipt_json)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                str(receipt_id),
                kind,
                aggregate_id,
                status,
                created_at,
                _json(payload),
            ),
        )

    def _insert_status_event(self, tx: Any, event: MemoryStatusEvent) -> None:
        tx.execute(
            "SELECT record_json FROM memory_records WHERE record_id = %s FOR UPDATE",
            (str(event.record_id),),
        )
        row = tx.fetchone()
        if row is None:
            raise StoreError(f"status transition target not found: {event.record_id}")
        record_payload = json.loads(str(row["record_json"]))
        current_state = MemoryState(str(record_payload["state"]))
        if event.previous_state is not None and current_state is not event.previous_state:
            raise StoreError(
                f"status transition expected {event.previous_state.value} "
                f"but found {current_state.value}: {event.record_id}"
            )
        record_payload["state"] = event.new_state.value
        superseded_at: datetime | None = None
        if event.new_state is MemoryState.SUPERSEDED:
            record_payload.setdefault("temporal", {})["superseded_at"] = (
                event.occurred_at.isoformat()
            )
            superseded_at = event.occurred_at
        else:
            existing = record_payload.get("temporal", {}).get("superseded_at")
            superseded_at = _parse_timestamp(existing) if existing else None
        tx.execute(
            """
            UPDATE memory_records
            SET state = %s, superseded_at = %s, record_json = %s
            WHERE record_id = %s
            """,
            (
                event.new_state.value,
                superseded_at,
                _json(record_payload),
                str(event.record_id),
            ),
        )
        tx.execute(
            """
            INSERT INTO memory_status_events(
                event_id, record_id, previous_state, new_state, reason, actor,
                occurred_at, receipt_id, event_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(event.event_id),
                str(event.record_id),
                event.previous_state.value if event.previous_state else None,
                event.new_state.value,
                event.reason,
                event.actor,
                event.occurred_at,
                str(event.receipt_id) if event.receipt_id else None,
                _json(event.model_dump(mode="json")),
            ),
        )

    @staticmethod
    def _insert_outbox(tx: Any, event: OutboxEvent) -> None:
        tx.execute(
            """
            INSERT INTO outbox_events(
                event_id, event_type, aggregate_id, namespace, status, attempts,
                next_attempt_at, last_error, created_at, delivered_at,
                lease_id, lease_owner, lease_expires_at, event_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(event.event_id),
                event.event_type,
                str(event.aggregate_id),
                event.namespace,
                event.status.value,
                event.attempts,
                event.next_attempt_at,
                event.last_error,
                event.created_at,
                event.delivered_at,
                str(event.lease_id) if event.lease_id else None,
                event.lease_owner,
                event.lease_expires_at,
                _json(event.model_dump(mode="json")),
            ),
        )

    # -- canonical writes -----------------------------------------------------

    def commit_write(
        self,
        capability: ServiceWriteCapability,
        record: MemoryRecord | None,
        receipt: WriteReceipt,
        *,
        outbox_events: tuple[OutboxEvent, ...] = (),
        status_events: tuple[MemoryStatusEvent, ...] = (),
        expected_phase_lock: PhaseLockPrecondition | None = None,
    ) -> None:
        require_service_write_capability(capability)
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                if expected_phase_lock is not None:
                    self._require_phase_lock_snapshot(tx, expected_phase_lock)
                if record is not None:
                    self._insert_record(tx, record)
                    # Structured selectors commit with the record (ADR-095).
                    for selector in source_selectors_for_record(record):
                        self._insert_selector(tx, selector)
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="write",
                    aggregate_id=str(receipt.record_id) if receipt.record_id else None,
                    status=receipt.status.value,
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for status_event in status_events:
                    self._insert_status_event(tx, status_event)
                for outbox_event in outbox_events:
                    self._insert_outbox(tx, outbox_event)
        except psycopg2.IntegrityError as exc:
            if "idempotency_key" in str(exc):
                raise IdempotencyConflict(
                    "operation identity already committed by a concurrent write: "
                    f"{record.idempotency_key if record else '?'}"
                ) from exc
            raise StoreError(f"atomic memory write violated store constraints: {exc}") from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic memory write failed: {exc}") from exc

    # -- reads ----------------------------------------------------------------

    def get_record(self, record_id: UUID) -> MemoryRecord | None:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT record_json FROM memory_records WHERE record_id = %s",
                (str(record_id),),
            )
            row = cursor.fetchone()
        return self._row_to_record(row) if row else None

    def get_record_for_tenant(self, tenant_id: str, record_id: UUID) -> MemoryRecord | None:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT record_json FROM memory_records WHERE record_id = %s AND tenant_id = %s",
                (str(record_id), tenant_id),
            )
            row = cursor.fetchone()
        return self._row_to_record(row) if row else None

    def get_record_states_as_of(
        self,
        tenant_id: str,
        record_ids: tuple[UUID, ...],
        at: datetime,
    ) -> dict[UUID, MemoryState]:
        require_reference_lookup(record_ids, REFERENCE_LOOKUP_LIMIT)
        if not record_ids:
            return {}
        with self._cursor() as cursor:
            cursor.execute(
                _RECORD_STATES_AS_OF_SQL,
                (at, at, tenant_id, tuple(str(item) for item in record_ids), at),
            )
            rows = cursor.fetchall()
        return {UUID(str(row["record_id"])): MemoryState(row["state_then"]) for row in rows}

    def list_referencing_records(
        self,
        tenant_id: str,
        namespace: str,
        record_ids: tuple[UUID, ...],
        *,
        limit: int = REFERENCE_LOOKUP_LIMIT,
    ) -> list[MemoryRecord]:
        require_reference_lookup(record_ids, limit)
        if not record_ids:
            return []
        # Each id becomes a one-element JSON array; ``@> ANY`` over them is
        # answered from the GIN index ``idx_records_references``.
        probes = [_json([str(item)]) for item in record_ids]
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT record_json FROM memory_records
                WHERE tenant_id = %s AND namespace = %s
                  AND references_json::jsonb @> ANY (%s::jsonb[])
                ORDER BY recorded_at DESC, record_id DESC
                LIMIT %s
                """,
                (tenant_id, namespace, probes, limit),
            )
            rows = cursor.fetchall()
        return [self._row_to_record(row) for row in rows]

    def find_by_idempotency(
        self, tenant_id: str, namespace: str, idempotency_key: str
    ) -> MemoryRecord | None:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT record_json FROM memory_records
                WHERE tenant_id = %s AND namespace = %s AND idempotency_key = %s
                """,
                (tenant_id, namespace, idempotency_key),
            )
            row = cursor.fetchone()
        return self._row_to_record(row) if row else None

    def find_by_digest(
        self, tenant_id: str, namespace: str, normalized_digest: str
    ) -> MemoryRecord | None:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT record_json FROM memory_records
                WHERE tenant_id = %s AND namespace = %s AND normalized_digest = %s AND state = %s
                ORDER BY created_at, record_id
                LIMIT 1
                """,
                (tenant_id, namespace, normalized_digest, MemoryState.ACTIVE.value),
            )
            row = cursor.fetchone()
        return self._row_to_record(row) if row else None

    def search_records(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> list[MemoryRecord]:
        return list(self.search_record_window(tenant_id, request, namespaces).records)

    def search_record_window(
        self,
        tenant_id: str,
        request: MemorySearchRequest,
        namespaces: tuple[str, ...],
    ) -> SearchCandidateWindow:
        window = search_candidate_window(request.limit)
        if not namespaces:
            return SearchCandidateWindow(records=(), window=window, truncated=False)
        states = [MemoryState.ACTIVE.value]
        if request.admits_superseded:
            states.append(MemoryState.SUPERSEDED.value)
        if request.admits_archived:
            states.append(MemoryState.ARCHIVED.value)
        params: list[Any] = [
            tenant_id,
            tuple(namespaces),
            tuple(states),
            request.min_confidence,
            request.valid_at,
            request.valid_at,
            request.recorded_before or request.valid_at,
        ]
        # The statement is composed only from literal fragments. Nothing is
        # interpolated into SQL: values travel as bound parameters, in the same
        # order as the fragments that name them.
        selector_sql, selector_params = _compose_search(request)
        params.extend(selector_params)
        as_of_sql, as_of_params = _compose_as_of_state(request)
        params.extend(as_of_params)
        statement = _SEARCH_RECORDS_PREDICATES + selector_sql + as_of_sql + _SEARCH_RECORDS_ORDER
        # One row past the window proves whether the window was exhausted.
        params.append(window + 1)
        # The lexical pre-filter is served by no index, so this read scans the
        # namespace's selector-matched rows. Its own statement timeout bounds
        # it: a cancelled search raises StoreError, which the planner reports
        # in the receipt (stores_failed, strategies_failed), instead of the
        # caller waiting out the session timeout (MEM-PG-PREFILTER).
        with self._cursor(read_timeout_ms=self.search_statement_timeout_ms) as cursor:
            cursor.execute(statement, params)
            rows = cursor.fetchall()
        records, refused = self._decode_rows(rows[:window])
        return SearchCandidateWindow(
            records=tuple(records),
            window=window,
            truncated=len(rows) > window,
            refused=refused,
        )

    def list_records(
        self,
        tenant_id: str,
        namespace: str,
        *,
        states: tuple[MemoryState, ...] = (),
        limit: int | None = 1_000,
    ) -> list[MemoryRecord]:
        params: list[Any] = [tenant_id, namespace]
        if states:
            params.append(tuple(item.value for item in states))
            statement = (
                _LIST_RECORDS_BY_STATE_SQL
                if limit is not None
                else _LIST_RECORDS_BY_STATE_UNBOUNDED_SQL
            )
        else:
            statement = _LIST_RECORDS_SQL if limit is not None else _LIST_RECORDS_UNBOUNDED_SQL
        if limit is not None:
            params.append(limit)
        with self._cursor() as cursor:
            cursor.execute(statement, params)
            rows = cursor.fetchall()
        records, refused = self._decode_rows(rows)
        return RecordList(records, refused)

    def list_record_page(
        self,
        tenant_id: str,
        namespaces: tuple[str, ...],
        *,
        states: tuple[MemoryState, ...],
        selectors: ListSelectors = NO_LIST_SELECTORS,
        after: ListPosition | None = None,
        limit: int,
    ) -> RecordPage:
        if not namespaces or not states:
            return RecordPage(records=(), has_more=False)
        suffix, values = _compose_list(selectors)
        params: list[Any] = [
            tenant_id,
            tuple(namespaces),
            tuple(item.value for item in states),
            *values,
        ]
        statement = _LIST_PAGE_PREDICATES + suffix
        if after is not None:
            statement += _LIST_PAGE_AFTER
            params.extend([after.recorded_at, after.recorded_at, after.record_id])
        statement += _LIST_PAGE_ORDER
        params.append(limit + 1)
        with self._cursor() as cursor:
            cursor.execute(statement, params)
            rows = cursor.fetchall()
        page_rows = rows[:limit]
        records, refused = self._decode_rows(page_rows)
        return RecordPage(
            records=tuple(records),
            has_more=len(rows) > limit,
            refused=refused,
            scanned_position=(
                ListPosition.from_row(page_rows[-1]["recorded_at"], page_rows[-1]["record_id"])
                if page_rows
                else None
            ),
        )

    def list_expired(
        self,
        tenant_id: str,
        namespace: str,
        *,
        before: datetime,
    ) -> list[MemoryRecord]:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT record_json FROM memory_records
                WHERE tenant_id = %s AND namespace = %s AND state = %s
                  AND valid_to IS NOT NULL AND valid_to <= %s
                ORDER BY valid_to ASC
                """,
                (tenant_id, namespace, MemoryState.ACTIVE.value, before),
            )
            rows = cursor.fetchall()
        return [self._row_to_record(row) for row in rows]

    def transition_state(
        self, capability: ServiceWriteCapability, event: MemoryStatusEvent
    ) -> None:
        require_service_write_capability(capability)
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_status_event(tx, event)
        except psycopg2.Error as exc:
            raise StoreError(f"lifecycle transition failed: {exc}") from exc

    def find_source_selector_matches(
        self,
        tenant_id: str,
        *,
        repository: str | None,
        selector_type: str,
        selector_value: str,
    ) -> tuple[UUID, ...]:
        with self._cursor() as cursor:
            if repository is None:
                cursor.execute(
                    _SELECTOR_MATCH_SQL + _SELECTOR_MATCH_ORDER,
                    (selector_type, selector_value, tenant_id, MemoryState.ACTIVE.value),
                )
            else:
                cursor.execute(
                    _SELECTOR_MATCH_SQL + " AND s.repository = %s" + _SELECTOR_MATCH_ORDER,
                    (
                        selector_type,
                        selector_value,
                        tenant_id,
                        MemoryState.ACTIVE.value,
                        repository,
                    ),
                )
            rows = cursor.fetchall()
        return tuple(UUID(str(row["record_id"])) for row in rows)

    def list_source_selectors(self, record_id: UUID) -> list[SourceSelectorRecord]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT * FROM memory_source_selectors WHERE record_id = %s ORDER BY selector_id",
                (str(record_id),),
            )
            rows = cursor.fetchall()
        return [
            SourceSelectorRecord(
                selector_id=str(row["selector_id"]),
                record_id=UUID(str(row["record_id"])),
                repository=str(row["repository"]),
                selector_type=str(row["selector_type"]),
                selector_value=str(row["selector_value"]),
                active=bool(row["active"]),
                created_at=row["created_at"],
                deactivated_at=row["deactivated_at"],
            )
            for row in rows
        ]

    def get_source_invalidation(
        self, tenant_id: str, event_id: str
    ) -> SourceInvalidationEvent | None:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT event_json FROM source_invalidation_events "
                "WHERE tenant_id = %s AND event_id = %s",
                (tenant_id, event_id),
            )
            row = cursor.fetchone()
        return SourceInvalidationEvent.model_validate_json(str(row["event_json"])) if row else None

    def list_revalidation_requirements(self, record_id: UUID) -> list[RevalidationRequirement]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT requirement_json FROM revalidation_requirements "
                "WHERE record_id = %s ORDER BY created_at, requirement_id",
                (str(record_id),),
            )
            rows = cursor.fetchall()
        return [
            RevalidationRequirement.model_validate_json(str(row["requirement_json"]))
            for row in rows
        ]

    def commit_source_invalidation(
        self,
        capability: ServiceWriteCapability,
        event: SourceInvalidationEvent,
        *,
        lifecycle_receipts: tuple[LifecycleTransitionReceipt, ...],
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
        revalidation_requirements: tuple[RevalidationRequirement, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        transitioned = {
            item.record_id for receipt in lifecycle_receipts for item in receipt.transitions
        }
        if {item.record_id for item in status_events} != transitioned:
            raise StoreError("invalidation receipts and status events target different records")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                tx.execute(
                    """
                    INSERT INTO source_invalidation_events(
                        tenant_id, event_id, request_digest, event_type, repository,
                        matched, transitioned, created_at, event_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        event.tenant_id,
                        event.event_id,
                        event.request_digest,
                        event.event_type,
                        event.repository,
                        event.matched,
                        event.transitioned,
                        event.created_at,
                        _json(event.model_dump(mode="json")),
                    ),
                )
                for receipt in lifecycle_receipts:
                    self._insert_operation_receipt(
                        tx,
                        receipt_id=receipt.receipt_id,
                        kind="lifecycle",
                        aggregate_id=receipt.namespace,
                        status=receipt.status.value,
                        created_at=receipt.created_at,
                        payload=receipt.model_dump(mode="json"),
                    )
                for status_event in status_events:
                    self._insert_status_event(tx, status_event)
                for outbox_event in outbox_events:
                    self._insert_outbox(tx, outbox_event)
                for requirement in revalidation_requirements:
                    tx.execute(
                        """
                        INSERT INTO revalidation_requirements(
                            requirement_id, tenant_id, namespace, record_id,
                            invalidation_event_id, status, created_at, requirement_json
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            str(requirement.requirement_id),
                            requirement.tenant_id,
                            requirement.namespace,
                            str(requirement.record_id),
                            requirement.invalidation_event_id,
                            requirement.status,
                            requirement.created_at,
                            _json(requirement.model_dump(mode="json")),
                        ),
                    )
                for record_id in sorted(transitioned, key=str):
                    tx.execute(
                        "UPDATE memory_source_selectors SET active = FALSE, deactivated_at = %s "
                        "WHERE record_id = %s AND active",
                        (event.created_at, str(record_id)),
                    )
        except psycopg2.IntegrityError as exc:
            if "source_invalidation_events" in str(exc):
                raise IdempotencyConflict(
                    f"source invalidation already committed: {event.event_id}"
                ) from exc
            raise StoreError(
                f"atomic source invalidation violated store constraints: {exc}"
            ) from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic source invalidation failed: {exc}") from exc

    def commit_lifecycle(
        self,
        capability: ServiceWriteCapability,
        receipt: LifecycleTransitionReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        event_ids = {event.record_id for event in status_events}
        if event_ids != {item.record_id for item in receipt.transitions}:
            raise StoreError("lifecycle receipt and status events target different records")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="lifecycle",
                    aggregate_id=receipt.namespace,
                    status=receipt.status.value,
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for event in status_events:
                    self._insert_status_event(tx, event)
                for outbox_event in outbox_events:
                    self._insert_outbox(tx, outbox_event)
        except psycopg2.IntegrityError as exc:
            raise StoreError(
                f"atomic lifecycle transition violated store constraints: {exc}"
            ) from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic lifecycle transition failed: {exc}") from exc

    def commit_conflict_links(
        self,
        capability: ServiceWriteCapability,
        receipt: ConflictLinkReceipt,
    ) -> None:
        require_service_write_capability(capability)
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="conflict_link",
                    aggregate_id=receipt.namespace,
                    status=receipt.status.value,
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for link in receipt.links:
                    self._add_conflict_link(tx, link.left_record_id, link.right_record_id)
                    self._add_conflict_link(tx, link.right_record_id, link.left_record_id)
        except psycopg2.IntegrityError as exc:
            raise StoreError(f"atomic conflict link violated store constraints: {exc}") from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic conflict link failed: {exc}") from exc

    @staticmethod
    def _add_conflict_link(tx: Any, record_id: UUID, other_id: UUID) -> None:
        tx.execute(
            "SELECT record_json FROM memory_records WHERE record_id = %s FOR UPDATE",
            (str(record_id),),
        )
        row = tx.fetchone()
        if row is None:
            raise StoreError(f"conflict link target not found: {record_id}")
        payload = json.loads(str(row["record_json"]))
        links = [str(item) for item in payload.get("conflicts_with", [])]
        if str(other_id) in links:
            return
        links.append(str(other_id))
        payload["conflicts_with"] = links
        tx.execute(
            "UPDATE memory_records SET conflicts_with_json = %s, record_json = %s "
            "WHERE record_id = %s",
            (_json(links), _json(payload), str(record_id)),
        )

    # -- phase locks ----------------------------------------------------------

    def save_phase_lock(
        self, capability: ServiceWriteCapability, receipt: PhaseLockReceipt
    ) -> None:
        require_service_write_capability(capability)
        with self._transaction() as tx:
            tx.execute(
                """
                INSERT INTO phase_locks(lock_id, tenant_id, namespace, task_signature, granted, expires_at, created_at, receipt_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(tenant_id, namespace, task_signature) DO UPDATE SET
                    lock_id = excluded.lock_id,
                    granted = excluded.granted,
                    expires_at = excluded.expires_at,
                    created_at = excluded.created_at,
                    receipt_json = excluded.receipt_json
                """,
                (
                    str(receipt.lock_id),
                    receipt.tenant_id,
                    receipt.namespace,
                    receipt.task_signature,
                    receipt.granted,
                    receipt.expires_at,
                    receipt.created_at,
                    _json(receipt.model_dump(mode="json")),
                ),
            )

    def get_phase_lock(
        self, tenant_id: str, namespace: str, task_signature: str
    ) -> PhaseLockReceipt | None:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT receipt_json FROM phase_locks "
                "WHERE tenant_id = %s AND namespace = %s AND task_signature = %s",
                (tenant_id, namespace, task_signature),
            )
            row = cursor.fetchone()
        return PhaseLockReceipt.model_validate_json(str(row["receipt_json"])) if row else None

    # -- outbox ---------------------------------------------------------------

    def claim_outbox(
        self,
        *,
        limit: int,
        now: datetime,
        lease_seconds: int = 300,
        lease_owner: str = "outbox-worker",
    ) -> list[OutboxEvent]:
        expires_at = now + timedelta(seconds=lease_seconds)
        with self._transaction() as tx:
            # SKIP LOCKED makes two concurrent claim cycles disjoint: a row
            # another transaction is already claiming is passed over rather
            # than waited on, so no event can be owned twice. An aggregate
            # with an event PROCESSING under an unexpired lease is not
            # claimed at all, so a record's project and retire/erase events
            # never run on two workers at once (P-02).
            tx.execute(
                """
                SELECT e.event_id, e.aggregate_id, e.event_json FROM outbox_events AS e
                WHERE ((e.status IN (%s, %s) AND e.next_attempt_at <= %s)
                   OR (e.status = %s AND (e.lease_expires_at IS NULL OR e.lease_expires_at <= %s)))
                  AND NOT EXISTS (
                      SELECT 1 FROM outbox_events AS busy
                      WHERE busy.aggregate_id = e.aggregate_id
                        AND busy.status = %s
                        AND busy.lease_expires_at IS NOT NULL
                        AND busy.lease_expires_at > %s
                  )
                ORDER BY e.created_at ASC LIMIT %s
                FOR UPDATE OF e SKIP LOCKED
                """,
                (
                    OutboxStatus.PENDING.value,
                    OutboxStatus.RETRY.value,
                    now,
                    OutboxStatus.PROCESSING.value,
                    now,
                    OutboxStatus.PROCESSING.value,
                    now,
                    limit,
                ),
            )
            rows = tx.fetchall()
            events: list[OutboxEvent] = []
            mine: set[str] = set()
            for row in rows:
                aggregate = str(row["aggregate_id"])
                if aggregate not in mine:
                    # The NOT EXISTS above read a snapshot: a concurrent
                    # claimer may hold this aggregate in a transaction that
                    # has not committed. The transaction-scoped advisory lock
                    # serializes claimers per aggregate, and the re-check runs
                    # in a fresh READ COMMITTED snapshot, so it sees any claim
                    # committed before the lock was granted.
                    tx.execute(
                        "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0)) AS locked",
                        (f"l9-outbox-aggregate:{aggregate}",),
                    )
                    if not tx.fetchone()["locked"]:
                        continue
                    tx.execute(
                        """
                        SELECT 1 FROM outbox_events
                        WHERE aggregate_id = %s AND status = %s
                          AND lease_expires_at IS NOT NULL AND lease_expires_at > %s
                        LIMIT 1
                        """,
                        (aggregate, OutboxStatus.PROCESSING.value, now),
                    )
                    if tx.fetchone() is not None:
                        continue
                    mine.add(aggregate)
                event = OutboxEvent.model_validate_json(str(row["event_json"]))
                leased = event.model_copy(
                    update={
                        "status": OutboxStatus.PROCESSING,
                        "lease_id": uuid4(),
                        "lease_owner": lease_owner,
                        "lease_expires_at": expires_at,
                    }
                )
                tx.execute(
                    """
                    UPDATE outbox_events
                    SET status = %s, lease_id = %s, lease_owner = %s,
                        lease_expires_at = %s, event_json = %s
                    WHERE event_id = %s
                    """,
                    (
                        OutboxStatus.PROCESSING.value,
                        str(leased.lease_id),
                        lease_owner,
                        expires_at,
                        _json(leased.model_dump(mode="json")),
                        str(row["event_id"]),
                    ),
                )
                events.append(leased)
            return events

    def update_outbox(
        self,
        event_id: UUID,
        *,
        status: OutboxStatus,
        attempts: int,
        next_attempt_at: datetime,
        last_error: str | None,
        delivered_at: datetime | None = None,
        lease_id: UUID | None = None,
    ) -> None:
        with self._transaction() as tx:
            tx.execute(
                "SELECT event_json FROM outbox_events WHERE event_id = %s FOR UPDATE",
                (str(event_id),),
            )
            row = tx.fetchone()
            if row is None:
                raise StoreError(f"outbox event not found: {event_id}")
            event = OutboxEvent.model_validate_json(str(row["event_json"]))
            if lease_id is not None and event.lease_id != lease_id:
                raise StoreError(
                    f"outbox lease is no longer held for {event_id}; another worker owns this event"
                )
            updated = event.model_copy(
                update={
                    "status": status,
                    "attempts": attempts,
                    "next_attempt_at": next_attempt_at,
                    "last_error": last_error,
                    "delivered_at": delivered_at,
                    "lease_id": None,
                    "lease_owner": None,
                    "lease_expires_at": None,
                }
            )
            tx.execute(
                """
                UPDATE outbox_events
                SET status = %s, attempts = %s, next_attempt_at = %s, last_error = %s,
                    delivered_at = %s, lease_id = NULL, lease_owner = NULL,
                    lease_expires_at = NULL, event_json = %s
                WHERE event_id = %s
                """,
                (
                    status.value,
                    attempts,
                    next_attempt_at,
                    last_error,
                    delivered_at,
                    _json(updated.model_dump(mode="json")),
                    str(event_id),
                ),
            )

    def outbox_backlog(self) -> int:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS count FROM outbox_events WHERE status NOT IN (%s, %s)",
                (OutboxStatus.DELIVERED.value, OutboxStatus.DEAD.value),
            )
            row = cursor.fetchone()
        return int(row["count"]) if row else 0

    # -- projection links -----------------------------------------------------

    def save_projection_link(self, link: ProjectionLink) -> None:
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._upsert_projection_link(tx, link)
        except psycopg2.Error as exc:
            raise StoreError(f"projection link persistence failed: {exc}") from exc

    def _upsert_projection_link(self, tx: Any, link: ProjectionLink) -> None:
        tx.execute(
            """
            INSERT INTO projection_links (
                record_id, target_identity, projection_name, provider_type,
                namespace, locator, created_at, link_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(record_id, target_identity) DO UPDATE SET
                projection_name = excluded.projection_name,
                provider_type = excluded.provider_type,
                namespace = excluded.namespace,
                locator = excluded.locator,
                created_at = excluded.created_at,
                link_json = excluded.link_json
            """,
            (
                str(link.record_id),
                link.target_identity,
                link.projection_name,
                link.provider_type,
                link.namespace,
                link.locator,
                link.created_at,
                _json(link.model_dump(mode="json")),
            ),
        )

    def save_projection_link_if_active(
        self, link: ProjectionLink, *, expected_previous: ProjectionLink | None
    ) -> bool:
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                # Row lock: a concurrent deletion or lifecycle commit on this
                # record serializes with the link write (ADR-092).
                tx.execute(
                    "SELECT record_json FROM memory_records WHERE record_id = %s FOR UPDATE",
                    (str(link.record_id),),
                )
                row = tx.fetchone()
                if row is None:
                    return False
                record = schema_registry.read_record(json.loads(str(row["record_json"])))
                if record.state is not MemoryState.ACTIVE:
                    return False
                tx.execute(
                    "SELECT target_identity, provider_type, link_json FROM projection_links "
                    "WHERE record_id = %s AND target_identity = %s FOR UPDATE",
                    (str(link.record_id), link.target_identity),
                )
                current_row = tx.fetchone()
                current = self._row_to_link(current_row) if current_row else None
                if current != expected_previous:
                    raise ProjectionLinkConflict("projection link changed since it was read")
                self._upsert_projection_link(tx, link)
                return True
        except psycopg2.Error as exc:
            raise StoreError(f"projection link persistence failed: {exc}") from exc

    @staticmethod
    def _row_to_link(row: Any) -> ProjectionLink:
        # The columns are the durable key; the JSON of a migrated schema-7 row
        # predates target identity and is read under the key it is stored at.
        data = json.loads(str(row["link_json"]))
        data["target_identity"] = str(row["target_identity"])
        data["provider_type"] = str(row["provider_type"])
        return ProjectionLink.model_validate(data)

    def get_projection_link(
        self,
        record_id: UUID,
        target_identity: str,
    ) -> ProjectionLink | None:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT target_identity, provider_type, link_json FROM projection_links "
                "WHERE record_id = %s AND target_identity = %s",
                (str(record_id), target_identity),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_link(row)

    def list_projection_links(self, record_id: UUID) -> list[ProjectionLink]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT target_identity, provider_type, link_json FROM projection_links "
                "WHERE record_id = %s ORDER BY target_identity",
                (str(record_id),),
            )
            rows = cursor.fetchall()
        return [self._row_to_link(row) for row in rows]

    def list_projection_target_identities(self) -> tuple[str, ...]:
        with self._cursor() as cursor:
            cursor.execute("SELECT DISTINCT target_identity FROM projection_links")
            identities = {str(row["target_identity"]) for row in cursor.fetchall()}
            cursor.execute(
                "SELECT event_json FROM outbox_events WHERE status NOT IN (%s, %s)",
                (OutboxStatus.DELIVERED.value, OutboxStatus.DEAD.value),
            )
            rows = cursor.fetchall()
        for row in rows:
            event = OutboxEvent.model_validate_json(str(row["event_json"]))
            identity = event.payload.get("target_identity")
            if isinstance(identity, str) and identity.strip():
                identities.add(identity.strip())
        return tuple(sorted(identities))

    def delete_projection_link(self, record_id: UUID, target_identity: str) -> None:
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                tx.execute(
                    "DELETE FROM projection_links WHERE record_id = %s AND target_identity = %s",
                    (str(record_id), target_identity),
                )
        except psycopg2.Error as exc:
            raise StoreError(f"projection link deletion failed: {exc}") from exc

    def save_projection_retirement(self, receipt: ProjectionRetirementReceipt) -> None:
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="projection_retirement",
                    aggregate_id=str(receipt.record_id),
                    status=receipt.retirement_mode.value,
                    created_at=receipt.retired_at,
                    payload=receipt.model_dump(mode="json"),
                )
        except psycopg2.Error as exc:
            raise StoreError(f"projection retirement receipt failed: {exc}") from exc

    def list_unprojected_records(
        self,
        tenant_id: str,
        namespace: str,
        target_identity: str,
        *,
        limit: int = 1_000,
        exclude_tags: tuple[str, ...] = (),
    ) -> list[MemoryRecord]:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT r.record_json FROM memory_records AS r
                LEFT JOIN projection_links AS l
                  ON l.record_id = r.record_id AND l.target_identity = %s
                WHERE r.tenant_id = %s AND r.namespace = %s AND r.state = %s
                  AND l.record_id IS NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements_text(r.tags_json::jsonb) AS held(tag)
                    WHERE held.tag = ANY(%s)
                  )
                ORDER BY r.recorded_at ASC LIMIT %s
                """,
                (
                    target_identity,
                    tenant_id,
                    namespace,
                    MemoryState.ACTIVE.value,
                    list(exclude_tags),
                    limit,
                ),
            )
            rows = cursor.fetchall()
        return [self._row_to_record(row) for row in rows]

    def commit_projection_rebuild(
        self,
        capability: ServiceWriteCapability,
        receipt: ProjectionRebuildReceipt,
        *,
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied rebuild receipt")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="projection_rebuild",
                    aggregate_id=receipt.namespace,
                    status="applied",
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for event in outbox_events:
                    self._insert_outbox(tx, event)
        except psycopg2.Error as exc:
            raise StoreError(f"projection rebuild failed: {exc}") from exc

    def commit_legacy_projection_release(
        self,
        capability: ServiceWriteCapability,
        receipt: LegacyProjectionReleaseReceipt,
        *,
        link_updates: tuple[ProjectionLink, ...] = (),
        link_removals: tuple[tuple[UUID, str], ...] = (),
        deletion_completions: tuple[tuple[UUID, UUID], ...] = (),
        expected_links: tuple[ProjectionLink, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied legacy projection release")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                for expected in expected_links:
                    tx.execute(
                        "SELECT target_identity, provider_type, link_json FROM projection_links "
                        "WHERE record_id = %s AND target_identity = %s FOR UPDATE",
                        (str(expected.record_id), expected.target_identity),
                    )
                    row = tx.fetchone()
                    current = self._row_to_link(row) if row else None
                    if current != expected:
                        raise StoreError("projection link changed since the release was planned")
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="legacy_projection_release",
                    aggregate_id=receipt.namespace,
                    status="applied",
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for link in link_updates:
                    tx.execute(
                        "UPDATE projection_links SET locator = %s, created_at = %s, link_json = %s "
                        "WHERE record_id = %s AND target_identity = %s",
                        (
                            link.locator,
                            link.created_at,
                            _json(link.model_dump(mode="json")),
                            str(link.record_id),
                            link.target_identity,
                        ),
                    )
                for record_id, target_identity in link_removals:
                    tx.execute(
                        "DELETE FROM projection_links WHERE record_id = %s AND target_identity = %s",
                        (str(record_id), target_identity),
                    )
                for record_id, receipt_id in deletion_completions:
                    self._complete_deletion_tx(
                        tx,
                        record_id,
                        receipt_id,
                        receipt.created_at,
                        f"memory.legacy-release:{receipt.actor}",
                    )
        except psycopg2.Error as exc:
            raise StoreError(f"legacy projection release failed: {exc}") from exc

    def commit_graph_cutover(
        self, capability: ServiceWriteCapability, receipt: GraphCutoverReceipt
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied graph cutover")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="graph_cutover",
                    aggregate_id=receipt.namespace,
                    status="applied",
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
        except psycopg2.Error as exc:
            raise StoreError(f"graph cutover record failed: {exc}") from exc

    def list_graph_cutovers(self, tenant_id: str, namespace: str) -> list[GraphCutoverReceipt]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT receipt_json FROM operation_receipts "
                "WHERE kind = 'graph_cutover' AND aggregate_id = %s "
                "ORDER BY created_at, receipt_id",
                (namespace,),
            )
            rows = cursor.fetchall()
        receipts = [
            GraphCutoverReceipt.model_validate_json(str(row["receipt_json"])) for row in rows
        ]
        # aggregate_id is the namespace; the tenant is part of the receipt.
        return [receipt for receipt in receipts if receipt.tenant_id == tenant_id]

    def list_legacy_projection_releases(
        self, namespace: str
    ) -> list[LegacyProjectionReleaseReceipt]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT receipt_json FROM operation_receipts "
                "WHERE kind = 'legacy_projection_release' AND aggregate_id = %s "
                "ORDER BY created_at, receipt_id",
                (namespace,),
            )
            rows = cursor.fetchall()
        return [
            LegacyProjectionReleaseReceipt.model_validate_json(str(row["receipt_json"]))
            for row in rows
        ]

    # -- maintenance ledger ---------------------------------------------------

    def save_maintenance_run(self, receipt: MaintenanceRunReceipt) -> None:
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                tx.execute(
                    """
                    INSERT INTO maintenance_runs(
                        run_id, tenant_id, namespace, status, applied, watermark,
                        started_at, completed_at, receipt_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(receipt.run_id),
                        receipt.tenant_id,
                        receipt.namespace,
                        receipt.status.value,
                        receipt.applied,
                        receipt.watermark,
                        receipt.started_at,
                        receipt.completed_at,
                        _json(receipt.model_dump(mode="json")),
                    ),
                )
                for action in receipt.actions:
                    if not action.applied:
                        continue
                    tx.execute(
                        """
                        INSERT INTO maintenance_actions(
                            action_digest, run_id, tenant_id, namespace, operation,
                            applied, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (tenant_id, namespace, action_digest) DO NOTHING
                        """,
                        (
                            action.action_digest,
                            str(receipt.run_id),
                            receipt.tenant_id,
                            receipt.namespace,
                            action.operation.value,
                            True,
                            receipt.started_at,
                        ),
                    )
        except psycopg2.Error as exc:
            raise StoreError(f"maintenance run persistence failed: {exc}") from exc

    def get_maintenance_watermark(self, tenant_id: str, namespace: str) -> datetime | None:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT MAX(watermark) AS watermark FROM maintenance_runs
                WHERE tenant_id = %s AND namespace = %s AND applied = TRUE
                """,
                (tenant_id, namespace),
            )
            row = cursor.fetchone()
        watermark = row["watermark"] if row else None
        return watermark if isinstance(watermark, datetime) else None

    def find_maintenance_action_digests(self, tenant_id: str, namespace: str) -> frozenset[str]:
        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT action_digest FROM maintenance_actions
                WHERE tenant_id = %s AND namespace = %s AND applied = TRUE
                """,
                (tenant_id, namespace),
            )
            rows = cursor.fetchall()
        return frozenset(str(row["action_digest"]) for row in rows)

    # -- statistics -----------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        with self._cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS count FROM memory_records")
            total = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) AS count FROM operation_receipts")
            receipts = cursor.fetchone()
            cursor.execute("SELECT state, COUNT(*) AS count FROM memory_records GROUP BY state")
            state_rows = cursor.fetchall()
            cursor.execute(
                "SELECT memory_class, COUNT(*) AS count FROM memory_records GROUP BY memory_class"
            )
            class_rows = cursor.fetchall()
        return {
            "records": int(total["count"]) if total else 0,
            "receipts": int(receipts["count"]) if receipts else 0,
            "outbox_backlog": self.outbox_backlog(),
            "by_state": {str(row["state"]): int(row["count"]) for row in state_rows},
            "by_class": {str(row["memory_class"]): int(row["count"]) for row in class_rows},
        }

    # -- retention and privacy ------------------------------------------------

    def commit_archive(
        self,
        capability: ServiceWriteCapability,
        receipt: ArchiveReceipt,
        *,
        status_events: tuple[MemoryStatusEvent, ...],
        outbox_events: tuple[OutboxEvent, ...] = (),
    ) -> None:
        require_service_write_capability(capability)
        if not receipt.applied:
            raise StoreError("cannot persist a non-applied archive receipt")
        event_ids = {event.record_id for event in status_events}
        if event_ids != set(receipt.archived_record_ids):
            raise StoreError("archive receipt and status events target different records")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="archive",
                    aggregate_id=receipt.namespace,
                    status=receipt.status.value,
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for event in status_events:
                    self._insert_status_event(tx, event)
                for outbox_event in outbox_events:
                    self._insert_outbox(tx, outbox_event)
        except psycopg2.IntegrityError as exc:
            raise StoreError(f"atomic archive violated store constraints: {exc}") from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic archive failed: {exc}") from exc

    def commit_deletion(
        self,
        capability: ServiceWriteCapability,
        receipt: DeletionReceipt,
        redacted_record: MemoryRecord,
        *,
        outbox_event: OutboxEvent | None = None,
        outbox_events: tuple[OutboxEvent, ...] = (),
        status_event: MemoryStatusEvent,
    ) -> None:
        require_service_write_capability(capability)
        if redacted_record.record_id != receipt.record_id:
            raise StoreError("deletion receipt and redacted record target differ")
        if (
            status_event.record_id != receipt.record_id
            or status_event.new_state is not redacted_record.state
        ):
            raise StoreError("deletion status event does not describe the tombstone transition")
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                tx.execute(
                    "SELECT record_id FROM memory_records WHERE record_id = %s FOR UPDATE",
                    (str(receipt.record_id),),
                )
                if tx.fetchone() is None:
                    raise StoreError(f"deletion target not found: {receipt.record_id}")
                # The lifecycle event is verified against the pre-redaction
                # state; the redaction below then replaces the whole row.
                self._insert_status_event(tx, status_event)
                # Selectors are derived from the metadata the tombstone
                # redacts, so they go with it (ADR-095).
                tx.execute(
                    "DELETE FROM memory_source_selectors WHERE record_id = %s",
                    (str(receipt.record_id),),
                )
                tx.execute(
                    """
                    UPDATE memory_records SET
                        content = %s, assertion_json = %s, provenance_json = %s, evidence_json = %s,
                        confidence_json = %s, confidence_score = %s, state = %s, tags_json = %s,
                        metadata_json = %s, normalized_digest = %s, original_digest = %s,
                        supersedes_json = %s, references_json = %s, conflicts_with_json = %s,
                        record_json = %s
                    WHERE record_id = %s
                    """,
                    (
                        redacted_record.content,
                        None,
                        _json(redacted_record.provenance.model_dump(mode="json")),
                        _json([]),
                        _json(redacted_record.confidence.model_dump(mode="json")),
                        redacted_record.confidence.score,
                        redacted_record.state.value,
                        _json(redacted_record.tags),
                        _json(redacted_record.metadata),
                        redacted_record.normalized_digest,
                        redacted_record.original_digest,
                        _json([str(item) for item in redacted_record.supersedes]),
                        _json([str(item) for item in redacted_record.references]),
                        _json([str(item) for item in redacted_record.conflicts_with]),
                        _json(redacted_record.model_dump(mode="json")),
                        str(receipt.record_id),
                    ),
                )
                self._insert_operation_receipt(
                    tx,
                    receipt_id=receipt.receipt_id,
                    kind="deletion",
                    aggregate_id=str(receipt.record_id),
                    status=receipt.status.value,
                    created_at=receipt.created_at,
                    payload=receipt.model_dump(mode="json"),
                )
                for event in (
                    *((outbox_event,) if outbox_event is not None else ()),
                    *outbox_events,
                ):
                    self._insert_outbox(tx, event)
        except psycopg2.IntegrityError as exc:
            raise StoreError(f"atomic deletion request violated store constraints: {exc}") from exc
        except psycopg2.Error as exc:
            raise StoreError(f"atomic deletion request failed: {exc}") from exc

    def complete_deletion(
        self,
        capability: ServiceWriteCapability,
        record_id: UUID,
        receipt_id: UUID,
        *,
        completed_at: datetime,
        actor: str = "memory.outbox-worker",
    ) -> None:
        require_service_write_capability(capability)
        psycopg2 = _driver()
        try:
            with self._transaction() as tx:
                self._complete_deletion_tx(tx, record_id, receipt_id, completed_at, actor)
        except psycopg2.Error as exc:
            raise StoreError(f"deletion completion failed: {exc}") from exc

    def _complete_deletion_tx(
        self,
        tx: Any,
        record_id: UUID,
        receipt_id: UUID,
        completed_at: datetime,
        actor: str,
    ) -> None:
        """Mark one verified deletion complete inside the caller's transaction."""

        tx.execute(
            "SELECT record_json FROM memory_records WHERE record_id = %s FOR UPDATE",
            (str(record_id),),
        )
        record_row = tx.fetchone()
        tx.execute(
            "SELECT receipt_json FROM operation_receipts "
            "WHERE receipt_id = %s AND kind = 'deletion' FOR UPDATE",
            (str(receipt_id),),
        )
        receipt_row = tx.fetchone()
        if record_row is None or receipt_row is None:
            raise StoreError("deletion record or receipt not found")
        # Verified deletion completes only once no target holds a copy
        # (ADR-084), including a withdrawn link still carrying legacy copies.
        tx.execute(
            "SELECT COUNT(*) AS count FROM projection_links WHERE record_id = %s",
            (str(record_id),),
        )
        remaining = int(tx.fetchone()["count"])
        if remaining:
            raise StoreError(
                f"deletion of {record_id} cannot complete while {remaining} "
                "projection link(s) remain unerased"
            )
        record = schema_registry.read_record(json.loads(str(record_row["record_json"])))
        receipt = DeletionReceipt.model_validate_json(str(receipt_row["receipt_json"]))
        updated_receipt = receipt.model_copy(
            update={
                "status": DeletionStatus.COMPLETE,
                "completed_at": completed_at,
            }
        )
        if record.state is not MemoryState.DELETED:
            self._insert_status_event(
                tx,
                MemoryStatusEvent(
                    record_id=record_id,
                    previous_state=record.state,
                    new_state=MemoryState.DELETED,
                    reason="projection erasure confirmed; verified deletion complete",
                    actor=actor,
                    occurred_at=completed_at,
                    receipt_id=receipt_id,
                ),
            )
        tx.execute(
            "UPDATE operation_receipts SET status = %s, receipt_json = %s WHERE receipt_id = %s",
            (
                DeletionStatus.COMPLETE.value,
                _json(updated_receipt.model_dump(mode="json")),
                str(receipt_id),
            ),
        )
