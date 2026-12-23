#!/usr/bin/env python3
"""Turn a change into what ci.yml's pull request lane tests (ADR-104).

Core's selector (l9-ci-core `tools/pr_test_scope.py`) decides which test files a
change can reach. This maps its answer onto the scopes ci.yml runs:

- `affected`: the files Core selected, and no other;
- `workflows`: only `.github/` changed. Core answers "every test" for any
  workflow, so ci.yml names the tests that read those files;
- `bounded`: Core cannot tell, or a data file the product loads changed (Core
  sees only the tests that name such a file). ci.yml's bounded list, plus any
  changed test file outside it;
- `none`: the change reaches no test.

`sdk` says whether the change touches the Gate SDK binding. Then
`constellation-contract` runs those test files and `validate` leaves them out,
so no test runs twice. Any error means `bounded`, with the SDK job.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

#: The list ci.yml runs when the affected tests are not known.
BOUNDED = tuple(
    f"tests/{name}" for name in ("unit", "regression", "security", "conformance", "integration")
)
#: Where the product keeps the data it loads.
DATA_ROOTS = ("src/", "config/")
SDK_TESTS = (
    "tests/unit/test_canonical_gate_client.py",
    "tests/unit/test_canonical_transport_packet.py",
)
SDK_BINDING = 'importorskip("constellation_node_sdk")'
#: The SDK pin, the job that installs it, and the code those tests exercise.
SDK_PATHS = (
    *SDK_TESTS,
    ".github/workflows/ci.yml",
    "pyproject.toml",
    "uv.lock",
    "src/l9_graphite_memory/integrations/constellation.py",
    "src/l9_graphite_memory/integrations/gate_client.py",
    "src/l9_graphite_memory/integrations/transport_packet.py",
    "src/l9_graphite_memory/ports/constellation.py",
)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def base_commit(event: str, payload: dict[str, Any]) -> str:
    """A merge commit's first parent is the tip it merges into; a push may carry
    several commits, so it is measured from the branch's previous tip."""

    revision = str(payload.get("before") or "") if event == "push" else "HEAD^1"
    return _git("rev-parse", "--verify", f"{revision}^{{commit}}").strip()


def touches_sdk(changed: Sequence[str]) -> bool:
    if set(changed) & set(SDK_PATHS):
        return True
    tests = [Path(path) for path in changed if path.startswith("tests/") and path.endswith(".py")]
    return any(SDK_BINDING in path.read_text(encoding="utf-8") for path in tests if path.is_file())


def plan(changed: Sequence[str], core: dict[str, Any], sdk: bool) -> tuple[str, list[str]]:
    """The scope, and the pytest arguments ci.yml adds through PYTEST_ADDOPTS."""

    left_out = [f"--deselect={path}" for path in SDK_TESTS] if sdk else []
    data = any(path.startswith(DATA_ROOTS) and not path.endswith(".py") for path in changed)
    if core["mode"] == "none" and not data:
        return "none", []
    if core["mode"] == "scoped" and not data:
        if sdk and set(core["selected"]) <= set(SDK_TESTS):
            return "none", []  # pytest exits 5 when every selected test is deselected
        return "affected", [f"@{core['argsfile']}", *left_out]
    if changed and all(path.startswith(".github/") for path in changed):
        return "workflows", []
    listed = tuple(f"{directory}/" for directory in BOUNDED)
    outside = [
        path
        for path in changed
        if path.startswith("tests/") and Path(path).name.startswith("test_")
        if not path.startswith(listed) and Path(path).is_file()
    ]
    return "bounded", [*outside, *left_out]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--selector", help="Core's pr_test_scope.py; omit to decide only `sdk`")
    args = parser.parse_args(argv)
    sdk, core, why = True, {"mode": "full"}, ""
    changed: list[str] = []
    try:
        payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        base = base_commit(os.environ["GITHUB_EVENT_NAME"], payload)
        diff = _git("diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD")
        changed = [path for path in diff.split("\0") if path]
        sdk = touches_sdk(changed)
        if args.selector:
            command = [sys.executable, "-I", args.selector, "--base", base, "--head", "HEAD"]
            answer = subprocess.run(command, capture_output=True, text=True, check=True).stdout
            decision = json.loads(answer)
            plan(changed, decision, sdk)  # raises on an answer it cannot read
            core, why = decision, str(decision["reason"])
    except Exception as exc:  # noqa: BLE001 - an undecided change gets the wider lane
        why = f"not worked out ({type(exc).__name__}: {exc})"
    scope, options = plan(changed, core, sdk)
    lines = [f"sdk={'true' if sdk else 'false'}"]
    if args.selector:
        lines += [f"scope={scope}", f"addopts={' '.join(options)}"]
    report = "\n".join(lines) + "\n"
    for name, text in (("GITHUB_OUTPUT", report), ("GITHUB_STEP_SUMMARY", f"{report}\n{why}\n")):
        if os.environ.get(name):
            with open(os.environ[name], "a", encoding="utf-8") as handle:
                handle.write(text)
    sys.stdout.write(f"{report}reason: {why}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
