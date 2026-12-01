"""R-05: a hydration that drops matching memories to fit the budget says so.

The allocator already warned when nothing fit. When some records fit and
others were dropped it warned nothing, so the sections read as every match.
"""

from __future__ import annotations

from l9_graphite_memory.contracts import HydrationRequest
from tests.graph_fakes import seeded_memory


def test_l2_r_partial_fit_reports_the_dropped_count() -> None:
    service, _, principal, write = seeded_memory()
    write("tenant-a", "falcon short note")
    for index in range(3):
        write("tenant-a", f"falcon long note {index} " + "padding " * 300)

    result = service.hydrate(
        principal("tenant-a"),
        HydrationRequest(task="falcon", namespaces=("shared",), token_budget=128),
    )
    kept = sum(len(section.record_ids) for section in result.sections)
    assert kept == 1
    assert any("3 of 4" in warning and "omitted" in warning for warning in result.warnings)
    # M-G: the omitted records are named, per section, not only counted.
    dropped = [rid for section in result.sections for rid in section.dropped_record_ids]
    assert len(dropped) == 3
    served = {rid for section in result.sections for rid in section.record_ids}
    assert served.isdisjoint(dropped)


def test_l2_r_a_complete_fit_carries_no_truncation_warning() -> None:
    service, _, principal, write = seeded_memory()
    write("tenant-a", "falcon short note")
    result = service.hydrate(
        principal("tenant-a"),
        HydrationRequest(task="falcon", namespaces=("shared",), token_budget=4_000),
    )
    assert sum(len(section.record_ids) for section in result.sections) == 1
    assert result.warnings == ()
    assert all(section.dropped_record_ids == () for section in result.sections)
