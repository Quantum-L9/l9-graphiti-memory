# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/maintenance/planner.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-11-22

"""Pure planning for scheduled canonical-memory maintenance.

The planner decides *what* a maintenance run should do. It reads records and
returns actions; it performs no I/O and mutates nothing, so the same inputs
always yield the same plan. Applying a plan is the service's job.

Every action is bounded and reversible in the canonical sense: consolidation
creates a new derived record and supersedes its sources, it never rewrites a
record in place. Superseded records keep their content and their history.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from l9_graphite_memory.admission.normalization import canonical_json, sha256_text
from l9_graphite_memory.contracts import (
    MaintenanceAction,
    MaintenanceOperation,
    MemoryRecord,
    MemoryState,
)
from l9_graphite_memory.contracts.generated_data import REUSE_EVENT_EXTRACTION_METHOD
from l9_graphite_memory.curation import RetentionEngine, RetentionPolicy
from l9_graphite_memory.extraction.atomic import DeterministicAtomicExtractor

#: ``Provenance.source`` of every record maintenance derives.
MAINTENANCE_SOURCE = "memory-maintenance"

#: Metadata a derived record carries so that lineage survives consolidation:
#: the extraction methods and source-document digests of every record it was
#: built from. Without them a dedupe of distilled sentences would launder
#: their implicit valid time into an ordinary, auto-supersedable record.
LINEAGE_EXTRACTION_METHODS = "source_extraction_methods"
LINEAGE_DOCUMENT_DIGESTS = "source_document_digests"

#: Outcome reported for a consolidation refused because its sources are held
#: under different consent grants (M-03). The action is never applied.
CONSENT_MISMATCH = "consent_mismatch"

# The deterministic extractor family, by name prefix, so a version bump of
# the extractor does not silently re-enable supersede for its older records.
_DETERMINISTIC_FAMILY = DeterministicAtomicExtractor.name.split("/", 1)[0] + "/"


def action_digest(
    operation: MaintenanceOperation,
    tenant_id: str,
    namespace: str,
    source_record_ids: Iterable[UUID],
) -> str:
    """Stable identity for one maintenance action.

    Derived from the operation and the exact set of records it consumes, so a
    rerun over unchanged state produces the same digest and is recognized as
    already applied.
    """

    return sha256_text(
        canonical_json(
            {
                "operation": operation.value,
                "tenant_id": tenant_id,
                "namespace": namespace,
                "sources": sorted(str(record_id) for record_id in source_record_ids),
            }
        )
    )


def _overlaps(left: MemoryRecord, right: MemoryRecord) -> bool:
    left_end = left.temporal.valid_to
    right_end = right.temporal.valid_to
    return (left_end is None or right.temporal.valid_from < left_end) and (
        right_end is None or left.temporal.valid_from < right_end
    )


def _assertion_key(record: MemoryRecord) -> tuple[str, str] | None:
    """Subject and predicate of a structured assertion, casefolded."""

    assertion = record.assertion
    if assertion is None or not assertion.is_structured:
        return None
    subject = (assertion.subject or "").strip().casefold()
    predicate = (assertion.predicate or "").strip().casefold()
    if not subject or not predicate:
        return None
    return subject, predicate


def _assertion_object(record: MemoryRecord) -> str:
    assertion = record.assertion
    return (assertion.object or "").strip().casefold() if assertion else ""


def _is_derived(record: MemoryRecord) -> bool:
    return record.provenance.source == MAINTENANCE_SOURCE


def _lineage(record: MemoryRecord, key: str) -> frozenset[str] | None:
    """Lineage values a derived record carries, or None when it carries none."""

    values = record.metadata.get(key)
    if not isinstance(values, list):
        return None
    return frozenset(str(value) for value in values)


def extraction_methods(record: MemoryRecord) -> frozenset[str] | None:
    """Every extraction method behind a record; None when that is unknown.

    A record maintenance derived reports its sources' methods, not its own
    ``maintenance-*`` method. A derived record written before lineage was
    recorded has no such list, and its methods are unknown.
    """

    if _is_derived(record):
        return _lineage(record, LINEAGE_EXTRACTION_METHODS)
    return frozenset({record.provenance.extraction_method})


def document_digests(record: MemoryRecord) -> frozenset[str]:
    """Digests of the source documents a record was read from."""

    if _is_derived(record):
        return _lineage(record, LINEAGE_DOCUMENT_DIGESTS) or frozenset()
    digest = record.provenance.source_digest
    return frozenset({digest}) if digest else frozenset()


def repository_key(record: MemoryRecord) -> str:
    """The repository a record is about, as a grouping key (ADR-111).

    Since ADR-111 every repository writes one organization namespace and
    carries its identity in ``provenance.repository``. The same words about two
    repositories can be two different facts, so consolidation and automatic
    supersede act only within one repository. A record with no repository
    (written before ADR-111) groups with the others that have none, exactly as
    before.
    """

    return record.provenance.repository or ""


def has_stated_valid_time(record: MemoryRecord) -> bool:
    """Whether a record's ``valid_from`` can order it against another record.

    ADR-075 amendment (D2): an assertion from the deterministic extractor
    carries the write-time default as its ``valid_from`` -- neither the
    extractor nor the distiller can state one -- so its position in valid time
    says when it was written, not when it became true. A derived record whose
    lineage is unknown is treated the same way: unknown stays unknown.
    """

    methods = extraction_methods(record)
    if methods is None:
        return False
    return not any(method.startswith(_DETERMINISTIC_FAMILY) for method in methods)


def consent_key(record: MemoryRecord) -> str:
    """Identity of the consent grant a record is held under ("" for none)."""

    if record.consent is None:
        return ""
    return sha256_text(canonical_json(record.consent.model_dump(mode="json")))


@dataclass(frozen=True)
class MaintenancePlan:
    actions: tuple[MaintenanceAction, ...]
    considered_record_count: int
    skipped_action_digests: tuple[str, ...]


class MaintenancePlanner:
    """Plan bounded consolidation, evolution, retention, and reconciliation."""

    def __init__(self, retention_policy: RetentionPolicy | None = None) -> None:
        self.retention_policy = retention_policy or RetentionPolicy()
        self.retention_engine = RetentionEngine(self.retention_policy)

    # -- dedupe ---------------------------------------------------------------

    def _plan_dedupe(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
    ) -> list[MaintenanceAction]:
        """Consolidate records whose normalized content is byte-identical.

        Identical content is the only case where consolidation is safe without
        judgement. Even then the records must share a class and their validity
        intervals must overlap: two identical statements true over disjoint
        periods describe a fact that lapsed and returned, and merging them
        would erase the gap between them.
        """

        groups: dict[tuple[str, str, str], list[MemoryRecord]] = {}
        for record in records:
            # A reuse event is an append-only observation: two events about one
            # record share their sentence but are two observations (SMI-D8).
            if record.provenance.extraction_method == REUSE_EVENT_EXTRACTION_METHOD:
                continue
            groups.setdefault(
                (record.memory_class.value, record.normalized_digest, repository_key(record)),
                [],
            ).append(record)

        actions: list[MaintenanceAction] = []
        for _key, group in sorted(groups.items(), key=lambda item: item[0]):
            if len(group) < 2:
                continue
            for cluster in self._overlapping_clusters(group):
                if len(cluster) < 2:
                    continue
                partitions = self._consent_partitions(cluster)
                if len(partitions) > 1:
                    actions.append(
                        self._consent_refusal(
                            MaintenanceOperation.DEDUPE,
                            cluster,
                            len(partitions),
                            tenant_id=tenant_id,
                            namespace=namespace,
                        )
                    )
                for partition in partitions:
                    if len(partition) < 2:
                        continue
                    actions.append(
                        self._dedupe_action(partition, tenant_id=tenant_id, namespace=namespace)
                    )
        return actions

    @staticmethod
    def _dedupe_action(
        cluster: Sequence[MemoryRecord], *, tenant_id: str, namespace: str
    ) -> MaintenanceAction:
        ordered = sorted(cluster, key=lambda item: item.temporal.recorded_at)
        source_ids = tuple(record.record_id for record in ordered)
        return MaintenanceAction(
            operation=MaintenanceOperation.DEDUPE,
            source_record_ids=source_ids,
            superseded_record_ids=source_ids,
            reason=(
                f"{len(ordered)} records share normalized content and "
                "overlapping validity; consolidated into one derived memory"
            ),
            action_digest=action_digest(
                MaintenanceOperation.DEDUPE,
                tenant_id,
                namespace,
                source_ids,
            ),
            details={"observation_count": len(ordered)},
        )

    @staticmethod
    def _consent_partitions(
        cluster: Sequence[MemoryRecord],
    ) -> list[list[MemoryRecord]]:
        """Split a consolidation cluster by the consent grant each record holds.

        A consolidated record carries one consent grant, so merging records
        held under different grants would either drop a grant or extend one to
        content its subject never consented to (M-03). Records under the same
        grant -- including the identical duplicates a re-distill produces --
        still merge.
        """

        partitions: dict[str, list[MemoryRecord]] = {}
        for record in cluster:
            partitions.setdefault(consent_key(record), []).append(record)
        return [partitions[key] for key in sorted(partitions)]

    @staticmethod
    def _consent_refusal(
        operation: MaintenanceOperation,
        cluster: Sequence[MemoryRecord],
        partition_count: int,
        *,
        tenant_id: str,
        namespace: str,
    ) -> MaintenanceAction:
        """Report, never apply, a consolidation that consent forbids.

        The action supersedes nothing and is never marked applied, so its
        digest is not recorded and it is reported on every run until a person
        resolves the consent question.
        """

        ordered = sorted(cluster, key=lambda item: item.temporal.recorded_at)
        source_ids = tuple(record.record_id for record in ordered)
        return MaintenanceAction(
            operation=operation,
            source_record_ids=source_ids,
            reason=(
                f"{len(ordered)} records would consolidate but are held under "
                f"{partition_count} different consent grants; refused, requires a person"
            ),
            action_digest=action_digest(operation, tenant_id, namespace, source_ids),
            details={
                "outcome": CONSENT_MISMATCH,
                "consent_grant_count": partition_count,
                "requires_human": True,
            },
        )

    @staticmethod
    def _overlapping_clusters(
        group: Sequence[MemoryRecord],
    ) -> list[list[MemoryRecord]]:
        """Partition records into transitively overlapping validity clusters."""

        ordered = sorted(group, key=lambda item: item.temporal.valid_from)
        clusters: list[list[MemoryRecord]] = []
        for record in ordered:
            for cluster in clusters:
                if any(_overlaps(record, member) for member in cluster):
                    cluster.append(record)
                    break
            else:
                clusters.append([record])
        return clusters

    # -- refine ---------------------------------------------------------------

    def _plan_refine(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
        consumed: set[UUID],
        refused: frozenset[frozenset[UUID]] = frozenset(),
    ) -> list[MaintenanceAction]:
        """Consolidate corroborating structured assertions.

        Records that assert the same subject, predicate, and object from
        different sources are corroboration, not duplication: their wording
        differs, so dedupe cannot see them. Consolidating them produces one
        derived assertion carrying the union of the evidence.
        """

        groups: dict[tuple[str, str, str, str], list[MemoryRecord]] = {}
        for record in records:
            if record.record_id in consumed:
                continue
            assertion_key = _assertion_key(record)
            if assertion_key is None:
                continue
            obj = _assertion_object(record)
            if not obj:
                continue
            subject, predicate = assertion_key
            groups.setdefault((repository_key(record), subject, predicate, obj), []).append(record)

        actions: list[MaintenanceAction] = []
        for (_repository, *assertion), group in sorted(groups.items(), key=lambda item: item[0]):
            key = (assertion[0], assertion[1], assertion[2])
            if len(group) < 2:
                continue
            # Distinct wording only; identical content is dedupe's job.
            if len({record.normalized_digest for record in group}) < 2:
                continue
            for cluster in self._overlapping_clusters(group):
                if len(cluster) < 2:
                    continue
                partitions = self._consent_partitions(cluster)
                if len(partitions) > 1:
                    refusal_set = frozenset(record.record_id for record in cluster)
                    if refusal_set not in refused:
                        actions.append(
                            self._consent_refusal(
                                MaintenanceOperation.REFINE,
                                cluster,
                                len(partitions),
                                tenant_id=tenant_id,
                                namespace=namespace,
                            )
                        )
                for partition in partitions:
                    # Distinct wording only, within one consent grant.
                    if (
                        len(partition) < 2
                        or len({record.normalized_digest for record in partition}) < 2
                    ):
                        continue
                    actions.append(
                        self._refine_action(
                            partition, key, tenant_id=tenant_id, namespace=namespace
                        )
                    )
        return actions

    @staticmethod
    def _refine_action(
        cluster: Sequence[MemoryRecord],
        key: tuple[str, str, str],
        *,
        tenant_id: str,
        namespace: str,
    ) -> MaintenanceAction:
        ordered = sorted(cluster, key=lambda item: item.temporal.recorded_at)
        source_ids = tuple(record.record_id for record in ordered)
        return MaintenanceAction(
            operation=MaintenanceOperation.REFINE,
            source_record_ids=source_ids,
            superseded_record_ids=source_ids,
            reason=(
                f"{len(ordered)} independently worded records assert "
                f"{key[0]} {key[1]} {key[2]}; consolidated with combined evidence"
            ),
            action_digest=action_digest(
                MaintenanceOperation.REFINE,
                tenant_id,
                namespace,
                source_ids,
            ),
            details={
                "subject": key[0],
                "predicate": key[1],
                "object": key[2],
                "corroboration_count": len(ordered),
            },
        )

    # -- supersede ------------------------------------------------------------

    def _plan_supersede(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
        consumed: set[UUID],
    ) -> list[MaintenanceAction]:
        """Close out facts a later observation replaced.

        Same subject and predicate, a different object, and a validity window
        that starts strictly later: that is the world changing, not a duplicate.
        The earlier record is superseded and keeps its content, so the history
        of what was true when stays intact.

        ADR-075 amendment (D2) narrows that to records whose order in valid
        time means something: never two records from the same source
        document, and never a record without a stated valid time (a
        deterministic-extractor assertion, or a derived record of unknown
        lineage). Overlapping conflicts between such records stay visible
        through reconciliation, which changes nothing.
        """

        groups: dict[tuple[str, str, str], list[MemoryRecord]] = {}
        for record in records:
            if record.record_id in consumed:
                continue
            key = _assertion_key(record)
            if key is None or not _assertion_object(record):
                continue
            # D2(b): without a stated valid time there is no ordering to read
            # "later" from, so the record neither retires nor is retired.
            if not has_stated_valid_time(record):
                continue
            # A later fact about one repository never retires a fact about
            # another (ADR-111 repository identity).
            groups.setdefault((repository_key(record), *key), []).append(record)

        actions: list[MaintenanceAction] = []
        for (_repository, *assertion), group in sorted(groups.items(), key=lambda item: item[0]):
            key = (assertion[0], assertion[1])
            if len(group) < 2:
                continue
            ordered = sorted(
                group,
                key=lambda item: (item.temporal.valid_from, item.temporal.recorded_at),
            )
            latest = ordered[-1]
            for earlier in ordered[:-1]:
                if _assertion_object(earlier) == _assertion_object(latest):
                    continue
                # D2(a): sentences of one document are parts of one account,
                # not successive observations of a changing world.
                if document_digests(earlier) & document_digests(latest):
                    continue
                if earlier.temporal.valid_from >= latest.temporal.valid_from:
                    continue
                # Already closed before the new fact begins: nothing to supersede.
                if (
                    earlier.temporal.valid_to is not None
                    and earlier.temporal.valid_to <= latest.temporal.valid_from
                ):
                    continue
                source_ids = (earlier.record_id, latest.record_id)
                actions.append(
                    MaintenanceAction(
                        operation=MaintenanceOperation.SUPERSEDE,
                        source_record_ids=source_ids,
                        superseded_record_ids=(earlier.record_id,),
                        reason=(
                            f"{key[0]} {key[1]} changed from "
                            f"{_assertion_object(earlier)!r} to "
                            f"{_assertion_object(latest)!r}; the earlier record is superseded"
                        ),
                        action_digest=action_digest(
                            MaintenanceOperation.SUPERSEDE,
                            tenant_id,
                            namespace,
                            source_ids,
                        ),
                        details={
                            "subject": key[0],
                            "predicate": key[1],
                            "previous_object": _assertion_object(earlier),
                            "current_object": _assertion_object(latest),
                            "superseded_by": str(latest.record_id),
                        },
                    )
                )
        return actions

    # -- archive --------------------------------------------------------------

    def _plan_archive(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
        consumed: set[UUID],
        now: datetime,
    ) -> list[MaintenanceAction]:
        candidates = tuple(record for record in records if record.record_id not in consumed)
        if not candidates:
            return []
        decisions = self.retention_engine.evaluate(candidates, now=now)
        archived_ids = tuple(
            decision.record_id for decision in decisions if decision.action == "archive"
        )
        if not archived_ids:
            return []
        return [
            MaintenanceAction(
                operation=MaintenanceOperation.ARCHIVE,
                source_record_ids=archived_ids,
                archived_record_ids=archived_ids,
                reason=(
                    f"{len(archived_ids)} records expired with no incoming references "
                    f"under {self.retention_policy.policy_version}"
                ),
                action_digest=action_digest(
                    MaintenanceOperation.ARCHIVE, tenant_id, namespace, archived_ids
                ),
                details={"policy_version": self.retention_policy.policy_version},
            )
        ]

    # -- quarantine review ----------------------------------------------------

    def _plan_review_quarantine(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
    ) -> list[MaintenanceAction]:
        """One review per quarantined record (ADR-080).

        The plan names the records; the reviewer is consulted only when the
        run is applied, so a dry run costs no model calls. The digest is the
        record alone: a released or escalated record is never reviewed twice,
        while a held one stays unapplied and is planned again next run.
        """

        return [
            MaintenanceAction(
                operation=MaintenanceOperation.REVIEW_QUARANTINE,
                source_record_ids=(record.record_id,),
                reason="quarantined record awaits automated review",
                action_digest=action_digest(
                    MaintenanceOperation.REVIEW_QUARANTINE,
                    tenant_id,
                    namespace,
                    (record.record_id,),
                ),
                details={
                    "safety_signals": list(record.metadata.get("safety_signals", [])),
                    "pii_redacted": bool(record.metadata.get("pii_redacted", False)),
                },
            )
            for record in records
        ]

    # -- reconcile ------------------------------------------------------------

    def _plan_reconcile(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
        consumed: set[UUID],
    ) -> list[MaintenanceAction]:
        """Report contradictions that maintenance must not resolve on its own.

        Two records asserting different objects for the same subject and
        predicate over *overlapping* validity are in genuine conflict: unlike
        the supersede case, there is no ordering that makes one the successor
        of the other. Choosing a winner needs judgement and evidence that a
        scheduled job does not have, so reconciliation reports the conflict in
        the run receipt and changes nothing.
        """

        groups: dict[tuple[str, str], list[MemoryRecord]] = {}
        for record in records:
            if record.record_id in consumed:
                continue
            key = _assertion_key(record)
            if key is None or not _assertion_object(record):
                continue
            groups.setdefault(key, []).append(record)

        actions: list[MaintenanceAction] = []
        for key, group in sorted(groups.items(), key=lambda item: item[0]):
            ordered = sorted(group, key=lambda item: item.temporal.valid_from)
            for index, left in enumerate(ordered):
                for right in ordered[index + 1 :]:
                    if _assertion_object(left) == _assertion_object(right):
                        continue
                    if not _overlaps(left, right):
                        continue
                    if left.temporal.valid_from != right.temporal.valid_from:
                        # A later start makes this evolution, handled by supersede.
                        continue
                    if (
                        right.record_id in left.conflicts_with
                        and left.record_id in right.conflicts_with
                    ):
                        # Already linked by an earlier run; the conflict report
                        # reads the link, so there is nothing left to record.
                        continue
                    source_ids = (left.record_id, right.record_id)
                    actions.append(
                        MaintenanceAction(
                            operation=MaintenanceOperation.RECONCILE,
                            source_record_ids=source_ids,
                            reason=(
                                f"{key[0]} {key[1]} has conflicting objects "
                                f"{_assertion_object(left)!r} and "
                                f"{_assertion_object(right)!r} over the same validity; "
                                "reported for governance, not resolved automatically"
                            ),
                            action_digest=action_digest(
                                MaintenanceOperation.RECONCILE,
                                tenant_id,
                                namespace,
                                source_ids,
                            ),
                            details={
                                "subject": key[0],
                                "predicate": key[1],
                                "objects": [
                                    _assertion_object(left),
                                    _assertion_object(right),
                                ],
                                "resolution": "requires governance decision",
                            },
                        )
                    )
        return actions

    # -- plan -----------------------------------------------------------------

    def plan(
        self,
        records: Sequence[MemoryRecord],
        *,
        tenant_id: str,
        namespace: str,
        operations: Sequence[MaintenanceOperation],
        watermark: datetime,
        applied_digests: frozenset[str] = frozenset(),
        max_actions: int = 500,
        now: datetime | None = None,
    ) -> MaintenancePlan:
        """Produce a bounded, deterministic plan over already-canonical records."""

        eligible = [
            record
            for record in records
            if record.state is MemoryState.ACTIVE and record.temporal.recorded_at <= watermark
        ]
        eligible.sort(key=lambda item: (item.temporal.recorded_at, str(item.record_id)))

        selected = set(operations)
        planned: list[MaintenanceAction] = []
        # A record consumed by an earlier operation is off limits to later ones,
        # so one run never supersedes the same record twice.
        consumed: set[UUID] = set()

        def absorb(actions: list[MaintenanceAction]) -> None:
            for action in actions:
                planned.append(action)
                consumed.update(action.superseded_record_ids)
                consumed.update(action.archived_record_ids)

        if MaintenanceOperation.DEDUPE in selected:
            absorb(self._plan_dedupe(eligible, tenant_id=tenant_id, namespace=namespace))
        if MaintenanceOperation.REFINE in selected:
            # A set dedupe already refused on consent is not reported twice.
            refused = frozenset(
                frozenset(action.source_record_ids)
                for action in planned
                if action.details.get("outcome") == CONSENT_MISMATCH
            )
            absorb(
                self._plan_refine(
                    eligible,
                    tenant_id=tenant_id,
                    namespace=namespace,
                    consumed=consumed,
                    refused=refused,
                )
            )
        if MaintenanceOperation.SUPERSEDE in selected:
            absorb(
                self._plan_supersede(
                    eligible,
                    tenant_id=tenant_id,
                    namespace=namespace,
                    consumed=consumed,
                )
            )
        if MaintenanceOperation.ARCHIVE in selected:
            absorb(
                self._plan_archive(
                    eligible,
                    tenant_id=tenant_id,
                    namespace=namespace,
                    consumed=consumed,
                    now=now or watermark,
                )
            )
        if MaintenanceOperation.RECONCILE in selected:
            # Reconciliation links, never resolves, so it does not consume records.
            planned.extend(
                self._plan_reconcile(
                    eligible,
                    tenant_id=tenant_id,
                    namespace=namespace,
                    consumed=consumed,
                )
            )
        if MaintenanceOperation.REVIEW_QUARANTINE in selected:
            quarantined = [
                record
                for record in records
                if record.state is MemoryState.QUARANTINED
                and record.temporal.recorded_at <= watermark
            ]
            quarantined.sort(key=lambda item: (item.temporal.recorded_at, str(item.record_id)))
            planned.extend(
                self._plan_review_quarantine(quarantined, tenant_id=tenant_id, namespace=namespace)
            )

        skipped = tuple(
            action.action_digest for action in planned if action.action_digest in applied_digests
        )
        fresh = [action for action in planned if action.action_digest not in applied_digests]
        return MaintenancePlan(
            actions=tuple(fresh[:max_actions]),
            considered_record_count=len(eligible),
            skipped_action_digests=skipped,
        )
