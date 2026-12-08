#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/assurance/reuse_value_report.py
#   layer: assurance
#   owner: memory-control-plane
#   status: active
#   version: 3.4.6
#   updated: 2026-12-08

"""Offline reuse-value report over saved ``memory.list`` results (MEM-I7).

Reads one or more saved ``l9-memory list`` outputs (``MemoryListReceipt`` JSON)
or synthetic fixtures, and reports metrics V-1 to V-9 and V-6u over the reuse
records they contain (ADR-110; lane spec
``docs/campaigns/memory-12-07-26/lanes/MEM-I7.md``).

It reads files only: no network, no store, no service, and no write except the
optional ``--output`` file. The five MEM3 stages stay separate. Every ratio is
"events with that stage's reference / V-1", never chained. Benefit counts as
established only from an established ``benefit_ref``, which ADR-110 never
stores while no independent verifier exists, so V-6 is 0. An asserted benefit
(``benefit_ref_unverified``) is reported as V-6u, "asserted, not established",
and never added to V-6. What the inputs cannot answer is printed as UNKNOWN,
never as zero.

Usage::

    python tools/assurance/reuse_value_report.py LIST_JSON [LIST_JSON ...] \\
        [--top N] [--output PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from l9_graphite_memory.contracts import MemoryRecord
from l9_graphite_memory.contracts.generated_data import REUSE_ATTRIBUTION_FIELDS

REPORT_SCHEMA = "l9.reuse-value-report/v1"
REUSE_TAG = "reuse"
UNVERIFIED_BENEFIT_KEY = "benefit_ref_unverified"
#: The stage each attribution reference evidences (ADR-110).
STAGE_METRICS: dict[str, str] = {
    "retrieval_ref": "V-2",
    "delivery_ref": "V-3",
    "influence_ref": "V-4",
    "action_ref": "V-5",
    "benefit_ref": "V-6",
}
#: What these inputs cannot measure: lane spec §4, verbatim. Reported as UNKNOWN,
#: never as zero.
UNKNOWN_ITEMS: tuple[tuple[str, str, str], ...] = (
    (
        "total_retrievals",
        "total retrievals",
        "How many searches or hydrates returned a given record. Retrieval is not persisted (§1). The access log is server-side operator data, capped at 200 ids per read and outside this report's input. V-2 counts only reuse events that cite a retrieval.",
    ),
    (
        "unreferenced_stages",
        "delivery, influence or action for reuse events without the reference",
        "That covers every CG event to date, because CG sends none of the five fields. Those events count in V-1 and in no stage.",
    ),
    (
        "established_benefit",
        "established benefit",
        "There is no verifier (ADR-110, decision 3), so V-6 is 0 by construction.",
    ),
    (
        "rejected_reuse",
        "rejected reuse attempts",
        "A rejected write persists no record (§1), and its write receipt is not readable through `list`.",
    ),
    ("non_use", "non-use", "A record retrieved but never reused leaves no record."),
    (
        "quarantined_reuse_without_admin",
        "quarantined reuse for a non-administrator",
        "Listing quarantined records needs administrator authority.",
    ),
    (
        "live_namespaces",
        "whether any live namespace has reuse records at all",
        "Not read, under MEM16.",
    ),
)


def _records_from(document: Any) -> list[dict[str, Any]]:
    """Records of one saved list result: a receipt, or a list of receipts."""

    if isinstance(document, list):
        return [record for item in document for record in _records_from(item)]
    if isinstance(document, dict) and isinstance(document.get("records"), list):
        return list(document["records"])
    raise ValueError("input is not a saved memory.list result (no 'records' array)")


def load_inputs(paths: Sequence[Path]) -> tuple[list[MemoryRecord], list[dict[str, Any]]]:
    """Validate every record of every input; return records and input receipts."""

    records: list[MemoryRecord] = []
    inputs: list[dict[str, Any]] = []
    for path in paths:
        raw = path.read_bytes()
        found = [MemoryRecord.model_validate(item) for item in _records_from(json.loads(raw))]
        records.extend(found)
        inputs.append(
            {
                "path": str(path),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "record_count": len(found),
            }
        )
    return records, inputs


def reuse_events(records: Iterable[MemoryRecord]) -> list[MemoryRecord]:
    """Reuse records, one per distinct ``(namespace, reuse_event_id)``.

    The writer's idempotency key is the event id within a namespace, so the
    same event read from two saved pages is counted once (first seen wins).
    """

    seen: set[tuple[str, str]] = set()
    events: list[MemoryRecord] = []
    for record in records:
        event_id = record.metadata.get("reuse_event_id")
        if REUSE_TAG not in record.tags or not isinstance(event_id, str) or not event_id:
            continue
        key = (record.namespace, event_id)
        if key in seen:
            continue
        seen.add(key)
        events.append(record)
    return events


def _attribution(record: MemoryRecord) -> dict[str, Any]:
    value = record.metadata.get("attribution")
    return value if isinstance(value, dict) else {}


def _ratio(count: int, total: int) -> float | None:
    return round(count / total, 6) if total else None


def build_report(
    records: Sequence[MemoryRecord],
    inputs: Sequence[dict[str, Any]] = (),
    *,
    top: int = 10,
) -> dict[str, Any]:
    """Compute V-1..V-9 and V-6u over *records*. Pure: no I/O."""

    events = reuse_events(records)
    total = len(events)
    by_state = Counter(event.state.value for event in events)
    by_namespace = Counter(event.namespace for event in events)
    by_outcome = Counter(str(event.metadata.get("outcome")) for event in events)
    by_referenced = Counter(str(event.metadata.get("referenced_record_id")) for event in events)

    stage_counts: dict[str, int] = {}
    for field in REUSE_ATTRIBUTION_FIELDS:
        # An established reference only: a stored benefit_ref is never written
        # while no verifier exists (ADR-110), and benefit_ref_unverified is not
        # a benefit_ref.
        stage_counts[field] = sum(1 for event in events if field in _attribution(event))
    asserted_benefit = sum(1 for event in events if UNVERIFIED_BENEFIT_KEY in _attribution(event))

    metrics: dict[str, Any] = {
        "V-1": {
            "name": "reuse events",
            "count": total,
            "by_state": dict(sorted(by_state.items())),
            "by_namespace": dict(sorted(by_namespace.items())),
            "by_referenced_record": dict(sorted(by_referenced.items())),
            "by_outcome": dict(sorted(by_outcome.items())),
        },
    }
    labels = {
        "retrieval_ref": "retrieval-attributed reuse (not a count of retrievals)",
        "delivery_ref": "delivery-attributed reuse",
        "influence_ref": "influence-attributed reuse",
        "action_ref": "action-attributed reuse",
        "benefit_ref": "established benefit",
    }
    for field, metric in STAGE_METRICS.items():
        metrics[metric] = {
            "name": labels[field],
            "reads": f"metadata.attribution.{field}",
            "count": stage_counts[field],
            "share_of_V-1": _ratio(stage_counts[field], total),
        }
    metrics["V-6u"] = {
        "name": "asserted benefit",
        "label": "asserted, not established",
        "reads": f"metadata.attribution.{UNVERIFIED_BENEFIT_KEY}",
        "count": asserted_benefit,
        "share_of_V-1": _ratio(asserted_benefit, total),
        "added_to_V-6": False,
    }
    metrics["V-7"] = {
        "name": "outcome distribution (as recorded, no value judgement)",
        "counts": dict(sorted(by_outcome.items())),
    }
    metrics["V-8"] = {
        "name": "stage coverage (share of V-1 carrying each stage's reference)",
        "coverage": {
            STAGE_METRICS[field]: _ratio(stage_counts[field], total) for field in STAGE_METRICS
        },
    }
    metrics["V-9"] = {
        "name": "referenced-record reach",
        "distinct_referenced_records": len(by_referenced),
        "top": [
            {"referenced_record_id": record_id, "reuse_events": count}
            for record_id, count in sorted(
                by_referenced.items(), key=lambda item: (-item[1], item[0])
            )[:top]
        ],
    }
    return {
        "schema": REPORT_SCHEMA,
        "inputs": list(inputs),
        "records_read": len(records),
        "ratios": "each share is over V-1; no ratio is chained across stages",
        "metrics": metrics,
        "unknown": [
            {"id": item_id, "value": "UNKNOWN", "item": item, "statement": statement}
            for item_id, item, statement in UNKNOWN_ITEMS
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("inputs", nargs="+", type=Path, help="saved memory.list JSON files")
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        records, inputs = load_inputs(args.inputs)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"reuse_value_report: {exc}\n")
        return 2
    text = json.dumps(build_report(records, inputs, top=args.top), indent=2, sort_keys=True)
    if args.output is not None:
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
