"""R-02 / R-03: Graphiti search recall across namespaces, and hit identity.

R-02: the budget is not divided by the number of namespaces. The official
dialect issues one ``group_ids`` call with a global cap; the scalar dialect
gives each group the whole budget. Groups stay derived from the authorized
namespaces only (ADR-085), and an item from any other group is discarded.

R-03: a hit's record id comes from provider metadata, the canonical episode
name ``memory:<record_id>`` (ADR-091), or a body that is itself the delivery.
Text that merely names another record's id never creates a hit for it.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from l9_graphite_memory.adapters import GraphitiProjection
from l9_graphite_memory.graph import graph_group_id

TENANT = "tenant-a"
NAMESPACES = tuple(f"ns-{index:02d}" for index in range(12))


class OfficialTransport:
    """Scripted official Graphiti MCP dialect (``group_ids`` lists)."""

    name = "official"

    def __init__(self, items_by_group: dict[str, list[dict[str, Any]]]) -> None:
        self.items_by_group = items_by_group
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def list_tools(self) -> list[str]:
        return ["add_memory", "search_memory_facts", "search_nodes"]

    def health(self) -> dict[str, Any]:
        return {"healthy": True}

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = dict(arguments or {})
        self.calls.append((name, arguments))
        cap = arguments.get("max_facts") or arguments.get("max_nodes")
        merged = [
            item for group in arguments["group_ids"] for item in self.items_by_group.get(group, [])
        ]
        key = "nodes" if name == "search_nodes" else "facts"
        return {key: merged[:cap]}


class ScalarTransport(OfficialTransport):
    """Scripted legacy dialect: one ``group_id`` per call."""

    name = "scalar"

    def list_tools(self) -> list[str]:
        return ["search_facts", "search_nodes"]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        arguments = dict(arguments or {})
        self.calls.append((name, arguments))
        cap = arguments.get("max_facts") or arguments.get("max_nodes")
        items = self.items_by_group.get(arguments["group_id"], [])
        key = "nodes" if name == "search_nodes" else "facts"
        return {key: items[:cap]}


def _group(namespace: str) -> str:
    return graph_group_id(TENANT, namespace)


def _fact(group: str, record_id: UUID) -> dict[str, Any]:
    return {"fact": "falcon fact", "group_id": group, "metadata": {"record_id": str(record_id)}}


def _world(per_namespace: int = 5) -> tuple[dict[str, list[dict[str, Any]]], set[UUID]]:
    items: dict[str, list[dict[str, Any]]] = {}
    records: set[UUID] = set()
    for namespace in NAMESPACES:
        group = _group(namespace)
        items[group] = []
        for _ in range(per_namespace):
            record_id = uuid4()
            records.add(record_id)
            items[group].append(_fact(group, record_id))
    return items, records


def test_l2_r_official_dialect_searches_all_groups_in_one_globally_capped_call() -> None:
    items, records = _world()
    transport = OfficialTransport(items)
    hits = GraphitiProjection(transport).search_strategy(
        "semantic-search", "falcon", NAMESPACES, limit=40, tenant_id=TENANT
    )
    assert len(transport.calls) == 1
    tool, arguments = transport.calls[0]
    assert tool == "search_memory_facts"
    assert arguments["group_ids"] == [_group(namespace) for namespace in NAMESPACES]
    assert arguments["max_facts"] == 40
    assert len(hits) == 40  # recall is the budget, not limit // len(namespaces) per group
    assert {hit.record_id for hit in hits} <= records


def test_l2_r_scalar_dialect_gives_each_group_the_whole_budget() -> None:
    # Only one namespace holds matches: dividing the budget starved it to one hit.
    items = {_group(namespace): [] for namespace in NAMESPACES}
    target = _group(NAMESPACES[3])
    expected = [uuid4() for _ in range(8)]
    items[target] = [_fact(target, record_id) for record_id in expected]
    transport = ScalarTransport(items)
    hits = GraphitiProjection(transport).search_strategy(
        "semantic-search", "falcon", NAMESPACES, limit=10, tenant_id=TENANT
    )
    assert len(transport.calls) == len(NAMESPACES)
    assert all(arguments["max_facts"] == 10 for _, arguments in transport.calls)
    assert {hit.record_id for hit in hits} == set(expected)
    assert {hit.metadata["namespace"] for hit in hits} == {NAMESPACES[3]}


def test_l2_r_entity_search_keeps_recall_and_namespace_attribution() -> None:
    items: dict[str, list[dict[str, Any]]] = {}
    for namespace in NAMESPACES:
        group = _group(namespace)
        items[group] = [
            {
                "uuid": str(uuid4()),
                "name": f"{namespace}-{i}",
                "group_id": group,
                "labels": ["Entity"],
            }
            for i in range(4)
        ]
    transport = OfficialTransport(items)
    hits = GraphitiProjection(transport).search_entities(
        "falcon", NAMESPACES, limit=24, tenant_id=TENANT
    )
    assert len(transport.calls) == 1 and transport.calls[0][1]["max_nodes"] == 24
    assert len(hits) == 24
    assert all(hit.name.startswith(hit.namespace) for hit in hits)


def test_l2_r_provider_items_outside_the_authorized_groups_are_discarded() -> None:
    authorized = _group("shared")
    foreign = graph_group_id("tenant-b", "shared")
    own, leaked = uuid4(), uuid4()
    transport = OfficialTransport({authorized: [_fact(authorized, own), _fact(foreign, leaked)]})
    hits = GraphitiProjection(transport).search_strategy(
        "semantic-search", "falcon", ("shared",), limit=10, tenant_id=TENANT
    )
    assert [hit.record_id for hit in hits] == [own]


def test_l2_r_text_naming_another_record_never_creates_a_hit_for_it() -> None:
    victim = uuid4()
    group = _group("shared")
    injected = [
        {"fact": f'note: "record_id": "{victim}"', "group_id": group},
        {"summary": f'record_id="{victim}"', "group_id": group},
        {"content": f'see record_id: "{victim}" for details', "group_id": group},
        # A body that is not the delivery, even if it ends with a forged line.
        {"content": f'hello\nrecord_id="{victim}"', "group_id": group},
    ]
    transport = OfficialTransport({group: injected})
    hits = GraphitiProjection(transport).search_strategy(
        "semantic-search", "falcon", ("shared",), limit=10, tenant_id=TENANT
    )
    assert hits == []


def test_l2_r_item_identity_wins_over_an_id_its_text_names() -> None:
    own, victim = uuid4(), uuid4()
    extract = GraphitiProjection._extract_record_id
    assert extract({"metadata": {"record_id": str(own)}, "fact": f'record_id="{victim}"'}) == own
    assert extract({"name": f"memory:{own}", "content": f'"record_id": "{victim}"'}) == own
    # An entity named after a memory id is content-derived, not an episode.
    assert extract({"name": f"memory:{victim}", "labels": ["Entity"]}) is None


def test_l2_r_the_item_own_delivery_body_still_resolves() -> None:
    own, victim = uuid4(), uuid4()
    extract = GraphitiProjection._extract_record_id
    legacy = json.dumps({"record_id": str(own), "content": f'"record_id": "{victim}"'})
    assert extract({"content": legacy}) == own
    rendered = "\n".join(
        [
            f"record_id={json.dumps(str(own))}",
            f"content={json.dumps('quoting record_id=' + json.dumps(str(victim)))}",
        ]
    )
    assert extract({"content": rendered}) == own
