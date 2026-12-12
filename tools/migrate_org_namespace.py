#!/usr/bin/env python3
"""Copy legacy per-repository memory into the organization namespace (ADR-111).

Operator MAINTAIN path. Dry-run by default: it reads, classifies and writes
nothing. ``--apply`` writes one copy per active legacy record into the
organization namespace through ``MemoryService.maintain_write``.

Each copy:

* carries ``provenance.repository`` (``owner/name``) derived from the legacy
  namespace through the verified repository corpus projection; a record that
  already names its repository keeps it, and every other provenance field is
  the source's;
* is idempotent: its operation identity is ``org-migration:<record id>``, so a
  re-run finds the copy instead of writing it again, and a run interrupted
  part-way resumes where it stopped;
* records ``metadata.migrated_from`` (source record id and namespace). It never
  carries a reference to a legacy record: a reference never crosses a
  namespace.

Corrections keep their meaning in the organization namespace. Records are
copied in dependency order (a correction always names an older record), and a
correction's copy is admitted as a correction of the corrected record's *copy*:
``corrects:<destination id>`` with that destination id in ``references``, both
in the organization namespace, through the same ``MemoryService`` admission as
any write. A correction whose corrected record has no copy (it is not active,
not in scope, or its copy was not admitted) is not written and is reported as
``unresolved_dependency``; nothing is guessed or dropped silently.

Every record ends in exactly one disposition: ``migrated``,
``already_migrated``, ``excluded`` (by contract: the namespace maps to no
repository), ``refused`` (the principal may not, or the service raised),
``rejected``, ``quarantined`` or ``unresolved_dependency``. A dry run reports
the disposition an apply would reach (``migrated`` meaning "would migrate").

Exit status: 0 when the requested scope is complete (every record migrated,
already migrated or excluded by contract), 2 when it is not, 1 on an error that
stops the run before a report exists. The JSON report, the text report and the
exit status are computed from the same classification.

A legacy namespace the corpus does not map to a repository is excluded and
counted, never guessed. Do not run ``--apply`` against production without the
operator's instruction.

Usage::

    python tools/migrate_org_namespace.py [--config PATH] [--namespace NS ...]
                                          [--apply] [--json]

The principal is the local operator principal from settings
(``local_read_namespaces`` / ``local_maintain_namespaces``): it must READ each
legacy namespace and MAINTAIN the organization namespace.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TextIO
from uuid import UUID

from l9_graphite_memory.authz import NamespacePolicy, build_local_principal
from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE, corpus_legacy_namespaces
from l9_graphite_memory.contracts import (
    AuthorizationAction,
    MemoryPrincipal,
    MemoryRecord,
    MemoryState,
    MemoryWriteRequest,
    WriteStatus,
)
from l9_graphite_memory.errors import L9MemoryError
from l9_graphite_memory.repository_corpus import load_repository_corpus
from l9_graphite_memory.services import MemoryService
from l9_graphite_memory.services.corrections import (
    CORRECTS_TAG_PREFIX,
    corrected_record_ids,
    corrects_tag,
)

MIGRATION_KEY_PREFIX = "org-migration:"
#: Metadata the admission recomputes; copying it would assert a stale verdict.
_RECOMPUTED_METADATA = frozenset({"pii_redacted", "pii_types", "safety_signals"})
#: Longest error detail kept in a report; the class name always leads it.
_DETAIL_LIMIT = 300

RepositoryResolver = Callable[[str], str | None]

EXIT_COMPLETE = 0
EXIT_ERROR = 1
EXIT_INCOMPLETE = 2


class Disposition(str, Enum):
    MIGRATED = "migrated"
    ALREADY_MIGRATED = "already_migrated"
    EXCLUDED = "excluded"
    REFUSED = "refused"
    REJECTED = "rejected"
    QUARANTINED = "quarantined"
    UNRESOLVED_DEPENDENCY = "unresolved_dependency"


#: Dispositions that leave the requested scope complete.
COMPLETE_DISPOSITIONS = frozenset(
    {Disposition.MIGRATED, Disposition.ALREADY_MIGRATED, Disposition.EXCLUDED}
)


@dataclass
class RecordOutcome:
    record_id: str
    disposition: Disposition
    destination_id: str | None = None
    detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "disposition": self.disposition.value,
            "destination_id": self.destination_id,
            "detail": self.detail,
        }


@dataclass
class NamespaceReport:
    namespace: str
    repository: str | None
    #: Active records listed, or ``None`` when the namespace could not be read.
    records: int | None = 0
    refused_rows: int = 0
    #: Why the whole namespace ended in one disposition, when it did.
    reason: str | None = None
    outcomes: list[RecordOutcome] = field(default_factory=list)
    #: Whether this run wrote (``--apply``) or only reported (dry run).
    applied: bool = False

    def counts(self) -> dict[str, int]:
        counts = {item.value: 0 for item in Disposition}
        for outcome in self.outcomes:
            counts[outcome.disposition.value] += 1
        return counts

    @property
    def to_copy(self) -> int:
        """Records this run copies, or would copy in a dry run."""
        return self.counts()[Disposition.MIGRATED.value]

    @property
    def copied(self) -> int:
        """Records this run actually wrote: always 0 in a dry run."""
        return self.to_copy if self.applied else 0

    @property
    def skipped(self) -> str | None:
        """Why the whole namespace ended in one disposition, when it did."""
        return self.reason

    @property
    def complete(self) -> bool:
        if self.records is None or self.refused_rows:
            return False
        return all(outcome.disposition in COMPLETE_DISPOSITIONS for outcome in self.outcomes)

    def as_dict(self) -> dict[str, Any]:
        return {
            "namespace": self.namespace,
            "repository": self.repository,
            "records": self.records,
            "refused_rows": self.refused_rows,
            "reason": self.reason,
            "complete": self.complete,
            "counts": self.counts(),
            "copied": self.copied,
            "outcomes": [outcome.as_dict() for outcome in self.outcomes],
        }


@dataclass
class MigrationReport:
    org_namespace: str
    applied: bool
    namespaces: list[NamespaceReport] = field(default_factory=list)

    @property
    def totals(self) -> dict[str, int]:
        totals = {item.value: 0 for item in Disposition}
        for namespace in self.namespaces:
            for key, value in namespace.counts().items():
                totals[key] += value
        totals["copied"] = sum(item.copied for item in self.namespaces)
        totals["records"] = sum(item.records or 0 for item in self.namespaces)
        totals["refused_rows"] = sum(item.refused_rows for item in self.namespaces)
        return totals

    @property
    def complete(self) -> bool:
        return all(item.complete for item in self.namespaces)

    @property
    def exit_code(self) -> int:
        return EXIT_COMPLETE if self.complete else EXIT_INCOMPLETE

    def as_dict(self) -> dict[str, Any]:
        return {
            "org_namespace": self.org_namespace,
            "applied": self.applied,
            "complete": self.complete,
            "exit_code": self.exit_code,
            "totals": self.totals,
            "namespaces": [item.as_dict() for item in self.namespaces],
        }


def corpus_repository_resolver() -> RepositoryResolver:
    """Map a namespace (current or legacy) to ``owner/name`` via the corpus."""

    corpus = load_repository_corpus()
    mapping: dict[str, str] = {}
    for member in corpus.members:
        for namespace in (member.namespace, *member.legacy_namespaces):
            mapping.setdefault(namespace, member.coordinate.canonical)
    return mapping.get


def _migration_key(source_id: UUID | str) -> str:
    return f"{MIGRATION_KEY_PREFIX}{source_id}"


def _safe_detail(exc: Exception) -> str:
    """The error class and a bounded message; never a record's content."""

    return f"{type(exc).__name__}: {str(exc)[:_DETAIL_LIMIT]}"


def _corrected_sources(record: MemoryRecord) -> tuple[str, ...]:
    """The legacy record ids a record's ``corrects:`` tags name."""

    return corrected_record_ids(record.tags)


def _copy_request(
    record: MemoryRecord,
    repository: str,
    org_namespace: str,
    corrected_destinations: dict[str, UUID],
) -> MemoryWriteRequest:
    """The copy of ``record`` in ``org_namespace``.

    ``corrected_destinations`` maps each legacy id a correction names to the id
    of that record's copy. The copy is then a correction of those copies, in
    the destination namespace: ``corrects:<destination>`` plus the destination
    in ``references``. No legacy id is carried in either.
    """

    metadata = {
        key: value for key, value in record.metadata.items() if key not in _RECOMPUTED_METADATA
    }
    migrated_from: dict[str, Any] = {
        "record_id": str(record.record_id),
        "namespace": record.namespace,
    }
    if corrected_destinations:
        migrated_from["corrects"] = sorted(corrected_destinations)
    metadata["migrated_from"] = migrated_from
    provenance = record.provenance
    if provenance.repository is None:
        provenance = provenance.model_copy(update={"repository": repository})
    destinations = tuple(dict.fromkeys(corrected_destinations.values()))
    tags = tuple(tag for tag in record.tags if not tag.startswith(CORRECTS_TAG_PREFIX))
    tags += tuple(corrects_tag(destination) for destination in destinations)
    return MemoryWriteRequest(
        namespace=org_namespace,
        memory_class=record.memory_class,
        content=record.content,
        assertion=record.assertion,
        provenance=provenance,
        evidence=record.evidence,
        confidence=record.confidence,
        valid_from=record.temporal.valid_from,
        valid_to=record.temporal.valid_to,
        source_observed_at=record.temporal.source_observed_at,
        tags=tags,
        metadata=metadata,
        idempotency_key=_migration_key(record.record_id),
        references=destinations,
        consent=record.consent,
    )


def _existing_copy(
    service: MemoryService, tenant_id: str, org_namespace: str, source_id: UUID | str
) -> UUID | None:
    copy = service.store.find_by_idempotency(tenant_id, org_namespace, _migration_key(source_id))
    return copy.record_id if copy is not None else None


def _whole_namespace(
    item: NamespaceReport, records: list[MemoryRecord], disposition: Disposition
) -> None:
    item.outcomes.extend(
        RecordOutcome(record_id=str(record.record_id), disposition=disposition, detail=item.reason)
        for record in records
    )


def migrate(
    service: MemoryService,
    principal: MemoryPrincipal,
    namespaces: Iterable[str],
    *,
    resolve_repository: RepositoryResolver,
    apply: bool = False,
    org_namespace: str = ORG_NAMESPACE,
) -> MigrationReport:
    """Classify (and with ``apply`` copy) each legacy namespace's active records."""

    policy: NamespacePolicy = service.namespace_policy
    tenant_id = principal.tenant_id
    report = MigrationReport(org_namespace=org_namespace, applied=apply)
    may_maintain_org = policy.evaluate(
        principal, AuthorizationAction.MAINTAIN, org_namespace
    ).allowed
    # Legacy record id -> id of its copy in the organization namespace, for
    # every record whose copy exists or (in a dry run) would be written.
    destinations: dict[str, UUID] = {}
    planned = UUID(int=0)  # stands in for a copy a dry run would write

    for namespace in dict.fromkeys(namespaces):
        if namespace == org_namespace:
            continue
        item = NamespaceReport(
            namespace=namespace, repository=resolve_repository(namespace), applied=apply
        )
        report.namespaces.append(item)
        if not policy.evaluate(principal, AuthorizationAction.READ, namespace).allowed:
            # Nothing can be listed, so nothing can be classified: the scope is
            # incomplete, and the report says why.
            item.records = None
            item.reason = "principal may not read this namespace"
            continue
        listed = service.store.list_records(
            tenant_id, namespace, states=(MemoryState.ACTIVE,), limit=None
        )
        item.refused_rows = len(getattr(listed, "refused", ()))
        # Dependency order: a correction always names an older record.
        records = sorted(
            listed, key=lambda record: (record.temporal.recorded_at, str(record.record_id))
        )
        item.records = len(records)
        repository = item.repository
        if repository is None:
            item.reason = "namespace maps to no repository in the corpus projection"
            _whole_namespace(item, records, Disposition.EXCLUDED)
            continue
        if apply and not may_maintain_org:
            item.reason = f"principal may not MAINTAIN {org_namespace}"
            _whole_namespace(item, records, Disposition.REFUSED)
            continue

        for record in records:
            source_id = str(record.record_id)
            existing = _existing_copy(service, tenant_id, org_namespace, source_id)
            if existing is not None:
                destinations[source_id] = existing
                item.outcomes.append(
                    RecordOutcome(source_id, Disposition.ALREADY_MIGRATED, str(existing))
                )
                continue
            corrected = _corrected_sources(record)
            missing = [
                corrected_id
                for corrected_id in corrected
                if destinations.get(corrected_id) is None
                and _existing_copy(service, tenant_id, org_namespace, corrected_id) is None
            ]
            if missing:
                item.outcomes.append(
                    RecordOutcome(
                        source_id,
                        Disposition.UNRESOLVED_DEPENDENCY,
                        detail="corrected record has no copy in "
                        f"{org_namespace}: {', '.join(missing)}",
                    )
                )
                continue
            corrected_destinations = {
                corrected_id: destinations.get(corrected_id)
                or _existing_copy(service, tenant_id, org_namespace, corrected_id)
                or planned
                for corrected_id in corrected
            }
            if not apply:
                destinations[source_id] = planned
                item.outcomes.append(RecordOutcome(source_id, Disposition.MIGRATED))
                continue
            try:
                receipt = service.maintain_write(
                    principal,
                    _copy_request(record, repository, org_namespace, corrected_destinations),
                )
            except L9MemoryError as exc:
                # One record the service refuses must not abort the run: it is
                # classified, and the report still completes.
                item.outcomes.append(
                    RecordOutcome(source_id, Disposition.REFUSED, detail=_safe_detail(exc))
                )
                continue
            if receipt.status is WriteStatus.ADMITTED and receipt.record_id is not None:
                destinations[source_id] = receipt.record_id
                item.outcomes.append(
                    RecordOutcome(source_id, Disposition.MIGRATED, str(receipt.record_id))
                )
            elif receipt.status is WriteStatus.DUPLICATE and receipt.record_id is not None:
                destinations[source_id] = receipt.record_id
                item.outcomes.append(
                    RecordOutcome(source_id, Disposition.ALREADY_MIGRATED, str(receipt.record_id))
                )
            elif receipt.status is WriteStatus.QUARANTINED:
                # Not active, so nothing may correct it in this run.
                item.outcomes.append(
                    RecordOutcome(
                        source_id,
                        Disposition.QUARANTINED,
                        str(receipt.record_id) if receipt.record_id else None,
                        "; ".join(receipt.admission.reasons)[:_DETAIL_LIMIT],
                    )
                )
            else:
                item.outcomes.append(
                    RecordOutcome(
                        source_id,
                        Disposition.REJECTED,
                        detail="; ".join(receipt.admission.reasons)[:_DETAIL_LIMIT],
                    )
                )
    return report


def _emit(out: TextIO, line: str) -> None:
    out.write(line + "\n")


def render(report: MigrationReport, *, as_json: bool, out: TextIO) -> int:
    """Write the report and return the exit status it implies."""

    if as_json:
        _emit(out, json.dumps(report.as_dict(), indent=2, sort_keys=True))
        return report.exit_code
    mode = "APPLIED" if report.applied else "DRY RUN (nothing written)"
    verdict = "COMPLETE" if report.complete else "INCOMPLETE"
    _emit(out, f"org namespace migration -> {report.org_namespace}: {mode}, {verdict}")
    for item in report.namespaces:
        counts = " ".join(f"{key}={value}" for key, value in item.counts().items() if value)
        line = (
            f"  {item.namespace:<40} repo={item.repository or '-'} "
            f"records={'unreadable' if item.records is None else item.records} {counts}".rstrip()
        )
        if item.refused_rows:
            line += f" refused_rows={item.refused_rows}"
        if item.reason:
            line += f" ({item.reason})"
        _emit(out, line)
        for outcome in item.outcomes:
            if outcome.disposition not in COMPLETE_DISPOSITIONS:
                _emit(
                    out,
                    f"    {outcome.disposition.value}: {outcome.record_id}"
                    + (f" -- {outcome.detail}" if outcome.detail else ""),
                )
    _emit(out, f"  totals: {report.totals}")
    _emit(out, f"  exit: {report.exit_code}")
    return report.exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", help="settings file (as for the l9-memory CLI)")
    parser.add_argument(
        "--namespace",
        action="append",
        default=[],
        help="legacy namespace to migrate (repeatable); default: every corpus namespace",
    )
    parser.add_argument("--apply", action="store_true", help="write the copies (default: dry run)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    try:
        from l9_graphite_memory.runtime import build_runtime

        runtime = build_runtime(args.config)
        settings = runtime.settings
        principal = build_local_principal(
            settings,
            read_namespaces=settings.local_read_namespaces,
            write_namespaces=(),
            promote_namespaces=(),
            maintain_namespaces=settings.local_maintain_namespaces,
        )
        namespaces = tuple(args.namespace) or corpus_legacy_namespaces()
        report = migrate(
            runtime.service,
            principal,
            namespaces,
            resolve_repository=corpus_repository_resolver(),
            apply=args.apply,
        )
    except (L9MemoryError, ValueError, OSError) as exc:
        sys.stderr.write(json.dumps({"error": type(exc).__name__, "message": str(exc)}) + "\n")
        return EXIT_ERROR
    return render(report, as_json=args.json, out=sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
