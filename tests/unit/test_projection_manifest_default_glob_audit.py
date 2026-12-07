# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_projection_manifest_default_glob_audit.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-07

"""Auditor test (scu-2026-12 lane M, PR #279): a candidate never breaks the manifest gate.

``tools/assurance/validate_projection_manifests.py`` with no arguments validates
every ``config/projections/*.yaml``. ``facts-v10.candidate.yaml`` says its suffix
keeps it out of that glob, but ``*.yaml`` matches it, and the candidate does not
compile (its render set omits the canonical ``namespace`` and ``tenant_id``).
The default assurance command must still pass and still cover facts-v9.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_default_manifest_assurance_command_passes() -> None:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run(
        [sys.executable, "tools/assurance/validate_projection_manifests.py"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    payload = json.loads(result.stdout)
    assert result.returncode == 0, payload.get("failures")
    assert payload["valid"] is True
    validated = {Path(entry["path"]).name for entry in payload["results"]}
    assert "facts-v9.yaml" in validated
