"""MEM-I7: offline reuse-value report over saved ``memory.list`` results.

Every input is a synthetic fixture under ``tests/fixtures/reuse_value/`` or a
record built here. Nothing reads a store, a service or the network.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID

import pytest

from l9_graphite_memory.contracts import MemoryRecord
from l9_graphite_memory.contracts.evidence import Provenance

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "assurance" / "reuse_value_report.py"
FIXTURES = ROOT / "tests" / "fixtures" / "reuse_value"
ACTIVE = FIXTURES / "list_active.json"
QUARANTINED = FIXTURES / "list_quarantined.json"
SPEC = ROOT / "docs" / "campaigns" / "memory-12-07-26" / "lanes" / "MEM-I7.md"
STAGES = ("V-2", "V-3", "V-4", "V-5", "V-6")
#: The script runs from a source checkout, where the package may not be
#: installed (CI): point its interpreter at ``src``, as the other subprocess
#: tests do.
SUBPROCESS_ENV = {
    **{key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
    "PYTHONPATH": str(ROOT / "src"),
}


def _load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("reuse_value_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


report_tool = _load_module()


def _fixture_report(*paths: Path, top: int = 10) -> dict[str, Any]:
    records, inputs = report_tool.load_inputs(list(paths))
    report: dict[str, Any] = report_tool.build_report(records, inputs, top=top)
    return report


def _metrics(*paths: Path, top: int = 10) -> dict[str, Any]:
    metrics: dict[str, Any] = _fixture_report(*paths, top=top)["metrics"]
    return metrics


_counter = iter(range(1, 10_000))


def _record(
    event_id: str | None,
    *,
    outcome: str = "helpful",
    referenced: str = "00000000-0000-4000-8000-00000000000a",
    attribution: dict[str, str] | None = None,
    namespace: str = "synthetic-a",
    tags: tuple[str, ...] | None = None,
) -> MemoryRecord:
    metadata: dict[str, Any] = {}
    if event_id is not None:
        metadata = {
            "reuse_event_id": event_id,
            "referenced_record_id": referenced,
            "outcome": outcome,
            "body": {},
        }
        if attribution is not None:
            metadata["attribution"] = attribution
    digest = "0" * 64
    return MemoryRecord(
        record_id=UUID(f"00000000-0000-4000-a000-{next(_counter):012d}"),
        tenant_id="synthetic",
        namespace=namespace,
        memory_class="meta",
        content=f"reuse:{outcome}:{referenced}",
        provenance=Provenance(
            source="synthetic-test",
            transformed_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        ),
        tags=tags if tags is not None else ("generated-data", "reuse", outcome),
        metadata=metadata,
        normalized_digest=digest,
        original_digest=digest,
        idempotency_key=f"synthetic:{event_id}",
        created_by="synthetic:test",
        created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


# --- V-1 ---------------------------------------------------------------------


def test_v1_counts_distinct_reuse_events_with_state_split() -> None:
    v1 = _metrics(ACTIVE, QUARANTINED)["V-1"]

    # ev-1 appears twice in list_active.json; a non-reuse record is skipped.
    assert v1["count"] == 5
    assert v1["by_state"] == {"active": 4, "quarantined": 1}
    assert v1["by_namespace"] == {"synthetic-a": 4, "synthetic-b": 1}
    assert v1["by_outcome"] == {"harmful": 1, "helpful": 3, "not_helpful": 1}
    assert v1["by_referenced_record"] == {
        "00000000-0000-4000-8000-00000000000a": 3,
        "00000000-0000-4000-8000-00000000000b": 1,
        "00000000-0000-4000-8000-00000000000c": 1,
    }


def test_v1_skips_records_without_reuse_tag_or_event_id() -> None:
    records = [
        _record("ev-1"),
        _record("ev-2", tags=("generated-data",)),  # no reuse tag
        _record(None),  # tagged reuse, no reuse_event_id
    ]

    assert report_tool.build_report(records)["metrics"]["V-1"]["count"] == 1


def test_v1_dedupes_by_namespace_and_event_id() -> None:
    records = [
        _record("ev-1"),
        _record("ev-1"),
        _record("ev-1", namespace="synthetic-b"),
    ]

    v1 = report_tool.build_report(records)["metrics"]["V-1"]

    assert v1["count"] == 2
    assert v1["by_namespace"] == {"synthetic-a": 1, "synthetic-b": 1}


# --- V-2 to V-6: one stage, one reference -------------------------------------


@pytest.mark.parametrize(
    ("metric", "expected"),
    [("V-2", 3), ("V-3", 2), ("V-4", 1), ("V-5", 1), ("V-6", 0)],
)
def test_stage_counts_from_fixtures(metric: str, expected: int) -> None:
    stage = _metrics(ACTIVE, QUARANTINED)[metric]

    assert stage["count"] == expected
    assert stage["share_of_V-1"] == pytest.approx(expected / 5)


@pytest.mark.parametrize(
    ("field", "metric"),
    [
        ("retrieval_ref", "V-2"),
        ("delivery_ref", "V-3"),
        ("influence_ref", "V-4"),
        ("action_ref", "V-5"),
    ],
)
def test_each_stage_counts_only_its_own_reference(field: str, metric: str) -> None:
    records = [_record("ev-1", attribution={field: "ref:1"}), _record("ev-2")]

    metrics = report_tool.build_report(records)["metrics"]

    assert metrics[metric]["count"] == 1
    for other in STAGES:
        if other != metric:
            assert metrics[other]["count"] == 0, other


def test_action_without_influence_is_not_inferred_either_way() -> None:
    records = [_record("ev-1", attribution={"action_ref": "pr:1"})]

    metrics = report_tool.build_report(records)["metrics"]

    assert metrics["V-5"]["count"] == 1
    assert metrics["V-4"]["count"] == 0
    assert metrics["V-2"]["count"] == 0


# --- V-6u never enters V-6 ----------------------------------------------------


def test_asserted_benefit_never_enters_established_benefit() -> None:
    records = [
        _record(f"ev-{index}", attribution={"benefit_ref_unverified": f"claim:{index}"})
        for index in range(4)
    ]

    metrics = report_tool.build_report(records)["metrics"]

    assert metrics["V-6"]["count"] == 0
    assert metrics["V-6"]["share_of_V-1"] == 0.0
    assert metrics["V-8"]["coverage"]["V-6"] == 0.0
    assert metrics["V-6u"]["count"] == 4
    assert metrics["V-6u"]["label"] == "asserted, not established"
    assert metrics["V-6u"]["added_to_V-6"] is False
    assert "V-6u" not in metrics["V-8"]["coverage"]


def test_fixture_asserted_benefit_is_reported_apart() -> None:
    metrics = _metrics(ACTIVE, QUARANTINED)

    assert metrics["V-6"]["count"] == 0
    assert metrics["V-6u"]["count"] == 2


# --- V-7 ----------------------------------------------------------------------


def test_v7_reports_outcomes_as_recorded() -> None:
    records = [
        _record("ev-1", outcome="helpful"),
        _record("ev-2", outcome="Helpful"),
        _record("ev-3", outcome="some-new-outcome"),
    ]

    v7 = report_tool.build_report(records)["metrics"]["V-7"]

    # No folding, no mapping to success or failure.
    assert v7["counts"] == {"Helpful": 1, "helpful": 1, "some-new-outcome": 1}
    assert set(v7) == {"name", "counts"}


def test_v7_from_fixtures() -> None:
    v7 = _metrics(ACTIVE, QUARANTINED)["V-7"]

    assert v7["counts"] == {"harmful": 1, "helpful": 3, "not_helpful": 1}


# --- V-8 ----------------------------------------------------------------------


def test_v8_shares_are_over_v1_never_chained() -> None:
    metrics = _metrics(ACTIVE, QUARANTINED)
    total = metrics["V-1"]["count"]

    for stage in STAGES:
        assert metrics["V-8"]["coverage"][stage] == pytest.approx(metrics[stage]["count"] / total)
    # A chained ratio (V-5 / V-4) would be 1.0 here; V-8 reports 0.2.
    assert metrics["V-8"]["coverage"]["V-5"] == pytest.approx(0.2)


def test_v8_is_undefined_not_zero_without_events() -> None:
    metrics = report_tool.build_report([])["metrics"]

    assert metrics["V-1"]["count"] == 0
    assert all(value is None for value in metrics["V-8"]["coverage"].values())
    assert metrics["V-6u"]["share_of_V-1"] is None


# --- V-9 ----------------------------------------------------------------------


def test_v9_reach_and_top_n() -> None:
    v9 = _metrics(ACTIVE, QUARANTINED, top=1)["V-9"]

    assert v9["distinct_referenced_records"] == 3
    assert v9["top"] == [
        {"referenced_record_id": "00000000-0000-4000-8000-00000000000a", "reuse_events": 3}
    ]


# --- UNKNOWN, never zero ------------------------------------------------------


def _spec_unknown_items() -> list[tuple[str, str]]:
    text = SPEC.read_text(encoding="utf-8")
    section = text[text.index("## 4. What it cannot measure yet") : text.index("## 5.")]
    found = re.findall(
        r"^- \*\*UNKNOWN: (.+?)\*\*(.*?)(?=^- |\Z)", section, re.DOTALL | re.MULTILINE
    )
    return [(" ".join(title.split()).rstrip("."), " ".join(body.split())) for title, body in found]


def test_every_cannot_measure_item_is_printed_as_unknown_verbatim() -> None:
    unknown = _fixture_report(ACTIVE)["unknown"]
    spec_items = _spec_unknown_items()

    assert len(spec_items) == 7
    assert [(item["item"], item["statement"]) for item in unknown] == spec_items
    assert all(item["value"] == "UNKNOWN" for item in unknown)


def test_unknown_items_stay_unknown_with_no_events() -> None:
    unknown = report_tool.build_report([])["unknown"]

    assert len(unknown) == 7
    assert all(item["value"] == "UNKNOWN" for item in unknown)


# --- the script as a process ---------------------------------------------------


def test_cli_writes_report_with_input_digests(tmp_path: Path) -> None:
    output = tmp_path / "report.json"

    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(ACTIVE), str(QUARANTINED), "--output", str(output)],
        capture_output=True,
        text=True,
        check=False,
        env=SUBPROCESS_ENV,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["schema"] == "l9.reuse-value-report/v1"
    assert report["records_read"] == 7
    assert [entry["record_count"] for entry in report["inputs"]] == [6, 1]
    assert all(len(entry["sha256"]) == 64 for entry in report["inputs"])


def test_cli_refuses_a_file_that_is_not_a_list_result(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"hits": []}), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(bad)],
        capture_output=True,
        text=True,
        check=False,
        env=SUBPROCESS_ENV,
    )

    assert result.returncode == 2
    assert "not a saved memory.list result" in result.stderr


_NO_SERVICE_HARNESS = textwrap.dedent(
    """
    import runpy
    import socket
    import sys

    def _refuse(*args, **kwargs):
        raise AssertionError("reuse_value_report attempted a network call")

    socket.socket.connect = _refuse
    socket.socket.connect_ex = _refuse
    socket.create_connection = _refuse
    socket.getaddrinfo = _refuse

    # Every client, transport, server and store entry point is unavailable.
    for name in (
        "l9_graphite_memory.remote_client",
        "l9_graphite_memory.transport",
        "l9_graphite_memory.zep_transport",
        "l9_graphite_memory.graphiti_memory_client",
        "l9_graphite_memory.runtime",
        "l9_graphite_memory.server",
        "l9_graphite_memory.mcp_tools",
        "l9_graphite_memory.cli",
        "l9_graphite_memory.adapters",
        "psycopg",
        "psycopg2",
        "neo4j",
        "httpx",
    ):
        sys.modules[name] = None

    from l9_graphite_memory.services import memory_service

    def _no_service(*args, **kwargs):
        raise AssertionError("reuse_value_report constructed a MemoryService")

    memory_service.MemoryService.__init__ = _no_service

    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_path(script, run_name="__main__")
    """
)


def test_script_makes_no_network_or_service_call(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", _NO_SERVICE_HARNESS, str(SCRIPT), str(ACTIVE), str(QUARANTINED)],
        capture_output=True,
        text=True,
        check=False,
        env=SUBPROCESS_ENV,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["metrics"]["V-1"]["count"] == 5
    assert sorted(path.name for path in tmp_path.iterdir()) == []
