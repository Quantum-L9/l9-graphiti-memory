"""3.2.0's change summary describes the simplified maintenance lane.

This pull request prepares the release text. It is not the admission receipt.
"""

from __future__ import annotations

from pathlib import Path

SUMMARY = Path(__file__).resolve().parents[2] / "CHANGE_SUMMARY.md"


def _section_320(text: str) -> str:
    return text.split("## 3.2.0", 1)[1].split("### Not in 3.2.0", 1)[0]


def test_320_summary_is_preparation_and_names_one_nightly_schedule() -> None:
    section = _section_320(SUMMARY.read_text(encoding="utf-8"))
    assert "release preparation" in section
    assert "not a release admission" in section
    assert "nightly-maintenance.yml" in section
    assert "L9_MEMORY_MAINTENANCE_GRANTS" in section
    assert "narrowing override" in section
    assert "sealed `maintenance` command" not in section
    assert "l9-deploy's scheduled maintenance" not in section
