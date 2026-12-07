# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/adapters/graphiti_projection.py
#   layer: adapter
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Map canonical memory records to Graphiti/Zep transport operations."""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID

from l9_graphite_memory.contracts import MemoryRecord, ProjectionLink, RetirementMode
from l9_graphite_memory.errors import ProjectionError
from l9_graphite_memory.graph import (
    GRAPH_SCOPE_SCHEME,
    graph_group_id,
    graph_scope_digest,
)
from l9_graphite_memory.ports import ProjectionEntityHit, ProjectionHit
from l9_graphite_memory.projections.render import RenderedProjection
from l9_graphite_memory.transport import MemoryTransport

# Episode-body fields that hold the delivery itself: the legacy JSON payload or
# the compiled rendering. A hit's record id is read from these only when the
# whole body parses as that delivery, never from a substring (R-03).
_EPISODE_BODY_FIELDS = ("content", "body")

# The official Graphiti MCP server's add_memory success reply (v0.30.2,
# mcp_server/src/graphiti_mcp_server.py:492-494):
#   SuccessResponse(message=f"Episode '{name}' queued for processing in group
#   '{effective_group_id}'")
# Acceptance matches this shape whole; a substring test for "queued" also
# accepted "Episode was not queued: ..." (F-001).
# Quote-free segments keep the match linear on provider-supplied text (no
# backtracking across quotes); episode names are ``memory:<uuid>`` and Graphiti
# group ids are restricted identifiers, so neither contains a quote.
_QUEUED_SUCCESS = re.compile(r"Episode '[^']+' queued for processing in group '[^']*'")

# Graphiti (v0.30.2) treats a caller-supplied episode uuid as "update the
# existing episode" and fails when none exists; the official MCP server queues
# that write and swallows the failure. Episodes are therefore created with a
# provider-issued uuid and located by their canonical name (ADR-091).
EPISODE_NAME_LOCATOR = "graphiti-episode-name"


def episode_name(record_id: UUID | str) -> str:
    """Canonical Graphiti episode name for a memory record."""

    return f"memory:{record_id}"


def episode_name_locator(group_id: str, record_id: UUID | str) -> str:
    """Locator naming a projected episode by provider group and canonical name."""

    return f"{EPISODE_NAME_LOCATOR}:{group_id}:{episode_name(record_id)}"


def parse_episode_name_locator(locator: str) -> tuple[str, str] | None:
    """Return ``(group_id, episode_name)`` for a name locator, else ``None``."""

    prefix = f"{EPISODE_NAME_LOCATOR}:"
    if not locator.startswith(prefix):
        return None
    group_id, separator, name = locator[len(prefix) :].partition(":")
    if not separator or not group_id or not name.startswith("memory:"):
        return None
    return group_id, name


def inventory_phantom_links(links: list[ProjectionLink]) -> dict[str, Any]:
    """Inventory name locators that still need provider confirmation.

    A name locator can be a legitimate queued write or a link installed from
    a failed tool result. This receipt does not delete anything and does not
    claim the provider copy is absent. Repair waits on provider confirmation
    and an operator grant.
    """

    candidates: list[dict[str, Any]] = []
    for link in links:
        if parse_episode_name_locator(link.locator) is None:
            continue
        candidates.append(
            {
                "record_id": str(link.record_id),
                "target_identity": link.target_identity,
                "locator": link.locator,
                "provider_confirmed": False,
            }
        )
    return {
        "action": "inventory_only",
        "provider_absence_proved": False,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


class EpisodePendingIngest(ProjectionError):
    """A name-located episode is not listed yet: removal is pending, not refused.

    Graphiti ingests ``add_memory`` asynchronously, so an accepted write may
    not be listed for a while. That is not a confirmed provider rejection and
    must not spend the retry budget that dead-letters one: the outbox worker
    keeps a removal carrying this classification in RETRY (``pending_ingest``)
    and the link, so the erasure set still names the copy (ADR-074 amendment
    2026-11-24). It never proves the copy absent.
    """

    pending_ingest = True


class GraphitiProjection:
    name = "graphiti"
    capabilities: tuple[str, ...] = ("graph-search", "semantic-search")
    # Graphiti exposes delete_episode and no deactivation primitive, so
    # retirement removes the projected episode and is undone by re-projection
    # rather than by reactivating in place (ADR-076).
    retirement_mode = RetirementMode.WITHDRAW
    # Provider group identity scheme (ADR-085). Persisted on each projection
    # link so a rebuild can find records projected under an older scheme.
    scope_scheme: str = GRAPH_SCOPE_SCHEME

    def __init__(self, transport: MemoryTransport, *, episode_lookup_limit: int = 1000) -> None:
        if episode_lookup_limit < 1:
            raise ValueError("episode_lookup_limit must be positive")
        self.transport = transport
        # Upper bound on episodes listed per group when resolving a name
        # locator; a miss fails closed rather than reporting a false removal.
        self.episode_lookup_limit = episode_lookup_limit

    def health(self) -> dict[str, Any]:
        result = self.transport.health()
        return {"name": self.name, "transport": self.transport.name, **result}

    @staticmethod
    def _projection_payload(record: MemoryRecord) -> dict[str, Any]:
        return {
            "record_id": str(record.record_id),
            "schema_version": record.schema_version,
            "namespace": record.namespace,
            # Scope binding is carried as a digest only; the raw tenant id is
            # never written into the provider graph (ADR-085).
            "scope_scheme": GRAPH_SCOPE_SCHEME,
            "scope_digest": graph_scope_digest(record.tenant_id, record.namespace),
            "memory_class": record.memory_class.value,
            "content": record.content,
            "assertion": record.assertion.model_dump(mode="json") if record.assertion else None,
            "valid_from": record.temporal.valid_from.isoformat(),
            "valid_to": record.temporal.valid_to.isoformat() if record.temporal.valid_to else None,
            "recorded_at": record.temporal.recorded_at.isoformat(),
            "confidence": record.confidence.score,
            "tags": list(record.tags),
            "source_digest": record.provenance.source_digest,
        }

    @classmethod
    def _extract_locator(cls, result: Any) -> str | None:
        if isinstance(result, dict):
            for key in ("locator", "episode_uuid", "episode_id", "uuid", "id"):
                value = result.get(key)
                if value is not None and str(value).strip():
                    return str(value).strip()
            for key in ("result", "data", "episode"):
                nested = cls._extract_locator(result.get(key))
                if nested:
                    return nested
        return None

    @classmethod
    def _carries_error(cls, result: Any) -> bool:
        """Whether a write reply, or any envelope a locator is read from, errs.

        ``isError`` is a boolean in MCP; anything present and not ``False``
        (``True``, ``"true"``, ``1``, ``None``) is refused rather than guessed
        at. An ``error`` key with a value is an error even when a locator sits
        beside it.
        """

        if not isinstance(result, dict):
            return False
        if "isError" in result and result["isError"] is not False:
            return True
        if result.get("error") is not None:
            return True
        return any(cls._carries_error(result.get(key)) for key in ("result", "data", "episode"))

    def _provider_accepted(self, result: dict[str, Any]) -> bool:
        """True only for a write the provider actually accepted.

        Acceptance is positive: a real locator, or the official queued-success
        message (``_QUEUED_SUCCESS``), which means ingestion is still pending.
        A negation such as "not queued", an error string, an error beside a
        locator, a non-boolean isError, or any other body is not (F-001).
        """

        if self._carries_error(result):
            return False
        if self._extract_locator(result):
            return True
        message = result.get("message")
        return isinstance(message, str) and _QUEUED_SUCCESS.fullmatch(message) is not None

    def _settle_write(self, record: MemoryRecord, result: Any, group_id: str) -> dict[str, Any]:
        if not isinstance(result, dict):
            result = {"result": result}
        if not self._provider_accepted(result):
            raise ProjectionError(f"projection write was not accepted: {result!r}")
        extracted = self._extract_locator(result)
        locator = extracted or episode_name_locator(group_id, record.record_id)
        return {
            **result,
            "locator": locator,
            "pending_ingest": extracted is None,
            "record_id": str(record.record_id),
            "scope_scheme": GRAPH_SCOPE_SCHEME,
        }

    def project(self, record: MemoryRecord) -> dict[str, Any]:
        """Legacy scalar delivery: the adapter's own JSON payload."""

        payload = self._projection_payload(record)
        group_id = graph_group_id(record.tenant_id, record.namespace)
        # No ``uuid`` argument: Graphiti would treat it as an update of an
        # existing episode (ADR-091). The canonical name carries the mapping.
        result = self.transport.write(
            json.dumps(payload, sort_keys=True),
            group_id,
            kind=record.memory_class.value,
            name=episode_name(record.record_id),
            source="json",
            source_description="l9-memory canonical outbox projection",
            reference_time=record.temporal.valid_from,
            metadata={
                "record_id": str(record.record_id),
                "schema_version": record.schema_version,
                "memory_class": record.memory_class.value,
            },
        )
        return self._settle_write(record, result, group_id)

    def project_rendered(
        self, record: MemoryRecord, rendered: RenderedProjection
    ) -> dict[str, Any]:
        """Manifest delivery: the compiled rendering, byte for byte.

        The episode body is ``rendered.normalized_text``, the deterministic
        text the render contract produced and ``content_digest`` identifies.
        The adapter adds nothing to it and reshapes nothing, so the provider
        holds exactly what the link's ``render_contract_digest`` attests
        (ADR-063, ADR-084). Placement is the scalar path's: the tenant-scoped
        group (ADR-085) and the canonical episode name with no ``uuid``
        argument, which Graphiti would treat as an update (ADR-091).
        """

        group_id = graph_group_id(record.tenant_id, record.namespace)
        result = self.transport.write(
            rendered.normalized_text,
            group_id,
            kind=record.memory_class.value,
            name=episode_name(record.record_id),
            source="text",
            source_description=f"l9-memory canonical projection {rendered.template}",
            reference_time=record.temporal.valid_from,
            metadata={
                "record_id": str(record.record_id),
                "schema_version": record.schema_version,
                "memory_class": record.memory_class.value,
                "render_template": rendered.template,
                "render_contract_digest": rendered.template_digest,
                "content_digest": rendered.content_digest,
            },
        )
        return {
            **self._settle_write(record, result, group_id),
            "render_contract_digest": rendered.template_digest,
            "content_digest": rendered.content_digest,
        }

    def retire(
        self,
        record_id: UUID,
        namespace: str,
        *,
        locator: str | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Withdraw a superseded or archived episode from the graph.

        Graphiti exposes no native "mark inactive" primitive, so withdrawing a
        projection means removing the projected episode with ``delete_episode``.
        That shared primitive is the only overlap with erasure: retirement
        leaves the canonical record whole, produces no deletion receipt and no
        tombstone, and the projection is rebuildable from canonical state at
        any time (ADR-074).
        """

        if not locator or not locator.strip():
            raise ProjectionError(
                f"projection locator missing for record {record_id} in namespace {namespace}"
            )
        result = self._delete_projected(locator, action="retirement")
        return {
            "retired": True,
            "erased": False,
            "record_id": str(record_id),
            "namespace": namespace,
            "locator": locator,
            "reason": reason,
            "provider_result": result,
        }

    def erase(
        self,
        record_id: UUID,
        namespace: str,
        *,
        locator: str | None = None,
    ) -> dict[str, Any]:
        if not locator or not locator.strip():
            raise ProjectionError(
                f"projection locator missing for record {record_id} in namespace {namespace}"
            )
        result = self._delete_projected(locator, action="erasure")
        return {
            "erased": True,
            "record_id": str(record_id),
            "namespace": namespace,
            "locator": locator,
            "provider_result": result,
        }

    def _resolve_episode_uuids(self, group_id: str, name: str, *, action: str) -> list[str]:
        """Resolve a name locator to the provider's episode uuids in one group."""

        if "get_episodes" not in set(self.transport.list_tools()):
            raise ProjectionError(
                f"transport {self.transport.name} does not expose get_episodes; "
                f"projection {action} cannot resolve episode {name}"
            )
        listing = self.transport.call_tool(
            "get_episodes",
            {"group_ids": [group_id], "max_episodes": self.episode_lookup_limit},
        )
        if isinstance(listing, dict) and listing.get("error"):
            raise ProjectionError(f"projection {action} lookup failed: {listing['error']}")
        episodes = listing.get("episodes") if isinstance(listing, dict) else listing
        if len(episodes or []) >= self.episode_lookup_limit:
            # A full listing may be truncated: a retried write can leave a
            # second episode with this name outside the window, so deleting
            # only the visible matches cannot prove the copy is gone. Fail
            # closed until the limit covers the group (ADR-091).
            raise ProjectionError(
                f"episode listing for {name} reached the {self.episode_lookup_limit}-episode "
                f"lookup limit and may be truncated; projection {action} cannot be verified; "
                "raise L9_MEMORY_GRAPHITI_EPISODE_LOOKUP_LIMIT"
            )
        matches = sorted(
            {
                str(item["uuid"])
                for item in episodes or []
                if isinstance(item, dict)
                and item.get("uuid")
                and item.get("name") == name
                and item.get("group_id", group_id) == group_id
            }
        )
        if not matches:
            # Not yet ingested (Graphiti ingests asynchronously), never
            # ingested, or outside the lookup window: none of these proves the
            # episode is absent, so the operation fails closed and is retried
            # as pending, never dead-lettered as a rejection. The listing was
            # complete (not truncated, checked above), so "not listed yet" is
            # the only reading left.
            raise EpisodePendingIngest(
                f"projected episode {name} not found in its graph scope within "
                f"{self.episode_lookup_limit} episodes; projection {action} cannot be verified"
            )
        return matches

    def confirmed_records(self, tenant_id: str, namespace: str) -> frozenset[UUID]:
        """Records whose episode the provider lists in this scope's group.

        Graphiti's ``add_memory`` queues ingestion and can drop a failed one
        later, so a projection link proves only that the write was accepted.
        A check that needs the copy to exist, such as cutover readiness,
        confirms it here (ADR-093). Bounded by ``episode_lookup_limit``: an
        episode outside the window or a failed listing leaves its record
        unconfirmed, which fails closed.
        """

        if "get_episodes" not in set(self.transport.list_tools()):
            raise ProjectionError(
                f"transport {self.transport.name} does not expose get_episodes; "
                "projected episodes cannot be confirmed"
            )
        group_id = graph_group_id(tenant_id, namespace)
        return frozenset(self._episode_records(group_id).values())

    def _episode_records(self, group_id: str) -> dict[str, UUID]:
        """Provider episode uuid -> record id for one group, from episode names.

        Best effort and bounded by ``episode_lookup_limit``: an episode outside
        the window or a failed listing contributes no hit. Hits are advisory;
        canonical rehydration decides what is served.
        """

        listing = self.transport.call_tool(
            "get_episodes",
            {"group_ids": [group_id], "max_episodes": self.episode_lookup_limit},
        )
        if isinstance(listing, dict) and listing.get("error"):
            return {}
        episodes = listing.get("episodes") if isinstance(listing, dict) else listing
        mapping: dict[str, UUID] = {}
        for item in episodes or []:
            if not isinstance(item, dict) or item.get("group_id", group_id) != group_id:
                continue
            name = str(item.get("name") or "")
            if not name.startswith("memory:") or not item.get("uuid"):
                continue
            try:
                mapping[str(item["uuid"])] = UUID(name.removeprefix("memory:"))
            except ValueError:
                continue
        return mapping

    def _delete_projected(self, locator: str, *, action: str) -> Any:
        tools = set(self.transport.list_tools())
        if "delete_episode" not in tools:
            raise ProjectionError(
                f"transport {self.transport.name} does not expose delete_episode; "
                f"projection {action} cannot complete"
            )
        parsed = parse_episode_name_locator(locator)
        episode_uuids = (
            self._resolve_episode_uuids(parsed[0], parsed[1], action=action)
            if parsed
            else [locator]
        )
        results: list[Any] = []
        for episode_uuid in episode_uuids:
            result = self.transport.call_tool("delete_episode", {"uuid": episode_uuid})
            if isinstance(result, dict) and result.get("error"):
                raise ProjectionError(f"projection {action} failed: {result['error']}")
            results.append(result)
        if not parsed:
            return results[0]
        return {"deleted_episode_uuids": episode_uuids, "results": results}

    @staticmethod
    def _extract_record_id(item: dict[str, Any]) -> UUID | None:
        """The canonical record id an item is evidence for, from its own identity.

        Identity comes, in order, from provider metadata (``record_id`` on the
        item or its ``metadata``), from the canonical episode name
        ``memory:<record_id>`` (ADR-091), or from the item's own episode body
        when that body parses whole as the delivery this adapter wrote: the
        legacy JSON payload or the compiled ``field=<json>`` rendering. A
        record id that merely appears in free text (a fact, a summary, or
        content quoting another record) names some other record, not this
        item, and never creates a hit for it (R-03).
        """

        metadata = item.get("metadata")
        containers: tuple[dict[str, Any], ...] = (
            item,
            metadata if isinstance(metadata, dict) else {},
        )
        for container in containers:
            value = container.get("record_id")
            if value:
                try:
                    return UUID(str(value))
                except ValueError:
                    pass
        name = item.get("name")
        labels = item.get("labels") or ()
        # Entity names are extracted from content, so only a non-entity item
        # (an episode) is identified by its canonical name.
        if isinstance(name, str) and name.startswith("memory:") and "Entity" not in labels:
            try:
                return UUID(name.removeprefix("memory:"))
            except ValueError:
                pass
        for field in _EPISODE_BODY_FIELDS:
            record_id = _delivered_record_id(item.get(field))
            if record_id is not None:
                return record_id
        return None

    @staticmethod
    def _result_items(result: Any, strategy: str) -> list[dict[str, Any]]:
        if isinstance(result, dict):
            key = "nodes" if strategy == "graph-search" else "facts"
            values = result.get(key) or result.get("results") or []
        else:
            values = result
        if not isinstance(values, list):
            return []
        return [item if isinstance(item, dict) else {"content": str(item)} for item in values]

    def search_strategy(
        self,
        strategy: str,
        query: str,
        namespaces: tuple[str, ...],
        *,
        limit: int,
        tenant_id: str,
    ) -> list[ProjectionHit]:
        if strategy not in self.capabilities:
            raise ProjectionError(f"unsupported projection strategy: {strategy}")
        tools = set(self.transport.list_tools())
        official_dialect = "search_memory_facts" in tools or "add_memory" in tools
        if strategy == "graph-search":
            tool = "search_nodes"
            limit_key = "max_nodes"
        else:
            tool = "search_memory_facts" if "search_memory_facts" in tools else "search_facts"
            limit_key = "max_facts"
        if tool not in tools:
            raise ProjectionError(f"transport {self.transport.name} does not expose {tool}")
        hits: dict[UUID, ProjectionHit] = {}
        groups = _namespace_groups(tenant_id, namespaces)
        episode_records: dict[str, dict[str, UUID]] = {}
        for call_groups, scope in _group_calls(groups, official_dialect=official_dialect):
            arguments: dict[str, Any] = {"query": query, limit_key: max(1, limit), **scope}
            result = self.transport.call_tool(tool, arguments)
            for rank, item in enumerate(self._result_items(result, strategy)):
                group_id = _item_group(item, call_groups)
                if group_id is None:
                    continue
                namespace = groups[group_id]
                record_ids: list[UUID] = []
                record_id = self._extract_record_id(item)
                if record_id is not None:
                    record_ids.append(record_id)
                elif item.get("episodes") and "get_episodes" in tools:
                    # Graphiti facts cite provider episode uuids, not record
                    # ids; the episode name carries the mapping (ADR-091).
                    if group_id not in episode_records:
                        episode_records[group_id] = self._episode_records(group_id)
                    mapping = episode_records[group_id]
                    record_ids.extend(
                        mapping[str(episode)]
                        for episode in item["episodes"]
                        if str(episode) in mapping
                    )
                score = self._score(item, rank=rank)
                for record_id in dict.fromkeys(record_ids):
                    hit = ProjectionHit(
                        record_id=record_id,
                        score=score,
                        excerpt=str(
                            item.get("content") or item.get("fact") or item.get("summary") or ""
                        )[:1_000],
                        metadata={
                            "namespace": namespace,
                            "scope_scheme": GRAPH_SCOPE_SCHEME,
                            "transport": self.transport.name,
                            "strategy": strategy,
                            "tool": tool,
                        },
                    )
                    existing = hits.get(record_id)
                    if existing is None or hit.score > existing.score:
                        hits[record_id] = hit
        return sorted(hits.values(), key=lambda item: item.score, reverse=True)[:limit]

    @staticmethod
    def _score(item: dict[str, Any], *, rank: int | None = None) -> float:
        """The provider's relevance in [0, 1], or its rank when it reports none.

        The official Graphiti MCP server answers ``search_memory_facts`` and
        ``search_nodes`` with ranked results that carry no score field. A hit
        it returned is a contribution, not a miss: scoring it 0.0 let the
        planner resolve the record and then credit the projection with
        nothing, so the hit surfaced only when the canonical lexical match
        found it on its own. Its order is the ranking (as ``search_entities``
        already treats nodes): the first result scores 1.0, the next 0.5, ...
        An explicit ``relevance`` or ``score`` field still wins.
        """

        raw_score = item.get("relevance", item.get("score"))
        if raw_score is None:
            return 0.0 if rank is None else 1.0 / (1.0 + rank)
        try:
            return max(0.0, min(float(raw_score), 1.0))
        except (TypeError, ValueError):
            return 0.0

    def search_entities(
        self,
        query: str,
        namespaces: tuple[str, ...],
        *,
        limit: int,
        tenant_id: str,
    ) -> list[ProjectionEntityHit]:
        """Graphiti entity-node search, keeping hits without a record id.

        ``search_nodes`` answers with entities (uuid, name, summary) that name
        no episode, so ``search_strategy`` has to drop them. This keeps them
        for ``graph.search``, which binds their canonical support through the
        graph backend (ADR-093). Group scoping is identical: one
        GraphScopeKey-derived group per authorized namespace (ADR-085).
        """

        if "graph-search" not in self.capabilities:
            raise ProjectionError("unsupported projection strategy: graph-search")
        tools = set(self.transport.list_tools())
        if "search_nodes" not in tools:
            raise ProjectionError(f"transport {self.transport.name} does not expose search_nodes")
        official_dialect = "search_memory_facts" in tools or "add_memory" in tools
        hits: dict[tuple[str, str], ProjectionEntityHit] = {}
        groups = _namespace_groups(tenant_id, namespaces)
        for call_groups, scope in _group_calls(groups, official_dialect=official_dialect):
            arguments: dict[str, Any] = {"query": query, "max_nodes": max(1, limit), **scope}
            result = self.transport.call_tool("search_nodes", arguments)
            for rank, item in enumerate(self._result_items(result, "graph-search")):
                group_id = _item_group(item, call_groups)
                if group_id is None:
                    continue
                _keep_best(hits, self._entity_hit(item, groups[group_id], rank))
        # Graphiti's node search carries no score; its order is the ranking.
        return sorted(hits.values(), key=lambda item: (-item.score, item.rank))[:limit]

    def _entity_hit(
        self, item: dict[str, Any], namespace: str, rank: int
    ) -> ProjectionEntityHit | None:
        """One search_nodes item as a hit; None when it names neither a record nor a uuid."""

        record_id = self._extract_record_id(item)
        entity_uuid: UUID | None = None
        if record_id is None:
            try:
                entity_uuid = UUID(str(item.get("uuid")))
            except ValueError:
                return None
        return ProjectionEntityHit(
            entity_uuid=entity_uuid,
            record_id=record_id,
            score=self._score(item),
            rank=rank,
            name=str(item.get("name") or "")[:300],
            namespace=namespace,
        )

    def search(
        self,
        query: str,
        namespaces: tuple[str, ...],
        *,
        limit: int,
        tenant_id: str,
    ) -> list[ProjectionHit]:
        combined: dict[UUID, ProjectionHit] = {}
        failures: list[str] = []
        for strategy in self.capabilities:
            try:
                for hit in self.search_strategy(
                    strategy, query, namespaces, limit=limit, tenant_id=tenant_id
                ):
                    existing = combined.get(hit.record_id)
                    if existing is None or hit.score > existing.score:
                        combined[hit.record_id] = hit
            except ProjectionError as exc:
                failures.append(f"{strategy}: {exc}")
        if failures and not combined:
            raise ProjectionError("; ".join(failures))
        return sorted(combined.values(), key=lambda item: item.score, reverse=True)[:limit]


def _keep_best(
    hits: dict[tuple[str, str], ProjectionEntityHit], hit: ProjectionEntityHit | None
) -> None:
    """Keep one hit per record (or per entity when it names no record), best score first."""

    if hit is None:
        return
    key = (str(hit.record_id), "record") if hit.record_id else (str(hit.entity_uuid), "")
    existing = hits.get(key)
    if existing is None or hit.score > existing.score:
        hits[key] = hit


def _delivered_record_id(text: Any) -> UUID | None:
    """Record id of a body that is, whole, a delivery this adapter wrote.

    The legacy payload is one JSON object with a top-level ``record_id``. The
    compiled rendering is one ``field=<canonical json>`` line per declared
    field; canonical JSON escapes newlines, so no field value can forge a
    line. Anything else is free text and identifies no record.
    """

    if not isinstance(text, str):
        return None
    body = text.strip()
    if not body:
        return None
    value: Any = None
    if body.startswith("{"):
        try:
            payload = json.loads(body)
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        value = payload.get("record_id")
    else:
        fields: dict[str, Any] = {}
        for line in body.splitlines():
            key, separator, raw = line.partition("=")
            if not separator or not key:
                return None
            try:
                fields[key] = json.loads(raw)
            except ValueError:
                return None
        value = fields.get("record_id")
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _namespace_groups(tenant_id: str, namespaces: tuple[str, ...]) -> dict[str, str]:
    """Provider group -> namespace, one tenant-bound group per authorized namespace.

    The groups are derived from the authorized namespaces alone; no request
    field can widen or replace them (ADR-085).
    """

    return {graph_group_id(tenant_id, namespace): namespace for namespace in namespaces}


def _group_calls(
    groups: dict[str, str], *, official_dialect: bool
) -> list[tuple[tuple[str, ...], dict[str, Any]]]:
    """The provider calls that cover every authorized group with the whole budget.

    The official Graphiti MCP dialect accepts a ``group_ids`` list, so every
    group is searched in one call and the provider ranks across them under a
    single global cap. A scalar ``group_id`` dialect needs one call per group;
    each is given the whole budget and the merged hits are capped once, so
    recall is not divided by the number of namespaces (R-02).
    """

    ordered = tuple(groups)
    if official_dialect:
        return [(ordered, {"group_ids": list(ordered)})] if ordered else []
    return [((group_id,), {"group_id": group_id}) for group_id in ordered]


def _item_group(item: dict[str, Any], call_groups: tuple[str, ...]) -> str | None:
    """The authorized group a provider item belongs to, else ``None``.

    An item reporting a group outside the call's authorized groups is
    discarded outright. An item reporting none is attributable only when the
    call covered exactly one group.
    """

    reported = item.get("group_id")
    if reported is not None:
        group_id = str(reported)
        return group_id if group_id in call_groups else None
    return call_groups[0] if len(call_groups) == 1 else None
