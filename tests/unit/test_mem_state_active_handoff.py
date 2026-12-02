"""The active 3.2.0 handoff matches the single nightly schedule.

D15 and D26 stay in the campaign log as history. The active path no longer
requires l9-deploy #96 before maintenance or deploy.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / "docs" / "campaigns" / "MEM_STATE_01_Memory_2026-12-01"
BRIEF = CAMPAIGN / "MASTER_END_SESSION_BRIEF.md"
HANDOFF = CAMPAIGN / "HANDOFF_3.3.0_DEFERRED.md"
LEDGER = CAMPAIGN / "master_decision_ledger.json"

D15_HISTORY = (
    "D15 [2026-12-01T18:09:30Z] D-MAINT owner and form. Answer: A — a maintenance "
    "job on C1 inside l9-runtime, owned by the l9-deploy owner; protected deploy "
    "files (rule 93) diff to master before any merge; never ssh to C1, never run "
    "10X_Deploy_Script.sh"
)
D26_HISTORY = (
    "D26 [2026-12-01T20:25:35Z] D-MAINT gate. Answer: A — release-sealed waiver "
    "bound to the running release plan digest, no-input workflow, first release "
    "dry-run, backup before first apply, 90-day artifacts; lm-2 opens l9-deploy "
    "PR + memory PR; master merges"
)


def _active_path(brief: str) -> str:
    return brief.split("## 2. Remaining path", 1)[1].split("## 3. Open PRs", 1)[0]


def test_active_path_reuses_the_nightly_schedule_and_keeps_history() -> None:
    brief = BRIEF.read_text(encoding="utf-8")
    handoff = HANDOFF.read_text(encoding="utf-8")
    active = _active_path(brief)

    assert D15_HISTORY in handoff
    assert D26_HISTORY in handoff
    assert "MAINT-SCHED1" in handoff

    assert "nightly-maintenance.yml" in active
    assert "L9_MEMORY_MAINTENANCE_GRANTS" in active
    assert "narrowing override" in active
    assert "does not SSH to C1" in active
    assert "l9-deploy #96" not in active
    assert "release preparation" in active
    assert "not a release admission" in active

    decisions = json.loads(LEDGER.read_text(encoding="utf-8"))["decisions"]
    by_id = {item["id"]: item for item in decisions}
    assert "DMAINT1" in by_id
    assert "DEFER33" in by_id
    recorded = by_id["MAINT-SCHED1"]
    assert recorded["state"] == "answered"
    assert "nightly-maintenance.yml" in recorded["answer"]
    assert recorded["supersedes"] == "sealed l9-deploy maintenance profile as a 3.2.0 prerequisite"
