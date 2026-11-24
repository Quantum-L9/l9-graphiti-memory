#!/usr/bin/env python3
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: docs/WIP/l9-bot-memory-integration-pr-pack/scripts/place-package-overlays.py
#   layer: documentation
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-11-23

"""Place package overlays as package.json in the target worktree.

The pack stores dependency manifests as package.overlay.json. A package.json
in this repository would be an installable manifest with no lockfile. apply.sh
copies the overlay into the target, this script renames it, and the target's
own lockfile is generated after that.
"""

from __future__ import annotations

import sys
from pathlib import Path


def place(root: Path) -> int:
    overlays = sorted(path for path in root.rglob("package.overlay.json") if path.is_file())
    if not overlays:
        print(f"no package overlay under {root}", file=sys.stderr)
        return 1
    for overlay in overlays:
        overlay.replace(overlay.with_name("package.json"))
    return 0


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    return place(root)


if __name__ == "__main__":
    raise SystemExit(main())
