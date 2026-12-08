# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_event_time_witnesses.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.5
#   updated: 2026-12-08

"""Event time is never replaced by ingestion time (memory#282, MEM-I3).

Witnesses, offline, with Graphiti faked at the transport boundary: the real
``HttpMcpTransport.write`` builds the ``add_memory`` arguments and only
``call_tool`` is replaced. Every ingestion clock (service, outbox worker, and
the upcaster clock) is frozen to a time distinct from every event time, so a
substituted ingestion time would be visible as an unequal value.

(a) historical event, (b) out-of-order delivery, (c) replay, and (d) the
schema upcaster path, including the explicitly stated behaviour for a legacy
record that carries no event time at all.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest

from l9_graphite_memory.adapters import GraphitiProjection, InMemoryRecordStore
from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.contracts import MemoryPrincipal, MemoryWriteRequest, Provenance
from l9_graphite_memory.errors import ProjectionError, UnsupportedSchemaVersion
from l9_graphite_memory.schema import schema_registry, upcasters
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.outbox_worker import OutboxWorker
from l9_graphite_memory.transport import HttpMcpTransport

NAMESPACE = "repo-a"
TENANT = "tenant-a"
WRITER = MemoryPrincipal(
    principal_id="writer",
    tenant_id=TENANT,
    read_namespaces=(NAMESPACE,),
    write_namespaces=(NAMESPACE,),
)

#: The frozen ingestion clock. Every event time below is distinct from it.
INGESTION_NOW = datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc)
#: A historical event, years before ingestion.
HISTORICAL = datetime(2019, 3, 14, 15, 9, 26, tzinfo=timezone.utc)
OLDER = datetime(2018, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
NEWER = datetime(2024, 6, 7, 8, 9, 10, tzinfo=timezone.utc)


class FrozenClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta) -> None:
        self.current += delta


class WireGraphiti(HttpMcpTransport):
    """The real HTTP MCP transport with only ``call_tool`` faked.

    ``add_memory`` arguments are exactly what would go on the wire, so the
    recorded ``reference_time`` is the serialized value Graphiti would read.
    """

    def __init__(self) -> None:
        super().__init__(url="https://graphiti.example")
        self.add_memory_calls: list[dict[str, Any]] = []
        self.episodes: dict[str, dict[str, Any]] = {}
        self.fail_next_writes = 0

    def list_tools(self) -> list[str]:
        return ["add_memory", "get_episodes", "delete_episode", "search_memory_facts"]

    def health(self) -> dict[str, Any]:
        return {"healthy": True}

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = dict(arguments or {})
        if name == "add_memory":
            self.add_memory_calls.append(arguments)
            if self.fail_next_writes:
                self.fail_next_writes -= 1
                raise ProjectionError("graphiti unavailable (witness-injected)")
            uuid = str(uuid4())
            self.episodes[uuid] = {
                "uuid": uuid,
                "name": arguments["name"],
                "group_id": arguments["group_id"],
            }
            return {"episode_uuid": uuid}
        if name == "get_episodes":
            groups = set(arguments.get("group_ids", []))
            return {"episodes": [e for e in self.episodes.values() if e["group_id"] in groups]}
        if name == "delete_episode":
            self.episodes.pop(str(arguments["uuid"]), None)
            return {"message": "deleted"}
        if name == "search_memory_facts":
            return {"facts": []}
        raise KeyError(name)

    def reference_times_for(self, record_id: UUID) -> list[str | None]:
        name = f"memory:{record_id}"
        return [c.get("reference_time") for c in self.add_memory_calls if c["name"] == name]


class Stack:
    def __init__(self) -> None:
        self.store = InMemoryRecordStore()
        self.transport = WireGraphiti()
        self.clock = FrozenClock(INGESTION_NOW)
        self.projection = GraphitiProjection(self.transport)
        self.service = MemoryService(self.store, self.projection, clock=self.clock)
        self.service.initialize()
        self.worker = OutboxWorker(
            self.store,
            self.projection,
            MemorySettings(outbox_max_attempts=5),
            clock=self.clock,
            worker_id="mem-i3-witness",
            service=self.service,
        )

    def write(self, content: str, valid_from: datetime) -> UUID:
        receipt = self.service.write(
            WRITER,
            MemoryWriteRequest(
                namespace=NAMESPACE,
                content=content,
                provenance=Provenance(source="mem-i3-witness"),
                valid_from=valid_from,
            ),
        )
        assert receipt.record_id is not None
        return receipt.record_id


def _wire_time(value: str | None) -> datetime:
    assert value is not None, "add_memory carried no reference_time"
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None and parsed.utcoffset() is not None, value
    return parsed


# -- (a) historical event ---------------------------------------------------


def test_a_historical_event_reaches_add_memory_with_its_own_valid_from() -> None:
    stack = Stack()
    record_id = stack.write("the falcon migration was approved", HISTORICAL)
    stored = stack.store.get_record(record_id)
    assert stored is not None
    # The ingestion clock stamped transaction time; valid time is the event.
    assert stored.temporal.recorded_at == INGESTION_NOW
    assert stored.temporal.valid_from == HISTORICAL

    stack.worker.run_once()

    [sent] = stack.transport.reference_times_for(record_id)
    wire = _wire_time(sent)
    assert wire == HISTORICAL
    assert wire != INGESTION_NOW
    assert wire != stored.temporal.recorded_at


# -- (b) out-of-order delivery ----------------------------------------------


def test_b_records_delivered_newest_first_keep_their_own_reference_time() -> None:
    stack = Stack()
    newer_id = stack.write("the falcon cutover finished", NEWER)
    stack.clock.advance(timedelta(minutes=7))
    older_id = stack.write("the falcon plan was drafted", OLDER)

    stack.worker.run_once()

    names = [call["name"] for call in stack.transport.add_memory_calls]
    # Delivery order is newest event first, the reverse of event order.
    assert names.index(f"memory:{newer_id}") < names.index(f"memory:{older_id}")
    [newer_sent] = stack.transport.reference_times_for(newer_id)
    [older_sent] = stack.transport.reference_times_for(older_id)
    assert _wire_time(newer_sent) == NEWER
    assert _wire_time(older_sent) == OLDER
    for wire in (_wire_time(newer_sent), _wire_time(older_sent)):
        assert wire not in {INGESTION_NOW, stack.clock.now()}


# -- (c) replay -------------------------------------------------------------


def test_c_redelivery_after_a_failed_attempt_carries_the_original_reference_time() -> None:
    stack = Stack()
    stack.transport.fail_next_writes = 1
    record_id = stack.write("the falcon rollback was rehearsed", HISTORICAL)

    stack.worker.run_once()  # first attempt fails at the provider
    stack.clock.advance(timedelta(days=3))
    replay_clock = stack.clock.now()
    for _ in range(3):  # retry once its backoff has elapsed
        stack.worker.run_once()
        stack.clock.advance(timedelta(hours=1))

    sent = stack.transport.reference_times_for(record_id)
    assert len(sent) >= 2, sent
    assert {_wire_time(value) for value in sent} == {HISTORICAL}
    assert replay_clock not in {_wire_time(value) for value in sent}


def test_c_reprojecting_a_stored_record_later_carries_the_original_reference_time() -> None:
    stack = Stack()
    record_id = stack.write("the falcon audit closed", HISTORICAL)
    stack.worker.run_once()

    stack.clock.advance(timedelta(days=400))
    stored = stack.store.get_record(record_id)
    assert stored is not None
    stack.projection.project(stored)

    sent = stack.transport.reference_times_for(record_id)
    assert len(sent) == 2
    assert [_wire_time(value) for value in sent] == [HISTORICAL, HISTORICAL]


# -- (d) the upcaster path --------------------------------------------------

#: The upcaster's own clock, frozen, distinct from every legacy event time.
UPCAST_NOW = "2026-12-08T09:45:00+00:00"


@pytest.fixture
def frozen_upcast_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    # MEM15 (ADR-029 amendment 2026-12-08): upcasters read no clock, so there
    # is nothing left to freeze. The value is kept as a sentinel that must
    # never appear in an upcast record.
    monkeypatch.setattr(upcasters, "_now_iso", lambda: UPCAST_NOW, raising=False)
    return datetime.fromisoformat(UPCAST_NOW)


@pytest.mark.parametrize("key", ["reference_time", "timestamp"])
def test_d_legacy_episode_event_time_becomes_valid_from(
    frozen_upcast_clock: datetime, key: str
) -> None:
    record = schema_registry.read_record(
        {
            "name": "legacy-episode",
            "episode_body": "a legacy lesson",
            "group_id": NAMESPACE,
            key: HISTORICAL.isoformat(),
        }
    )
    assert record.temporal.valid_from == HISTORICAL
    assert record.temporal.source_observed_at == HISTORICAL
    assert record.temporal.valid_from != frozen_upcast_clock


def test_d_legacy_v1_nested_event_time_becomes_valid_from(frozen_upcast_clock: datetime) -> None:
    """A v1 record carrying its event time in ``temporal`` keeps it."""

    record = schema_registry.read_record(
        {
            "content": "a legacy v1 fact",
            "namespace": NAMESPACE,
            "temporal": {
                "valid_from": HISTORICAL.isoformat(),
                "recorded_at": NEWER.isoformat(),
                "source_observed_at": HISTORICAL.isoformat(),
            },
        }
    )
    assert record.temporal.valid_from == HISTORICAL
    assert record.temporal.source_observed_at == HISTORICAL
    assert record.temporal.valid_from != frozen_upcast_clock


@pytest.mark.parametrize("key", ["valid_from", "reference_time", "timestamp"])
def test_d_legacy_v1_flat_event_time_is_refused_never_replaced(
    frozen_upcast_clock: datetime, key: str
) -> None:
    """A flat v1 event time is refused loudly; the upcast clock never stands in.

    ``v1_to_v2`` consumes no flat temporal key, so ``MemoryRecord`` (extra
    forbidden) refuses the record (ADR-035: missing paths fail loudly). The
    refusal is the witness: no record is produced with the upcast clock in
    place of the event time it carried.
    """

    # MEM15: a flat reference_time/timestamp is not a v1 field and the row has
    # no persisted timestamp, so it is now refused before validation.
    with pytest.raises((ValueError, UnsupportedSchemaVersion), match=f"{key}|no event time"):
        schema_registry.read_record(
            {"content": "a legacy v1 fact", "namespace": NAMESPACE, key: HISTORICAL.isoformat()}
        )


def test_d_naive_legacy_event_time_is_read_as_utc_not_replaced(
    frozen_upcast_clock: datetime,
) -> None:
    record = schema_registry.read_record(
        {"episode_body": "naive legacy", "reference_time": "2019-03-14T15:09:26"}
    )
    assert record.temporal.valid_from == HISTORICAL.replace(microsecond=0)


def test_d_upcast_event_time_reaches_add_memory_unchanged(frozen_upcast_clock: datetime) -> None:
    record = schema_registry.read_record(
        {
            "episode_body": "legacy to wire",
            "group_id": NAMESPACE,
            "timestamp": HISTORICAL.isoformat(),
        }
    )
    transport = WireGraphiti()
    GraphitiProjection(transport).project(record)
    [sent] = transport.reference_times_for(record.record_id)
    assert _wire_time(sent) == HISTORICAL


@pytest.mark.parametrize(
    "raw",
    [
        {"episode_body": "a legacy lesson with no time", "group_id": NAMESPACE},
        {"content": "a legacy v1 fact with no time", "namespace": NAMESPACE},
    ],
    ids=["episode", "v1"],
)
def test_d_legacy_record_with_no_event_time_takes_the_upcast_clock_explicitly(
    frozen_upcast_clock: datetime, raw: dict[str, Any]
) -> None:
    """Stated behaviour for a legacy record that carries no event time at all.

    There is nothing to substitute: the record asserts no event time. The
    upcaster then gives ``valid_from`` the upcast clock, the same write-time
    default ``TemporalCoordinates.valid_from`` applies to a new record with no
    stated time (``contracts/temporal.py``; ADR-075 amendment 2026-11-22). The
    raw legacy payload is retained and shows no time was asserted.
    """

    # MEM15 (ADR-029 amendment 2026-12-08) changed the stated behaviour: a
    # legacy row with no event time and no persisted timestamp is refused on
    # read, never given the read clock.
    with pytest.raises(UnsupportedSchemaVersion, match="no event time"):
        schema_registry.read_record(dict(raw))
    assert frozen_upcast_clock.isoformat() == UPCAST_NOW
