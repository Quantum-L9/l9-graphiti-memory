#!/usr/bin/env python3
"""Copy legacy per-repository memory into the organization namespace (ADR-111).

Operator MAINTAIN path. Dry-run by default: it reads, counts and writes
nothing. ``--apply`` writes one copy per active legacy record into the
organization namespace through ``MemoryService.maintain_write``.

Each copy:

* carries ``provenance.repository`` (``owner/name``) derived from the legacy
  namespace through the verified repository corpus projection; a record that
  already names its repository keeps it;
* is idempotent: its operation identity is ``org-migration:<record id>``, so a
  re-run reports the copy as already migrated instead of writing it again;
* records ``metadata.migrated_from`` (record id and namespace). It does not
  carry ``supersedes`` or ``references``: supersession never crosses a
  namespace, and the legacy records stay readable through the legacy alias
  until a separate retirement decision.

A legacy namespace the corpus does not map to a repository is skipped and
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
from dataclasses import asdict, dataclass, field
from typing import Any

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
from l9_graphite_memory.services.corrections import CORRECTS_TAG_PREFIX

MIGRATION_KEY_PREFIX = "org-migration:"
#: Metadata the admission recomputes; copying it would assert a stale verdict.
_RECOMPUTED_METADATA = frozenset({"pii_redacted", "pii_types", "safety_signals"})

RepositoryResolver = Callable[[str], str | None]


@dataclass
class NamespaceReport:
    namespace: str
    repository: str | None
    records: int = 0
    to_copy: int = 0
    copied: int = 0
    already_migrated: int = 0
    rejected: int = 0
    quarantined: int = 0
    refused_rows: int = 0
    #: Records whose ``corrects:`` tag(s) the copy drops (see ``_copy_request``).
    corrections_unlinked: int = 0
    #: Records whose copy the service refused with an error; the run continues.
    errors: int = 0
    first_error: str | None = None
    skipped: str | None = None


@dataclass
class MigrationReport:
    org_namespace: str
    applied: bool
    namespaces: list[NamespaceReport] = field(default_factory=list)

    @property
    def totals(self) -> dict[str, int]:
        keys = (
            "records",
            "to_copy",
            "copied",
            "already_migrated",
            "rejected",
            "quarantined",
            "corrections_unlinked",
            "errors",
        )
        return {key: sum(getattr(item, key) for item in self.namespaces) for key in keys}

    def as_dict(self) -> dict[str, Any]:
        return {
            "org_namespace": self.org_namespace,
            "applied": self.applied,
            "totals": self.totals,
            "namespaces": [asdict(item) for item in self.namespaces],
        }


def corpus_repository_resolver() -> RepositoryResolver:
    """Map a namespace (current or legacy) to ``owner/name`` via the corpus."""

    corpus = load_repository_corpus()
    mapping: dict[str, str] = {}
    for member in corpus.members:
        for namespace in (member.namespace, *member.legacy_namespaces):
            mapping.setdefault(namespace, member.coordinate.canonical)
    return mapping.get


def _corrected_ids(record: MemoryRecord) -> tuple[str, ...]:
    """The record ids a legacy record's ``corrects:`` tags name."""

    return tuple(
        tag.removeprefix(CORRECTS_TAG_PREFIX)
        for tag in record.tags
        if tag.startswith(CORRECTS_TAG_PREFIX)
    )


def _copy_request(record: MemoryRecord, repository: str, org_namespace: str) -> MemoryWriteRequest:
    metadata = {
        key: value for key, value in record.metadata.items() if key not in _RECOMPUTED_METADATA
    }
    metadata["migrated_from"] = {
        "record_id": str(record.record_id),
        "namespace": record.namespace,
    }
    # A ``corrects:<id>`` tag must name a record in the write's own
    # ``references`` (``validate_correction``), and the copy carries no
    # references: a reference never crosses a namespace. So the tag is dropped
    # with them, and the corrected ids are kept here for traceability. The
    # correction chain itself stays intact in the legacy namespace (ADR-111).
    corrected = _corrected_ids(record)
    if corrected:
        metadata["migrated_from"]["corrects"] = list(corrected)
    provenance = record.provenance
    if provenance.repository is None:
        provenance = provenance.model_copy(update={"repository": repository})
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
        tags=tuple(tag for tag in record.tags if not tag.startswith(CORRECTS_TAG_PREFIX)),
        metadata=metadata,
        idempotency_key=f"{MIGRATION_KEY_PREFIX}{record.record_id}",
        consent=record.consent,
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
    """Count (and with ``apply`` copy) each legacy namespace's active records."""

    policy: NamespacePolicy = service.namespace_policy
    report = MigrationReport(org_namespace=org_namespace, applied=apply)
    may_maintain_org = policy.evaluate(
        principal, AuthorizationAction.MAINTAIN, org_namespace
    ).allowed
    for namespace in dict.fromkeys(namespaces):
        if namespace == org_namespace:
            continue
        item = NamespaceReport(namespace=namespace, repository=resolve_repository(namespace))
        report.namespaces.append(item)
        if not policy.evaluate(principal, AuthorizationAction.READ, namespace).allowed:
            item.skipped = "principal may not read this namespace"
            continue
        records = service.store.list_records(
            principal.tenant_id, namespace, states=(MemoryState.ACTIVE,), limit=None
        )
        item.records = len(records)
        item.refused_rows = len(getattr(records, "refused", ()))
        if item.repository is None:
            item.skipped = "namespace maps to no repository in the corpus projection"
            continue
        item.to_copy = item.records
        item.corrections_unlinked = sum(1 for record in records if _corrected_ids(record))
        if not apply:
            continue
        if not may_maintain_org:
            item.skipped = f"principal may not MAINTAIN {org_namespace}"
            continue
        for record in records:
            try:
                receipt = service.maintain_write(
                    principal, _copy_request(record, item.repository, org_namespace)
                )
            except L9MemoryError as exc:
                # One record the service refuses must not abort the run: it is
                # counted and named, and the report still completes.
                item.errors += 1
                if item.first_error is None:
                    item.first_error = f"{record.record_id}: {type(exc).__name__}: {exc}"
                continue
            if receipt.status is WriteStatus.ADMITTED:
                item.copied += 1
            elif receipt.status is WriteStatus.DUPLICATE:
                item.already_migrated += 1
            elif receipt.status is WriteStatus.QUARANTINED:
                item.quarantined += 1
            else:
                item.rejected += 1
    return report


def _emit(line: str) -> None:
    sys.stdout.write(line + "\n")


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
    if args.json:
        _emit(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    else:
        mode = "APPLIED" if report.applied else "DRY RUN (nothing written)"
        _emit(f"org namespace migration -> {report.org_namespace}: {mode}")
        for item in report.namespaces:
            line = (
                f"  {item.namespace:<40} repo={item.repository or '-'} records={item.records} "
                f"to_copy={item.to_copy} copied={item.copied} "
                f"already={item.already_migrated} rejected={item.rejected} "
                f"corrections_unlinked={item.corrections_unlinked} errors={item.errors}"
            )
            _emit(line + (f" SKIPPED: {item.skipped}" if item.skipped else ""))
        _emit(f"  totals: {report.totals}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
