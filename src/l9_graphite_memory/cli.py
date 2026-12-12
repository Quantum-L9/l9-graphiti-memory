# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/cli.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Operator CLI. Every command delegates to the canonical MemoryService."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE
from l9_graphite_memory.client_config import (
    ClientConfigStatus,
    CursorClientConfigurator,
    ManagedTransport,
    default_cursor_config_path,
    probe_generated_server,
    probe_installed_entry,
    remote_entry_not_probed,
    resolve_transport,
)
from l9_graphite_memory.config import MemorySettings, load_settings
from l9_graphite_memory.contracts import (
    ALL_MAINTENANCE_OPERATIONS,
    CloseRequest,
    Confidence,
    ConsentGrant,
    DeletionRequest,
    EvidenceKind,
    EvidenceRef,
    HydrationRequest,
    HydrationResult,
    MaintenanceOperation,
    MaintenanceRequest,
    MemoryAssertion,
    MemoryClass,
    MemoryPrincipal,
    MemorySearchRequest,
    MemoryWriteRequest,
    OperationStatus,
    PhaseLockReceipt,
    PhaseLockRequest,
    PromotionRequest,
    Provenance,
    ReadinessReport,
    build_capabilities,
)
from l9_graphite_memory.contracts.class_vocabulary import (
    CLASS_ALIASES,
    alias_summary,
    known_class_spellings,
    resolve_memory_class,
)
from l9_graphite_memory.contracts.listing import LIST_DEFAULT_LIMIT, MemoryListRequest
from l9_graphite_memory.contracts.requests import require_repository
from l9_graphite_memory.curation import EvidenceBoundProviderReviewer, load_review_provider
from l9_graphite_memory.curation.procedural import (
    PatternProceduralSynthesizer,
    ProceduralSynthesisWorker,
)
from l9_graphite_memory.errors import L9MemoryError
from l9_graphite_memory.export_bundle import ExportRequest, export_signing_key_from_env
from l9_graphite_memory.extraction import SourceDistiller
from l9_graphite_memory.group_resolver import GroupResolution, resolve_group
from l9_graphite_memory.ingestion import (
    DocumentIngestor,
    RepositoryBootstrapper,
    execute_topology_publication,
    load_publication_plan,
    load_verified_bundle,
)
from l9_graphite_memory.maintenance import MaintenanceService
from l9_graphite_memory.memory_guard import GuardEvidence
from l9_graphite_memory.migration import LEGACY_QUEUE_DIRNAME, LegacyWriteQueueDrain
from l9_graphite_memory.remote_client import (
    REMOTE_BLOCKED_OPERATIONS,
    RemoteFailureKind,
    RemoteMemoryClient,
    RemoteMemoryError,
    remote_url_from_environment,
)
from l9_graphite_memory.repository_corpus import RepositoryCorpusError, load_repository_corpus
from l9_graphite_memory.runtime import (
    MemoryRuntime,
    build_runtime,
    local_principal_for_resolution,
)
from l9_graphite_memory.secrets import load_secrets_sync
from l9_graphite_memory.services import GeneratedDataService, OutboxWorker

#: Retained as the public name this module has always exported. The table it
#: used to own now lives in ``contracts.class_vocabulary`` so the CLI and the
#: MCP agent door cannot drift apart again; the canonical spellings it used to
#: list redundantly are resolved by the enum itself.
_LEGACY_KIND_MAP: Mapping[str, MemoryClass] = CLASS_ALIASES


def _json(value: Any) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    return json.dumps(value, indent=2, sort_keys=True, default=str)


def _print(value: Any) -> None:
    sys.stdout.write(_json(value) + "\n")


def _parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _read_selector_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    """The M-C1 read selectors given on the command line; absent ones stay unset."""

    selectors: dict[str, Any] = {}
    if args.author is not None:
        selectors["author"] = args.author
    if args.recorded_after is not None:
        selectors["recorded_after"] = _parse_datetime(args.recorded_after)
    if args.idempotency_key is not None:
        selectors["idempotency_key"] = args.idempotency_key
    return selectors


def _hydrate_extension_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    """M-G hydrate options given on the command line; absent ones stay unset."""

    extension: dict[str, Any] = {}
    if args.section:
        extension["sections"] = tuple(args.section)
    if args.deadline_ms is not None:
        extension["deadline_ms"] = args.deadline_ms
    return extension


def _hydrate_exit_code(result: HydrationResult) -> int:
    """0 served, 1 failed, 2 deferred: a deadline expired and the result names
    what was not served (M-G). Without ``--deadline-ms`` a result is never deferred."""

    if result.status is OperationStatus.FAILED:
        return 1
    if result.status is OperationStatus.DEFERRED:
        return 2
    return 0


def _add_read_selector_arguments(parser: argparse.ArgumentParser) -> None:
    """``--author`` (the writing agent's id), ``--recorded-after`` (exclusive)
    and ``--idempotency-key`` (exact), on ``search`` and ``hydrate``."""

    parser.add_argument("--author", default=None)
    parser.add_argument("--recorded-after", default=None)
    parser.add_argument("--idempotency-key", default=None)


def _memory_class(value: str) -> MemoryClass:
    try:
        return resolve_memory_class(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _runtime(args: argparse.Namespace) -> MemoryRuntime:
    load_secrets_sync()
    return build_runtime(getattr(args, "config", None))


def _context(
    runtime: MemoryRuntime,
    args: argparse.Namespace,
    *,
    cwd: Path | None = None,
) -> tuple[GroupResolution, MemoryPrincipal]:
    resolution = resolve_group(
        cwd or Path.cwd(),
        explicit=getattr(args, "group_id", None),
        settings=runtime.settings,
    )
    principal = local_principal_for_resolution(runtime.settings, resolution)
    return resolution, principal


def _consent_from_args(
    args: argparse.Namespace,
    *,
    namespace: str,
    memory_class: MemoryClass,
    principal: MemoryPrincipal,
) -> ConsentGrant | None:
    subject_id = getattr(args, "consent_subject_id", None)
    purpose = getattr(args, "consent_purpose", None)
    description = getattr(args, "consent_evidence", None)
    supplied = [bool(subject_id), bool(purpose), bool(description)]
    if any(supplied) and not all(supplied):
        raise L9MemoryError(
            "consent-subject-id, consent-purpose, and consent-evidence must be supplied together"
        )
    if not any(supplied):
        return None
    return ConsentGrant(
        subject_id=str(subject_id),
        namespace=namespace,
        allowed_classes=(memory_class,),
        purpose=str(purpose),
        evidence=EvidenceRef(
            kind=EvidenceKind.EXPLICIT,
            description=str(description),
            source_id=getattr(args, "consent_source_id", None) or principal.audit_subject,
        ),
        granted_at=_parse_datetime(getattr(args, "consent_granted_at", None))
        or datetime.now(timezone.utc),
        expires_at=_parse_datetime(getattr(args, "consent_expires_at", None)),
    )


def cmd_health(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        report = runtime.service.health()
        _print(report)
        return 0 if report.status.value == "complete" else 1
    finally:
        runtime.close()


def cmd_readiness(args: argparse.Namespace) -> int:
    """Independent capability-family readiness and the aggregate verdict (ADR-097)."""

    import asyncio

    runtime = _runtime(args)

    async def probe_then_release() -> ReadinessReport:
        # One loop for the probe and the teardown: the Redis connections the
        # probe opened belong to it and are closed on it.
        try:
            return await runtime.readiness()
        finally:
            await runtime.active_memory.close()

    try:
        report = asyncio.run(probe_then_release())
        _print(report)
        return 0 if report.ready else 1
    finally:
        runtime.close()


def cmd_resolve(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution = resolve_group(
            Path.cwd(),
            explicit=getattr(args, "group_id", None),
            settings=runtime.settings,
        )
        _print(resolution)
        return 0 if resolution.group_id else 2
    finally:
        runtime.close()


def cmd_write(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        assertion = None
        if any((args.subject, args.predicate, args.object)):
            if not all((args.subject, args.predicate, args.object)):
                raise L9MemoryError("subject, predicate, and object must be provided together")
            assertion = MemoryAssertion(
                subject=args.subject, predicate=args.predicate, object=args.object
            )
        evidence = EvidenceRef(
            kind=EvidenceKind.EXPLICIT,
            description="operator supplied through l9-memory CLI",
            source_id=args.source_id,
        )
        request = MemoryWriteRequest(
            namespace=resolution.group_id,
            memory_class=args.kind,
            content=args.body,
            assertion=assertion,
            provenance=Provenance(
                source=args.source,
                source_id=args.source_id,
                source_agent_id=principal.agent_id,
                repository=_local_repository(args),
                session_id=os.environ.get("CURSOR_CONVERSATION_ID")
                or os.environ.get("L9_SESSION_ID"),
                tool="l9-memory write",
                extraction_method="direct-cli/v1",
                source_trust=args.source_trust,
            ),
            evidence=(evidence,),
            confidence=Confidence(score=args.confidence, evidence_count=1),
            valid_from=_parse_datetime(args.valid_from) or datetime.now(timezone.utc),
            valid_to=_parse_datetime(args.valid_to),
            tags=tuple(args.tag),
            idempotency_key=args.idempotency_key,
            supersedes=tuple(UUID(value) for value in args.supersedes),
            references=tuple(UUID(value) for value in args.references),
            consent=_consent_from_args(
                args,
                namespace=resolution.group_id,
                memory_class=args.kind,
                principal=principal,
            ),
            dry_run=args.dry_run,
        )
        receipt = runtime.service.write(principal, request)
        _print(receipt)
        return 0 if receipt.status.value not in {"rejected"} else 2
    finally:
        runtime.close()


def cmd_search(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        namespaces = tuple(args.namespace) if args.namespace else (resolution.group_id,)
        if args.include_workspace and runtime.settings.workspace_namespace not in namespaces:
            namespaces = (*namespaces, runtime.settings.workspace_namespace)
        request = MemorySearchRequest(
            query=args.query,
            namespaces=namespaces,
            memory_classes=tuple(args.memory_class),
            valid_at=_parse_datetime(args.valid_at) or datetime.now(timezone.utc),
            recorded_before=_parse_datetime(args.recorded_before),
            include_superseded=args.include_superseded,
            include_archived=args.include_archived,
            min_confidence=args.min_confidence,
            limit=args.limit,
            token_budget=args.token_budget,
            tags=tuple(args.tag),
            as_of=_parse_datetime(getattr(args, "as_of", None)),
            **_read_selector_kwargs(args),
        )
        receipt = runtime.service.search(principal, request)
        _print(receipt)
        return 0 if receipt.status.value != "failed" else 1
    finally:
        runtime.close()


def _list_request(args: argparse.Namespace, namespaces: tuple[str, ...]) -> MemoryListRequest:
    return MemoryListRequest(
        namespaces=namespaces,
        memory_classes=tuple(args.memory_class),
        tags=tuple(args.tag),
        include_superseded=args.include_superseded,
        include_archived=args.include_archived,
        include_quarantined=args.include_quarantined,
        limit=args.limit,
        cursor=args.cursor,
        **_read_selector_kwargs(args),
    )


def cmd_list(args: argparse.Namespace) -> int:
    """One page of ``memory.list`` (M-C2): enumeration, no query, no ranking."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        namespaces = tuple(args.namespace) if args.namespace else (resolution.group_id,)
        receipt = runtime.service.list_page(principal, _list_request(args, namespaces))
        _print(receipt)
        return 0
    finally:
        runtime.close()


def _write_export(bundle: Any, output: str) -> None:
    payload = bundle.model_dump_json(indent=2)
    if output == "-":
        sys.stdout.write(payload + "\n")
    else:
        Path(output).write_text(payload + "\n", encoding="utf-8")


def cmd_export(args: argparse.Namespace) -> int:
    """A sealed as-of export of authorized records (M-F, ADR-053)."""
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id and not args.namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        namespaces = tuple(args.namespace) if args.namespace else (resolution.group_id,)
        bundle = runtime.service.export_bundle(
            principal,
            ExportRequest(
                namespaces=namespaces,
                as_of=_parse_datetime(args.as_of),
                memory_classes=tuple(args.memory_class),
                tags=tuple(args.tag),
                max_records=args.max_records,
            ),
            signing_key=export_signing_key_from_env(),
        )
        _write_export(bundle, args.output)
        return 0
    finally:
        runtime.close()


def cmd_hydrate(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        namespaces = tuple(args.namespace) if args.namespace else (resolution.group_id,)
        result = runtime.service.hydrate(
            principal,
            HydrationRequest(
                task=args.task,
                namespaces=namespaces,
                entities=tuple(args.entity),
                topics=tuple(args.topic),
                memory_classes=tuple(args.memory_class),
                token_budget=args.token_budget,
                max_records=args.max_records,
                tags=tuple(args.tag),
                **_read_selector_kwargs(args),
                **_hydrate_extension_kwargs(args),
            ),
        )
        _print(result)
        return _hydrate_exit_code(result)
    finally:
        runtime.close()


def cmd_get(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        record = runtime.service.get(principal, UUID(args.record_id))
        if record is None:
            _print({"found": False, "record_id": args.record_id})
            return 2
        _print(record)
        return 0
    finally:
        runtime.close()


def cmd_stats(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _print(runtime.service.stats())
        return 0
    finally:
        runtime.close()


def cmd_conflicts(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        report = runtime.service.conflicts(principal, namespace)
        _print(report)
        return 2 if report.has_conflicts else 0
    finally:
        runtime.close()


def cmd_phase_lock(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        signature = (
            args.task_signature or hashlib.sha256(args.task.encode("utf-8")).hexdigest()[:32]
        )
        receipt = runtime.service.phase_lock(
            principal,
            PhaseLockRequest(
                namespace=namespace,
                task_signature=signature,
                ttl_seconds=args.ttl_seconds,
            ),
        )
        state_file = _mark_phase_lock_state(runtime, receipt)
        payload = receipt.model_dump(mode="json")
        payload["state_file"] = str(state_file)
        _print(payload)
        return 0 if receipt.granted else 2
    finally:
        runtime.close()


def cmd_verify_phase_lock(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        verification = runtime.service.verify_phase_lock(
            principal,
            namespace,
            args.task_signature,
        )
        _print(verification)
        return 0 if verification.valid else 2
    finally:
        runtime.close()


def cmd_close(args: argparse.Namespace) -> int:
    """Commit session-close state through MemoryService.close (ADR-082).

    Exit ``0`` only when a canonical close record is committed (or an
    idempotent replay names the one already committed). A dry run passes
    admission but commits nothing, so it exits ``3``; a failed or rejected
    close exits ``2``. Nothing here consults a projection: a projection
    outcome can never turn into a successful close.
    """

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        receipt = runtime.service.close(
            principal,
            CloseRequest(
                namespace=namespace,
                summary=args.summary,
                session_id=args.session_id
                or os.environ.get("CURSOR_CONVERSATION_ID")
                or os.environ.get("L9_SESSION_ID"),
                capsule_digest=args.capsule_digest,
                idempotency_key=args.idempotency_key,
                repository=_local_repository(args),
                dry_run=args.dry_run,
            ),
        )
        _print(receipt)
        if receipt.status is OperationStatus.COMPLETE:
            return 0
        if receipt.status is OperationStatus.PARTIAL and args.dry_run:
            return 3
        return 2
    finally:
        runtime.close()


def cli_command_names() -> tuple[str, ...]:
    """Every subcommand the parser registers, read from the parser itself."""

    parser = build_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return tuple(sorted(action.choices))
    return ()


def cmd_capabilities(args: argparse.Namespace) -> int:
    """Emit the control-plane capability receipt without touching a store."""

    del args
    from l9_graphite_memory.mcp_tools import canonical_tool_names

    _print(build_capabilities(cli_commands=cli_command_names(), mcp_tools=canonical_tool_names()))
    return 0


def cmd_lineage(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        replay = runtime.service.lineage(principal, namespace, UUID(args.record_id))
        _print(replay)
        return 0 if not replay.issues else 2
    finally:
        runtime.close()


def cmd_bootstrap(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        repo = Path(args.repo).expanduser().resolve()
        resolution, principal = _context(runtime, args, cwd=repo)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        bootstrapper = RepositoryBootstrapper(runtime.service)
        receipts = bootstrapper.bootstrap(
            principal,
            repo,
            namespace=namespace,
            dry_run=args.dry_run,
        )
        _print(
            {
                "namespace": namespace,
                "repo": str(repo),
                "dry_run": args.dry_run,
                "receipt_count": len(receipts),
                "receipts": [receipt.model_dump(mode="json") for receipt in receipts],
            }
        )
        return 0
    finally:
        runtime.close()


def cmd_import(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        ingestor = DocumentIngestor()
        requests = ingestor.requests(
            args.path,
            namespace=namespace,
            memory_class=args.memory_class,
            repository=args.repository,
            tags=tuple(args.tag),
            dry_run=args.dry_run,
        )
        receipts = [runtime.service.write(principal, request) for request in requests]
        _print(
            {
                "path": str(Path(args.path).expanduser().resolve()),
                "namespace": namespace,
                "chunks": len(requests),
                "dry_run": args.dry_run,
                "receipts": [receipt.model_dump(mode="json") for receipt in receipts],
            }
        )
        return 0
    finally:
        runtime.close()


def cmd_distill(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        source = Path(args.path).expanduser().resolve()
        resolution, principal = _context(runtime, args, cwd=source.parent)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        receipt = SourceDistiller(runtime.service).distill_path(
            principal,
            source,
            namespace=namespace,
            repository=args.repository,
            dry_run=args.dry_run,
        )
        _print(receipt)
        return 0 if receipt.status.value != "failed" else 2
    finally:
        runtime.close()


def _state_path(runtime: MemoryRuntime) -> Path:
    return _settings_state_path(runtime.settings)


def _settings_state_path(settings: MemorySettings) -> Path:
    conversation = (
        os.environ.get("CURSOR_CONVERSATION_ID") or os.environ.get("L9_SESSION_ID") or "default"
    )
    return settings.state_dir / f"{conversation}.json"


def _read_state(path: Path) -> GuardEvidence | None:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return GuardEvidence.model_validate(value)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _write_state(path: Path, state: GuardEvidence) -> None:
    """Atomically persist an ephemeral verification receipt cache."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _mark_phase_lock_state(runtime: MemoryRuntime, receipt: PhaseLockReceipt) -> Path:
    """Mirror a durable phase-lock receipt into the local verification cache."""

    return _mark_phase_lock_state_in(runtime.settings, receipt)


def _mark_phase_lock_state_in(settings: MemorySettings, receipt: PhaseLockReceipt) -> Path:
    """Mirror a phase-lock receipt, local or remote, into the verification cache."""

    path = _settings_state_path(settings)
    current = _read_state(path) or GuardEvidence(namespace=receipt.namespace)
    state = current.model_copy(
        update={
            "schema_version": 3,
            "namespace": receipt.namespace,
            "task_signature": receipt.task_signature,
            "phase_lock_granted": receipt.granted,
            "phase_lock_task_signature": receipt.task_signature,
            "phase_lock_expires_at": receipt.expires_at,
        }
    )
    _write_state(path, state)
    return path


def cmd_inject(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        result = runtime.service.hydrate(
            principal,
            HydrationRequest(
                task=args.task,
                namespaces=(resolution.group_id,),
                token_budget=args.token_budget,
                max_records=args.max_records,
            ),
        )
        task_signature = hashlib.sha256(args.task.encode("utf-8")).hexdigest()[:32]
        path = _state_path(runtime)
        state = GuardEvidence(
            namespace=resolution.group_id,
            hydrated_at=result.created_at,
            hydration_digest=result.result_digest,
            hydration_status=result.status.value,
            task_signature=task_signature,
            verified_task_signatures=(task_signature,) if result.status.value != "failed" else (),
            ttl_minutes=runtime.settings.gate_ttl_minutes,
        )
        _write_state(path, state)
        _print({"state_file": str(path), "hydration": result.model_dump(mode="json")})
        return 0 if result.status.value != "failed" else 1
    finally:
        runtime.close()


def cmd_autoseed_check(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            return 2
        receipt = runtime.service.search(
            principal,
            MemorySearchRequest(
                query="repository architecture manifest",
                namespaces=(namespace,),
                limit=5,
            ),
        )
        seeded = any("bootstrap" in hit.record.tags for hit in receipt.hits)
        _print(
            {
                "seeded": seeded,
                "namespace": namespace,
                "matching_records": len(receipt.hits),
            }
        )
        return 0 if seeded else 2
    finally:
        runtime.close()


def cmd_prune(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        # --dry-run always wins over --apply: a preview flag must never archive.
        receipt = runtime.service.apply_retention(
            principal, namespace, apply=args.apply and not args.dry_run
        )
        _print(receipt)
        return 0
    finally:
        runtime.close()


def cmd_rebuild_projection(args: argparse.Namespace) -> int:
    """Re-project active records that have no live projection link."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        receipt = runtime.service.rebuild_projection(
            principal,
            namespace,
            apply=args.apply,
            limit=args.limit,
            reason=args.reason,
            target=args.target,
        )
        _print(receipt)
        return 0
    finally:
        runtime.close()


def cmd_release_legacy_projection(args: argparse.Namespace) -> int:
    """Release legacy projection copies after their retained store is destroyed."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        receipt = runtime.service.release_legacy_projection_copies(
            principal,
            namespace,
            store_destruction_reference=args.store_destruction_reference,
            apply=args.apply,
            reason=args.reason,
        )
        _print(receipt)
        return 0
    finally:
        runtime.close()


def cmd_record_graph_cutover(args: argparse.Namespace) -> int:
    """Record a graph projection cutover and its rollback window (GI-090, ADR-093)."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        fingerprint: str | None = None
        capabilities: tuple[str, ...] = ()
        if runtime.graph_service is not None:
            report = runtime.graph_service.capability_report(refresh=True)
            fingerprint = report.backend.get("schema_fingerprint")
            capabilities = report.capabilities
        receipt = runtime.service.record_graph_cutover(
            principal,
            namespace,
            previous_binding=args.previous_binding,
            new_binding=args.new_binding,
            change_reference=args.change_reference,
            rollback_window=timedelta(hours=args.rollback_window_hours),
            apply=args.apply,
            schema_fingerprint=fingerprint,
            graph_capabilities=capabilities,
            reason=args.reason,
        )
        _print(receipt)
        return 0
    finally:
        runtime.close()


def cmd_graph_cutover_status(args: argparse.Namespace) -> int:
    """List recorded graph cutovers for a namespace and whether release is open."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        # Authorized like recording: receipts name bindings and actors.
        cutovers = runtime.service.graph_cutovers(principal, namespace)
        latest = cutovers[-1] if cutovers else None
        now = runtime.service.clock.now()
        _print(
            {
                "namespace": namespace,
                "cutovers": [receipt.model_dump(mode="json") for receipt in cutovers],
                "latest_receipt_id": str(latest.receipt_id) if latest else None,
                "rollback_window_ends_at": (
                    latest.rollback_window_ends_at.isoformat() if latest else None
                ),
                "legacy_release_open": latest is not None and now >= latest.rollback_window_ends_at,
            }
        )
        return 0
    finally:
        runtime.close()


def cmd_maintain(args: argparse.Namespace) -> int:
    """Run scheduled canonical-memory maintenance for one namespace, or for all granted.

    ``--all-granted`` runs every concrete namespace the principal holds a MAINTAIN
    grant for (``L9_MEMORY_LOCAL_MAINTAIN_NAMESPACES``) and prints one compact JSON
    receipt per line (JSON Lines), so a scheduler needs no shell loop. Exit 2 when
    any run reports a failure; a principal with no concrete MAINTAIN grant is
    refused rather than reported clean.

    ``L9_MEMORY_MAINTENANCE_NAMESPACES``, when set, is an optional narrowing
    override. A name it adds that the principal was not granted refuses the run
    before any namespace is maintained. A blank value maintains every concrete grant.
    """

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if args.all_granted:
            namespaces = tuple(
                namespace
                for namespace in principal.maintain_namespaces
                if namespace and not any(character in namespace for character in "*?[]")
            )
            if not namespaces:
                raise L9MemoryError("--all-granted: the principal holds no concrete MAINTAIN grant")
            override = tuple(
                part.strip()
                for part in os.environ.get("L9_MEMORY_MAINTENANCE_NAMESPACES", "").split(",")
                if part.strip()
            )
            if override:
                # The override is a narrowing request. It is not a grant.
                granted = set(namespaces)
                widened = tuple(name for name in override if name not in granted)
                if widened:
                    raise L9MemoryError(
                        "--all-granted: L9_MEMORY_MAINTENANCE_NAMESPACES widens "
                        "authorization: " + ", ".join(widened)
                    )
                requested = set(override)
                namespaces = tuple(namespace for namespace in namespaces if namespace in requested)
                if not namespaces:
                    raise L9MemoryError(
                        "--all-granted: L9_MEMORY_MAINTENANCE_NAMESPACES matches "
                        "no concrete MAINTAIN grant"
                    )
        else:
            namespace = args.group_id or resolution.group_id
            if not namespace:
                raise L9MemoryError(resolution.error or "namespace is unresolved")
            namespaces = (namespace,)
        operations = (
            tuple(MaintenanceOperation(value) for value in args.operation)
            if args.operation
            else ALL_MAINTENANCE_OPERATIONS
        )
        reviewer = None
        provider_spec = runtime.settings.quarantine_review_provider
        if provider_spec:
            reviewer = EvidenceBoundProviderReviewer(load_review_provider(provider_spec))
        service = MaintenanceService(runtime.service, reviewer=reviewer)
        failed = False
        for namespace in namespaces:
            request = MaintenanceRequest(
                namespace=namespace,
                operations=operations,
                max_records=args.max_records,
                max_actions=args.max_actions,
                dry_run=not args.apply,
                reason=args.reason,
            )
            receipt = service.run(principal, request)
            if args.all_granted:
                # JSON Lines: one compact receipt per namespace, so a scheduler
                # (and the deploy receipt that carries this output) parses each.
                sys.stdout.write(
                    json.dumps(receipt.model_dump(mode="json"), sort_keys=True, default=str) + "\n"
                )
            else:
                _print(receipt)
            failed = failed or bool(receipt.failures)
        return 2 if failed else 0
    finally:
        runtime.close()


def cmd_synthesize_procedures(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        namespace = args.group_id or resolution.group_id
        if not namespace:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        worker = ProceduralSynthesisWorker(
            runtime.service,
            PatternProceduralSynthesizer(
                runtime.service.store,
                minimum_support=args.minimum_support,
            ),
        )
        report = worker.run(
            principal,
            namespace=namespace,
            source_record_ids=tuple(UUID(value) for value in args.source_record_id),
            dry_run=args.dry_run,
        )
        _print(report)
        return 0
    finally:
        runtime.close()


def cmd_promote(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        record_id = UUID(args.record_id)
        record = runtime.service.get(principal, record_id)
        if record is None:
            raise L9MemoryError(f"record not found: {record_id}")
        receipt = runtime.service.promote(
            principal,
            PromotionRequest(
                record_id=record_id,
                target_class=args.target_class,
                explicit_confirmation=args.explicit_confirmation,
                governance_approval=args.governance_approval,
                test_success_count=args.test_success_count,
                supporting_record_ids=tuple(UUID(value) for value in args.supporting_record_id),
                consent=_consent_from_args(
                    args,
                    namespace=record.namespace,
                    memory_class=args.target_class,
                    principal=principal,
                ),
                reason=args.reason,
            ),
        )
        _print(receipt)
        return 0
    finally:
        runtime.close()


def cmd_delete(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        receipt = runtime.service.delete(
            principal,
            DeletionRequest(
                record_id=UUID(args.record_id),
                reason=args.reason,
                verification_reference=args.verification_reference,
                dry_run=args.dry_run,
            ),
        )
        _print(receipt)
        return 0 if receipt.status.value in {"complete", "pending_projection"} else 2
    finally:
        runtime.close()


def cmd_outbox_run(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        worker = OutboxWorker(runtime.service.store, runtime.service.projections, runtime.settings)
        _print(worker.run_once())
        return 0
    finally:
        runtime.close()


def cmd_drain_legacy_write_queue(args: argparse.Namespace) -> int:
    """Drain a queue left behind by the retired deferred-ingestion release."""

    runtime = _runtime(args)
    try:
        resolution, principal = _context(runtime, args)
        if not resolution.group_id:
            raise L9MemoryError(resolution.error or "namespace is unresolved")
        drain = LegacyWriteQueueDrain(runtime.settings.state_dir / LEGACY_QUEUE_DIRNAME)
        report = drain.drain(
            runtime.service,
            principal,
            apply=not args.dry_run,
            limit=args.limit,
        )
        _print(report)
        return 0 if report.drained_cleanly else 2
    finally:
        runtime.close()


def cmd_client(args: argparse.Namespace) -> int:
    if args.client_target != "cursor":
        raise ValueError(f"unsupported client target: {args.client_target}")
    path = Path(args.path) if args.path else None
    transport = resolve_transport(getattr(args, "transport", None))
    configurator = CursorClientConfigurator(path, interpreter=args.interpreter, transport=transport)
    action = args.cursor_action
    if action == "inspect":
        _print(configurator.inspect())
        return 0
    if action == "install":
        receipt = configurator.install(dry_run=args.dry_run)
        _print(receipt)
        return 0 if receipt.status != ClientConfigStatus.BLOCKED else 1
    if action == "uninstall":
        restore = Path(args.restore_backup) if args.restore_backup else None
        receipt = configurator.uninstall(dry_run=args.dry_run, restore_backup=restore)
        _print(receipt)
        return 0 if receipt.status != ClientConfigStatus.BLOCKED else 1
    if action == "status":
        receipt = configurator.status()
        _print(receipt)
        return 0 if receipt.status != ClientConfigStatus.BLOCKED else 1
    if action == "verify":
        # Verify proves what is on disk when a config exists: an explicit
        # --path always, the default path when it already carries the entry.
        # Only a fresh machine with no config falls back to the generated
        # entry, and the receipt's argv_source says which one ran.
        target = path or default_cursor_config_path()
        # A remote entry is never "proved" by launching anything locally.
        if path is not None or (target.is_file() and not target.is_symlink()):
            probe = probe_installed_entry(target, timeout_seconds=args.timeout)
        elif transport is ManagedTransport.HTTP:
            probe = remote_entry_not_probed()
        else:
            probe = probe_generated_server(
                interpreter=args.interpreter, timeout_seconds=args.timeout
            )
        _print(probe)
        return 0 if probe.status == ClientConfigStatus.COMPLETE else 1
    raise ValueError(f"unsupported cursor action: {action}")


def _read_json_payload(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "file", None):
        value = json.loads(Path(args.file).read_text(encoding="utf-8"))
    else:
        raw = sys.stdin.read()
        if not raw.strip():
            raise L9MemoryError("JSON payload required on stdin or --file")
        value = json.loads(raw)
    if not isinstance(value, dict):
        raise L9MemoryError("JSON payload must be an object")
    return value


def cmd_ingest_governed_candidate(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        result = GeneratedDataService(runtime.service).ingest_governed_candidate(
            principal, _read_json_payload(args)
        )
        _print(result)
        return 0 if result.status.value != "rejected" else 7
    finally:
        runtime.close()


def cmd_record_reuse(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        result = GeneratedDataService(runtime.service).record_reuse(
            principal, _read_json_payload(args)
        )
        _print(result)
        return 0 if result.status.value != "rejected" else 7
    finally:
        runtime.close()


def cmd_invalidate_source(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        result = GeneratedDataService(runtime.service).invalidate_by_source(
            principal, _read_json_payload(args)
        )
        _print(result)
        return 0 if result.status.value != "rejected" else 7
    finally:
        runtime.close()


def cmd_generated_data_capabilities(args: argparse.Namespace) -> int:
    del args
    _print(GeneratedDataService.generated_data_capabilities())
    return 0


def cmd_ingest_topology_plan(args: argparse.Namespace) -> int:
    """Admit an l9-constellation-topology publication plan through MemoryService.

    Preflight is the default: the whole plan and its topology binding are
    validated and every eligible candidate runs through MemoryService with
    ``dry_run=True``, committing nothing. ``--apply`` executes the eligible
    candidates for real. The principal comes from this runtime's configured
    settings — never from the plan payload.
    """
    plan_path = Path(args.plan)
    plan_bundle_root = plan_path if plan_path.is_dir() else plan_path.parent
    plan_bundle = load_verified_bundle(plan_bundle_root)
    plan = load_publication_plan(plan_bundle)
    topology_bundle = load_verified_bundle(Path(args.topology_bundle))
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        receipt = execute_topology_publication(
            plan=plan,
            topology_bundle=topology_bundle,
            principal=principal,
            memory_service=runtime.service,
            mode="apply" if args.apply else "preflight",
        )
        sys.stdout.write(
            json.dumps(
                receipt.model_dump(mode="json"),
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        return 0
    finally:
        runtime.close()


def cmd_search_context(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        result = GeneratedDataService(runtime.service).search_context(
            principal, _read_json_payload(args)
        )
        _print(result)
        return 0 if result.get("available") else 1
    finally:
        runtime.close()


def cmd_hydrate_context(args: argparse.Namespace) -> int:
    runtime = _runtime(args)
    try:
        _, principal = _context(runtime, args)
        result = GeneratedDataService(runtime.service).hydrate_context(
            principal, _read_json_payload(args)
        )
        _print(result)
        return 0 if result.get("available") else 1
    finally:
        runtime.close()


# -- remote control plane (ADR-082 amendment, 2026-10-16) --------------------
#
# With a remote URL selected, a lifecycle command reaches the hosted
# MemoryService as the signed agent through RemoteMemoryClient and prints the
# same receipt with the same exit code the local command would. No local store
# is opened, and every command outside the table below is refused rather than
# served locally: a consumer that selected the hosted service must never be
# answered by a different one.


def _remote_settings(args: argparse.Namespace) -> MemorySettings:
    """Local settings for namespace resolution and the state cache; no store."""

    return load_settings(getattr(args, "config", None))


def _remote_namespace(args: argparse.Namespace, settings: MemorySettings) -> str:
    """The namespace this command addresses; the server decides if it may."""

    resolution = resolve_group(
        Path.cwd(), explicit=getattr(args, "group_id", None), settings=settings
    )
    if not resolution.group_id:
        raise L9MemoryError(resolution.error or "namespace is unresolved")
    return resolution.group_id


_REPOSITORY_HELP = (
    "repository the record is about, as owner/name (ADR-111); required on the hosted "
    "door, defaulting to the repository the resolved namespace belongs to"
)


def _corpus_repository(namespace: str) -> str | None:
    """``owner/name`` of the corpus member writing (or once writing) *namespace*."""

    try:
        corpus = load_repository_corpus()
    except RepositoryCorpusError:
        return None
    for member in corpus.members:
        if namespace == member.namespace or namespace in member.legacy_namespaces:
            return member.coordinate.canonical
    return None


def _local_repository(args: argparse.Namespace) -> str | None:
    """``--repository`` for an in-process write or close (ADR-111).

    The operator path may omit it, so an absent flag stays ``None``. A given
    value is normalized to owner/name or refused, never silently dropped.
    """

    explicit = getattr(args, "repository", None)
    if not explicit:
        return None
    try:
        return require_repository(explicit)
    except ValueError as exc:
        raise L9MemoryError(str(exc)) from exc


def _remote_repository(args: argparse.Namespace, namespace: str) -> str:
    """The ``repository`` a hosted write or close carries (ADR-111).

    ``--repository`` when given; else the corpus member the resolved namespace
    belongs to. Refused here, before the call, when neither resolves: the
    hosted door would refuse it anyway.
    """

    explicit = getattr(args, "repository", None)
    if explicit:
        try:
            return require_repository(explicit)
        except ValueError as exc:
            raise L9MemoryError(str(exc)) from exc
    derived = _corpus_repository(namespace)
    if derived is None:
        raise L9MemoryError(
            f"repository is required (owner/name, for example Quantum-L9/l9-graphiti-memory): "
            f"records in the {ORG_NAMESPACE} organization namespace are told apart by "
            f"provenance.repository (ADR-111), and namespace {namespace!r} maps to no "
            "repository in the corpus projection; pass --repository"
        )
    return derived


def _remote_health(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    del args
    report = client.health()
    _print(report)
    return 0 if report.status.value == "complete" else 1


def _remote_capabilities(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    del args
    _print(client.capabilities())
    return 0


def _remote_resolve(args: argparse.Namespace, client: RemoteMemoryClient | None) -> int:
    del client
    settings = _remote_settings(args)
    resolution = resolve_group(
        Path.cwd(), explicit=getattr(args, "group_id", None), settings=settings
    )
    _print(resolution)
    return 0 if resolution.group_id else 2


def _remote_search(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    settings = _remote_settings(args)
    namespaces = tuple(args.namespace) or (_remote_namespace(args, settings),)
    if args.include_workspace and settings.workspace_namespace not in namespaces:
        namespaces = (*namespaces, settings.workspace_namespace)
    receipt = client.search(
        MemorySearchRequest(
            query=args.query,
            namespaces=namespaces,
            memory_classes=tuple(args.memory_class),
            valid_at=_parse_datetime(args.valid_at) or datetime.now(timezone.utc),
            recorded_before=_parse_datetime(args.recorded_before),
            include_superseded=args.include_superseded,
            include_archived=args.include_archived,
            min_confidence=args.min_confidence,
            limit=args.limit,
            token_budget=args.token_budget,
            tags=tuple(args.tag),
            as_of=_parse_datetime(getattr(args, "as_of", None)),
            **_read_selector_kwargs(args),
        )
    )
    _print(receipt)
    return 0 if receipt.status.value != "failed" else 1


def _remote_list(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    settings = _remote_settings(args)
    namespaces = tuple(args.namespace) or (_remote_namespace(args, settings),)
    _print(client.list_page(_list_request(args, namespaces)))
    return 0


def _remote_hydrate(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    settings = _remote_settings(args)
    namespaces = tuple(args.namespace) or (_remote_namespace(args, settings),)
    result = client.hydrate(
        HydrationRequest(
            task=args.task,
            namespaces=namespaces,
            entities=tuple(args.entity),
            topics=tuple(args.topic),
            memory_classes=tuple(args.memory_class),
            token_budget=args.token_budget,
            max_records=args.max_records,
            tags=tuple(args.tag),
            **_read_selector_kwargs(args),
            **_hydrate_extension_kwargs(args),
        )
    )
    _print(result)
    return _hydrate_exit_code(result)


def _remote_get(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    record = client.get(UUID(args.record_id))
    if record is None:
        _print({"found": False, "record_id": args.record_id})
        return 2
    _print(record)
    return 0


def _remote_conflicts(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    report = client.conflicts(_remote_namespace(args, _remote_settings(args)))
    _print(report)
    return 2 if report.has_conflicts else 0


def _remote_phase_lock(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    settings = _remote_settings(args)
    signature = args.task_signature or hashlib.sha256(args.task.encode("utf-8")).hexdigest()[:32]
    receipt = client.phase_lock(
        PhaseLockRequest(
            namespace=_remote_namespace(args, settings),
            task_signature=signature,
            ttl_seconds=args.ttl_seconds,
        )
    )
    state_file = _mark_phase_lock_state_in(settings, receipt)
    payload = receipt.model_dump(mode="json")
    payload["state_file"] = str(state_file)
    _print(payload)
    return 0 if receipt.granted else 2


def _remote_verify_phase_lock(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    verification = client.verify_phase_lock(
        _remote_namespace(args, _remote_settings(args)), args.task_signature
    )
    _print(verification)
    return 0 if verification.valid else 2


def _remote_close(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    namespace = _remote_namespace(args, _remote_settings(args))
    receipt = client.close(
        CloseRequest(
            namespace=namespace,
            repository=_remote_repository(args, namespace),
            summary=args.summary,
            session_id=args.session_id
            or os.environ.get("CURSOR_CONVERSATION_ID")
            or os.environ.get("L9_SESSION_ID"),
            capsule_digest=args.capsule_digest,
            idempotency_key=args.idempotency_key,
            dry_run=args.dry_run,
        )
    )
    _print(receipt)
    if receipt.status is OperationStatus.COMPLETE:
        return 0
    if receipt.status is OperationStatus.PARTIAL and args.dry_run:
        return 3
    return 2


def _remote_write(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    """``write`` as ``memory.ingest``: the operator form of the ingest operation.

    Provenance on the remote door is derived by the server from the verified
    agent (ADR-098): ``--source`` and the session id are local labels the
    contract carries no field for, so they are not sent.
    """

    if any((args.subject, args.predicate, args.object)) and not all(
        (args.subject, args.predicate, args.object)
    ):
        raise L9MemoryError("subject, predicate, and object must be provided together")
    consent_fields = (args.consent_subject_id, args.consent_purpose, args.consent_evidence)
    if any(consent_fields) and not all(consent_fields):
        raise L9MemoryError(
            "consent-subject-id, consent-purpose, and consent-evidence must be supplied together"
        )
    # One instant for both defaults: consent issued by this invocation covers
    # a fact valid from this invocation, and nothing earlier.
    invoked_at = datetime.now(timezone.utc)
    namespace = _remote_namespace(args, _remote_settings(args))
    arguments: dict[str, Any] = {
        "namespace": namespace,
        "repository": _remote_repository(args, namespace),
        "content": args.body,
        "memory_class": args.kind.value,
        "confidence": args.confidence,
        "source_trust": args.source_trust,
        "valid_from": (_parse_datetime(args.valid_from) or invoked_at).isoformat(),
        "tags": list(args.tag),
        "supersedes": [str(UUID(value)) for value in args.supersedes],
        "references": [str(UUID(value)) for value in args.references],
        "dry_run": args.dry_run,
    }
    optional = {
        "subject": args.subject,
        "predicate": args.predicate,
        "object": args.object,
        "source_id": args.source_id,
        "idempotency_key": args.idempotency_key,
        "valid_to": args.valid_to,
    }
    arguments.update({key: value for key, value in optional.items() if value})
    if all(consent_fields):
        consent: dict[str, Any] = {
            "subject_id": args.consent_subject_id,
            "purpose": args.consent_purpose,
            "evidence_description": args.consent_evidence,
            "allowed_classes": [args.kind.value],
            # The server requires the issue time (it never assumes one); a
            # consent recorded without --consent-granted-at was granted now.
            "granted_at": (
                _parse_datetime(getattr(args, "consent_granted_at", None)) or invoked_at
            ).isoformat(),
        }
        if args.consent_source_id:
            consent["source_id"] = args.consent_source_id
        if args.consent_expires_at:
            consent["expires_at"] = args.consent_expires_at
        arguments["consent"] = consent
    receipt = client.ingest(arguments)
    _print(receipt)
    return 0 if receipt.status.value not in {"rejected"} else 2


def _remote_ingest_governed_candidate(args: argparse.Namespace, client: RemoteMemoryClient) -> int:
    result = client.ingest_governed_candidate(_read_json_payload(args))
    _print(result)
    return 0 if result.status.value != "rejected" else 7


def _remote_export(args: argparse.Namespace, client: Any) -> int:
    bundle = client.export_bundle(
        ExportRequest(
            namespaces=tuple(args.namespace),
            as_of=_parse_datetime(args.as_of),
            memory_classes=tuple(args.memory_class),
            tags=tuple(args.tag),
            max_records=args.max_records,
        )
    )
    _write_export(bundle, args.output)
    return 0


#: Commands served by the remote control plane: the ADR-082 lifecycle set
#: (``write`` is the CLI form of ``ingest``) and the local ``resolve``.
REMOTE_COMMANDS: dict[str, Callable[[argparse.Namespace, Any], int]] = {
    "resolve": _remote_resolve,
    "health": _remote_health,
    "capabilities": _remote_capabilities,
    "hydrate": _remote_hydrate,
    "search": _remote_search,
    "list": _remote_list,
    "export": _remote_export,
    "get": _remote_get,
    "write": _remote_write,
    "ingest-governed-candidate": _remote_ingest_governed_candidate,
    "close": _remote_close,
    "conflicts": _remote_conflicts,
    "phase-lock": _remote_phase_lock,
    "verify-phase-lock": _remote_verify_phase_lock,
}


def _run_remote(args: argparse.Namespace, url: str) -> int:
    handler = REMOTE_COMMANDS.get(args.command)
    if handler is None:
        raise RemoteMemoryError(
            RemoteFailureKind.UNSUPPORTED_REMOTELY,
            REMOTE_BLOCKED_OPERATIONS.get(
                args.command,
                f"l9-memory {args.command} is not served by the remote control plane; "
                "unset the remote URL to run it against a local runtime",
            ),
        )
    # Before the credentials are read: they may be among the secrets it loads.
    load_secrets_sync()
    if args.command == "resolve":
        return handler(args, None)
    return handler(args, RemoteMemoryClient.from_environment(url))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="L9 contract-governed memory")
    parser.add_argument("--config", default=None, help="Optional YAML settings file")
    parser.add_argument(
        "--remote-url",
        default=None,
        help=(
            "Hosted memory server (memory-remote-mcp/v1). Overrides L9_MEMORY_REMOTE_URL. "
            "When set, lifecycle commands run there as the signed agent and every other "
            "command is refused; nothing falls back to a local store."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health")
    sub.add_parser("readiness")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("--group-id", default=None)

    write = sub.add_parser("write")
    write.add_argument("body")
    write.add_argument(
        "--kind",
        type=_memory_class,
        # A string, so argparse runs it through the type like a supplied value.
        # The enum member itself was str()-ed into "MemoryClass.OBSERVATION"
        # and refused, so ``write`` without --kind never worked.
        default=MemoryClass.OBSERVATION.value,
        # Generated from the one vocabulary table, so this help text cannot
        # describe a mapping the resolver does not perform.
        help=(
            f"memory class; one of {', '.join(known_class_spellings())} "
            f"(aliases: {alias_summary()})"
        ),
    )
    write.add_argument("--group-id", default=None)
    write.add_argument("--repository", default=None, help=_REPOSITORY_HELP)
    write.add_argument("--subject", default=None)
    write.add_argument("--predicate", default=None)
    write.add_argument("--object", default=None)
    write.add_argument("--source", default="cli")
    write.add_argument("--source-id", default=None)
    write.add_argument("--source-trust", type=float, default=1.0)
    write.add_argument("--confidence", type=float, default=1.0)
    write.add_argument("--valid-from", default=None)
    write.add_argument("--valid-to", default=None)
    write.add_argument("--idempotency-key", default=None)
    write.add_argument("--supersedes", action="append", default=[])
    write.add_argument("--references", action="append", default=[])
    write.add_argument("--tag", action="append", default=[])
    write.add_argument("--consent-subject-id", default=None)
    write.add_argument("--consent-purpose", default=None)
    write.add_argument("--consent-evidence", default=None)
    write.add_argument("--consent-source-id", default=None)
    write.add_argument("--consent-granted-at", default=None)
    write.add_argument("--consent-expires-at", default=None)
    write.add_argument("--dry-run", action="store_true")

    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--group-id", default=None)
    search.add_argument("--namespace", action="append", default=[])
    search.add_argument("--memory-class", type=_memory_class, action="append", default=[])
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--token-budget", type=int, default=None)
    search.add_argument("--valid-at", default=None)
    search.add_argument("--recorded-before", default=None)
    # M-E as-of read (canonicalization v3 when given).
    search.add_argument("--as-of", default=None)
    search.add_argument("--min-confidence", type=float, default=0.0)
    search.add_argument("--include-superseded", action="store_true")
    search.add_argument("--include-archived", action="store_true")
    search.add_argument("--include-workspace", action="store_true")
    search.add_argument("--tag", action="append", default=[])
    _add_read_selector_arguments(search)

    listing = sub.add_parser("list")
    listing.add_argument("--group-id", default=None)
    listing.add_argument("--namespace", action="append", default=[])
    listing.add_argument("--memory-class", type=_memory_class, action="append", default=[])
    listing.add_argument("--tag", action="append", default=[])
    listing.add_argument("--include-superseded", action="store_true")
    listing.add_argument("--include-archived", action="store_true")
    listing.add_argument("--include-quarantined", action="store_true")
    listing.add_argument("--limit", type=int, default=LIST_DEFAULT_LIMIT)
    listing.add_argument("--cursor", default=None)
    _add_read_selector_arguments(listing)

    export_parser = sub.add_parser("export")
    export_parser.add_argument("--group-id", default=None)
    export_parser.add_argument("--namespace", action="append", default=[])
    export_parser.add_argument("--memory-class", type=_memory_class, action="append", default=[])
    export_parser.add_argument("--tag", action="append", default=[])
    export_parser.add_argument(
        "--as-of", default=None, help="Transaction time (ISO 8601); default: now"
    )
    export_parser.add_argument("--max-records", type=int, default=10_000)
    export_parser.add_argument(
        "--output", default="-", help="Bundle JSON path, or - for stdout (default)"
    )
    hydrate = sub.add_parser("hydrate")
    hydrate.add_argument("task")
    hydrate.add_argument("--group-id", default=None)
    hydrate.add_argument("--namespace", action="append", default=[])
    hydrate.add_argument("--entity", action="append", default=[])
    hydrate.add_argument("--topic", action="append", default=[])
    hydrate.add_argument("--memory-class", type=_memory_class, action="append", default=[])
    hydrate.add_argument("--token-budget", type=int, default=1_200)
    hydrate.add_argument("--max-records", type=int, default=40)
    hydrate.add_argument("--tag", action="append", default=[])
    _add_read_selector_arguments(hydrate)
    hydrate.add_argument(
        "--section",
        type=_memory_class,
        action="append",
        default=[],
        help="Memory class to return as a section (repeatable); only these are searched",
    )
    hydrate.add_argument(
        "--deadline-ms",
        type=int,
        default=None,
        help="Cooperative deadline; on expiry the result is deferred with what was served",
    )

    get_record = sub.add_parser("get")
    get_record.add_argument("record_id")
    get_record.add_argument("--group-id", default=None)

    sub.add_parser("stats")

    conflicts = sub.add_parser("conflicts")
    conflicts.add_argument("--group-id", default=None)

    phase_lock = sub.add_parser("phase-lock")
    phase_lock.add_argument("task", nargs="?", default="phase lock")
    phase_lock.add_argument("--group-id", default=None)
    phase_lock.add_argument("--task-signature", default=None)
    phase_lock.add_argument("--ttl-seconds", type=int, default=1_800)

    verify_lock = sub.add_parser("verify-phase-lock")
    verify_lock.add_argument("task_signature")
    verify_lock.add_argument("--group-id", default=None)

    close = sub.add_parser("close", help="Commit session-close state through MemoryService")
    close.add_argument("--summary", required=True)
    close.add_argument("--group-id", "--namespace", dest="group_id", default=None)
    close.add_argument("--session-id", default=None)
    close.add_argument("--capsule-digest", default=None)
    close.add_argument("--idempotency-key", default=None)
    close.add_argument("--dry-run", action="store_true")
    close.add_argument("--repository", default=None, help=_REPOSITORY_HELP)

    sub.add_parser("capabilities", help="Control-plane capability receipt (no store access)")

    lineage = sub.add_parser("lineage")
    lineage.add_argument("record_id")
    lineage.add_argument("--group-id", default=None)

    bootstrap = sub.add_parser("bootstrap")
    bootstrap.add_argument("--repo", default=".")
    bootstrap.add_argument("--group-id", default=None)
    bootstrap.add_argument("--dry-run", action="store_true")

    import_parser = sub.add_parser("import")
    import_parser.add_argument("path")
    import_parser.add_argument("--group-id", default=None)
    import_parser.add_argument(
        "--memory-class", type=_memory_class, default=MemoryClass.OBSERVATION.value
    )
    import_parser.add_argument("--repository", default=None)
    import_parser.add_argument("--tag", action="append", default=[])
    import_parser.add_argument("--dry-run", action="store_true")

    distill = sub.add_parser("distill")
    distill.add_argument("path")
    distill.add_argument("--group-id", default=None)
    distill.add_argument("--repository", default=None)
    distill.add_argument("--dry-run", action="store_true")

    inject = sub.add_parser("inject")
    inject.add_argument("task", nargs="?", default="session start")
    inject.add_argument("--group-id", default=None)
    inject.add_argument("--token-budget", type=int, default=1_200)
    inject.add_argument("--max-records", type=int, default=40)

    autoseed = sub.add_parser("autoseed-check")
    autoseed.add_argument("--group-id", default=None)

    prune = sub.add_parser("prune")
    prune.add_argument("--group-id", default=None)
    prune.add_argument("--apply", action="store_true")
    prune.add_argument("--dry-run", action="store_true")

    promote = sub.add_parser("promote")
    promote.add_argument("record_id")
    promote.add_argument("target_class", type=_memory_class)
    promote.add_argument("reason")
    promote.add_argument("--group-id", default=None)
    promote.add_argument("--explicit-confirmation", action="store_true")
    promote.add_argument("--governance-approval", action="store_true")
    promote.add_argument("--test-success-count", type=int, default=0)
    promote.add_argument("--supporting-record-id", action="append", default=[])
    promote.add_argument("--consent-subject-id", default=None)
    promote.add_argument("--consent-purpose", default=None)
    promote.add_argument("--consent-evidence", default=None)
    promote.add_argument("--consent-source-id", default=None)
    promote.add_argument("--consent-expires-at", default=None)

    delete = sub.add_parser("delete")
    delete.add_argument("record_id")
    delete.add_argument("reason")
    delete.add_argument("verification_reference")
    delete.add_argument("--group-id", default=None)
    delete.add_argument("--dry-run", action="store_true")

    synthesize = sub.add_parser("synthesize-procedures")
    synthesize.add_argument("--group-id", default=None)
    synthesize.add_argument("--source-record-id", action="append", required=True)
    synthesize.add_argument("--minimum-support", type=int, default=3)
    synthesize.add_argument("--dry-run", action="store_true")

    maintain = sub.add_parser("maintain")
    maintain_target = maintain.add_mutually_exclusive_group()
    maintain_target.add_argument("--group-id", default=None)
    maintain_target.add_argument(
        "--all-granted",
        action="store_true",
        help="maintain every concrete namespace the principal holds a MAINTAIN grant for",
    )
    maintain.add_argument(
        "--operation",
        action="append",
        choices=[item.value for item in MaintenanceOperation],
        default=None,
        help="restrict the run to specific operations (repeatable)",
    )
    maintain.add_argument("--max-records", type=int, default=5_000)
    maintain.add_argument("--max-actions", type=int, default=500)
    maintain.add_argument("--reason", default="scheduled maintenance")
    maintain.add_argument(
        "--apply",
        action="store_true",
        help="apply the plan; without it the run is a dry run",
    )

    rebuild = sub.add_parser("rebuild-projection")
    rebuild.add_argument("--group-id", default=None)
    rebuild.add_argument("--limit", type=int, default=1_000)
    rebuild.add_argument("--reason", default="projection rebuild")
    rebuild.add_argument(
        "--target",
        default=None,
        help="rebuild one target identity only; by default every delivering target",
    )
    rebuild.add_argument(
        "--apply",
        action="store_true",
        help="queue the projection events; without it the run is a dry run",
    )

    release = sub.add_parser("release-legacy-projection")
    release.add_argument("--group-id", default=None)
    release.add_argument(
        "--store-destruction-reference",
        required=True,
        help="change or ticket reference recording that the legacy store was destroyed",
    )
    release.add_argument("--reason", default="legacy projection store destroyed")
    release.add_argument(
        "--apply",
        action="store_true",
        help="release and complete waiting deletions; without it the run is a dry run",
    )

    cutover = sub.add_parser("record-graph-cutover")
    cutover.add_argument("--group-id", default=None)
    cutover.add_argument(
        "--previous-binding",
        required=True,
        help="opaque reference to the projection store being retired (never a credential)",
    )
    cutover.add_argument(
        "--new-binding",
        required=True,
        help="opaque reference to the projection store now serving (never a credential)",
    )
    cutover.add_argument(
        "--change-reference", required=True, help="change or ticket reference for the cutover"
    )
    cutover.add_argument(
        "--rollback-window-hours",
        type=float,
        required=True,
        help="how long the previous store is kept before legacy copies may be released",
    )
    cutover.add_argument("--reason", default="graph projection cutover")
    cutover.add_argument(
        "--apply",
        action="store_true",
        help="record the cutover; without it the run is a readiness check",
    )
    cutover_status = sub.add_parser("graph-cutover-status")
    cutover_status.add_argument("--group-id", default=None)

    sub.add_parser("outbox-run")
    drain_legacy = sub.add_parser("drain-legacy-write-queue")
    drain_legacy.add_argument("--group-id", default=None)
    drain_legacy.add_argument("--limit", type=int, default=100)
    drain_legacy.add_argument("--dry-run", action="store_true")

    client = sub.add_parser("client")
    client_sub = client.add_subparsers(dest="client_target", required=True)
    cursor = client_sub.add_parser("cursor")
    cursor_sub = cursor.add_subparsers(dest="cursor_action", required=True)
    cursor_inspect = cursor_sub.add_parser("inspect")
    cursor_inspect.add_argument("--path", default=None)
    cursor_inspect.add_argument("--interpreter", default=None)
    cursor_install = cursor_sub.add_parser("install")
    cursor_install.add_argument("--path", default=None)
    cursor_install.add_argument("--interpreter", default=None)
    cursor_install.add_argument("--dry-run", action="store_true")
    cursor_verify = cursor_sub.add_parser("verify")
    cursor_verify.add_argument("--path", default=None)
    cursor_verify.add_argument("--interpreter", default=None)
    cursor_verify.add_argument("--timeout", type=float, default=30.0)
    cursor_status = cursor_sub.add_parser("status")
    cursor_status.add_argument("--path", default=None)
    cursor_status.add_argument("--interpreter", default=None)
    cursor_uninstall = cursor_sub.add_parser("uninstall")
    cursor_uninstall.add_argument("--path", default=None)
    cursor_uninstall.add_argument("--interpreter", default=None)
    cursor_uninstall.add_argument("--dry-run", action="store_true")
    cursor_uninstall.add_argument("--restore-backup", default=None)
    for cursor_action_parser in (
        cursor_inspect,
        cursor_install,
        cursor_verify,
        cursor_status,
        cursor_uninstall,
    ):
        cursor_action_parser.add_argument(
            "--transport",
            choices=[member.value for member in ManagedTransport],
            default=None,
            help=(
                "Managed entry shape: 'http' is the native Streamable HTTP client of the "
                "hosted resource (Cursor static OAuth, public PKCE client); 'stdio' launches "
                "the package locally. Default: the package default transport."
            ),
        )
    ingest_topology = sub.add_parser("ingest-topology-plan")
    ingest_topology.add_argument(
        "--plan",
        required=True,
        help="Publication-plan bundle directory, or the publication-plan.json inside it",
    )
    ingest_topology.add_argument(
        "--topology-bundle",
        required=True,
        help="Integrity-bound topology packet bundle the plan cites",
    )
    ingest_topology.add_argument(
        "--apply",
        action="store_true",
        help="Execute eligible candidates; the default is a zero-write preflight",
    )
    ingest_topology.add_argument("--group-id", default=None)
    ingest_gd = sub.add_parser("ingest-governed-candidate")
    ingest_gd.add_argument("--file", default=None)
    search_gd = sub.add_parser("search-context")
    search_gd.add_argument("--file", default=None)
    hydrate_gd = sub.add_parser("hydrate-context")
    hydrate_gd.add_argument("--file", default=None)
    reuse_gd = sub.add_parser("record-reuse")
    reuse_gd.add_argument("--file", default=None)
    invalidate_gd = sub.add_parser("invalidate-source")
    invalidate_gd.add_argument("--file", default=None)
    sub.add_parser("generated-data-capabilities")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "health": cmd_health,
        "readiness": cmd_readiness,
        "resolve": cmd_resolve,
        "write": cmd_write,
        "search": cmd_search,
        "list": cmd_list,
        "export": cmd_export,
        "hydrate": cmd_hydrate,
        "get": cmd_get,
        "stats": cmd_stats,
        "conflicts": cmd_conflicts,
        "phase-lock": cmd_phase_lock,
        "verify-phase-lock": cmd_verify_phase_lock,
        "close": cmd_close,
        "capabilities": cmd_capabilities,
        "lineage": cmd_lineage,
        "bootstrap": cmd_bootstrap,
        "import": cmd_import,
        "distill": cmd_distill,
        "inject": cmd_inject,
        "autoseed-check": cmd_autoseed_check,
        "prune": cmd_prune,
        "promote": cmd_promote,
        "delete": cmd_delete,
        "synthesize-procedures": cmd_synthesize_procedures,
        "maintain": cmd_maintain,
        "rebuild-projection": cmd_rebuild_projection,
        "release-legacy-projection": cmd_release_legacy_projection,
        "record-graph-cutover": cmd_record_graph_cutover,
        "graph-cutover-status": cmd_graph_cutover_status,
        "outbox-run": cmd_outbox_run,
        "drain-legacy-write-queue": cmd_drain_legacy_write_queue,
        "client": cmd_client,
        "ingest-topology-plan": cmd_ingest_topology_plan,
        "ingest-governed-candidate": cmd_ingest_governed_candidate,
        "search-context": cmd_search_context,
        "hydrate-context": cmd_hydrate_context,
        "record-reuse": cmd_record_reuse,
        "invalidate-source": cmd_invalidate_source,
        "generated-data-capabilities": cmd_generated_data_capabilities,
    }
    remote_url = args.remote_url or remote_url_from_environment()
    try:
        if remote_url:
            return _run_remote(args, remote_url)
        return handlers[args.command](args)
    except RemoteMemoryError as exc:
        sys.stderr.write(_json(exc.as_dict()) + "\n")
        return 1
    except (L9MemoryError, ValueError, OSError) as exc:
        sys.stderr.write(_json({"error": type(exc).__name__, "message": str(exc)}) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
