#!/usr/bin/env python3
"""Bind an automated release run to the operator's merged admission receipt.

`.github/workflows/release.yml` runs this script twice, and nothing in the
release proceeds unless it exits 0:

``receipt``
    Before any tag exists. It reads ``docs/receipts/l9-memory-release-<version>.md``
    from a checkout of the protected default branch, and refuses unless that
    receipt admits ``l9-graphite-memory <version>`` with ``Admitted source``
    equal to the dispatched ``--admitted-commit``. Both wheel and sdist sha256
    values must be well formed. With ``--github-output`` it writes the admitted
    file names and digests for later jobs.

``pypi``
    After publication. It compares the PyPI JSON document for the version
    (``https://pypi.org/pypi/l9-graphite-memory/<version>/json``) with the
    receipt. The document must list exactly the admitted wheel and sdist, by
    file name and sha256.

The receipt table is parsed by ``tools/assurance/verify_release_admission.py``
(``parse_receipt``), the same parser publish.yml's admission gate uses, so the
two checks cannot read the receipt differently. This script is read-only: it
decides nothing and writes only the requested output file. Exit 0 means an
exact match, and 1 means a refusal, with every reason printed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ADMISSION_TOOL = ROOT / "tools" / "assurance" / "verify_release_admission.py"
COMMIT = re.compile(r"[0-9a-f]{40}")


def _admission() -> ModuleType:
    spec = importlib.util.spec_from_file_location("verify_release_admission", ADMISSION_TOOL)
    if spec is None or spec.loader is None:  # pragma: no cover - repository layout
        raise RuntimeError(f"cannot load {ADMISSION_TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ADMISSION = _admission()


def read_receipt(receipt_root: Path, version: str) -> tuple[dict[str, str], list[str]]:
    """The receipt rows for ``version`` under ``receipt_root``, or the failures."""

    path = ADMISSION.receipt_path(receipt_root, version)
    if path is None:
        return {}, [f"version {version!r} is not MAJOR.MINOR.PATCH"]
    if not path.is_file():
        return {}, [f"no release admission receipt at {path}"]
    rows, failures = ADMISSION.parse_receipt(path.read_text(encoding="utf-8"))
    return rows, list(failures)


def check_receipt(rows: dict[str, str], version: str, admitted_commit: str) -> list[str]:
    """Failures binding the receipt to the dispatched version and commit."""

    failures: list[str] = []
    if not COMMIT.fullmatch(admitted_commit):
        failures.append(f"admitted_commit is not a 40-hex commit: {admitted_commit!r}")
    expected = f"{ADMISSION.DISTRIBUTION} {version}"
    if rows["Package"] != expected:
        failures.append(f"receipt admits {rows['Package']!r}, not {expected!r}")
    if rows["Admitted source"] != admitted_commit:
        failures.append(
            f"receipt admits source {rows['Admitted source']!r}, not {admitted_commit!r}"
        )
    for key in ("Wheel sha256", "Sdist sha256"):
        if not ADMISSION.DIGEST.fullmatch(rows[key]):
            failures.append(f"receipt {key} is not a sha256 digest: {rows[key]!r}")
    for key, suffix in (("Wheel", ".whl"), ("Sdist", ".tar.gz")):
        name = rows[key]
        if "/" in name or not name.endswith(suffix):
            failures.append(f"receipt {key} is not a {suffix} file name: {name!r}")
    return failures


def check_pypi(rows: dict[str, str], document: dict[str, Any]) -> list[str]:
    """Failures comparing a PyPI version JSON document with the receipt."""

    admitted = {rows["Wheel"]: rows["Wheel sha256"], rows["Sdist"]: rows["Sdist sha256"]}
    urls = document.get("urls")
    if not isinstance(urls, list):
        return ["PyPI document has no 'urls' list"]
    published: dict[str, str] = {}
    failures: list[str] = []
    for entry in urls:
        name = entry.get("filename") if isinstance(entry, dict) else None
        digest = (entry.get("digests") or {}).get("sha256") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not isinstance(digest, str):
            failures.append(f"PyPI file entry without filename and sha256: {entry!r}")
            continue
        if name in published:
            failures.append(f"PyPI lists {name} more than once")
        published[name] = digest
    for name in sorted(set(published) - set(admitted)):
        failures.append(f"PyPI lists an unadmitted file: {name}")
    for name, digest in sorted(admitted.items()):
        if name not in published:
            failures.append(f"PyPI does not list the admitted file {name}")
        elif published[name] != digest:
            failures.append(f"PyPI {name} sha256 {published[name]} is not the admitted {digest}")
    return failures


def _write_outputs(path: Path, rows: dict[str, str]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        for output, key in (
            ("wheel", "Wheel"),
            ("wheel_sha256", "Wheel sha256"),
            ("sdist", "Sdist"),
            ("sdist_sha256", "Sdist sha256"),
        ):
            handle.write(f"{output}={rows[key]}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    receipt = sub.add_parser("receipt", help="bind the receipt to version and commit")
    receipt.add_argument("--admitted-commit", required=True)
    receipt.add_argument("--github-output", type=Path)
    pypi = sub.add_parser("pypi", help="compare PyPI's published digests with the receipt")
    pypi.add_argument("--pypi-json", type=Path, required=True)
    for each in (receipt, pypi):
        each.add_argument(
            "--receipt-root",
            type=Path,
            required=True,
            help="checkout of the protected default branch holding docs/receipts/",
        )
        each.add_argument("--version", required=True)
    args = parser.parse_args(argv)

    rows, failures = read_receipt(args.receipt_root, args.version)
    if not failures:
        if args.mode == "receipt":
            failures = check_receipt(rows, args.version, args.admitted_commit)
        else:
            try:
                document = json.loads(args.pypi_json.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                failures = [f"cannot read the PyPI document: {exc}"]
            else:
                failures = check_pypi(rows, document if isinstance(document, dict) else {})
    if failures:
        sys.stdout.write("".join(f"FAIL: {failure}\n" for failure in failures))
        return 1
    if args.mode == "receipt" and args.github_output is not None:
        _write_outputs(args.github_output, rows)
    sys.stdout.write(
        f"PASS: {args.mode}: the default-branch receipt admits"
        f" {ADMISSION.DISTRIBUTION} {args.version} at {rows['Admitted source']}"
        f" (wheel {rows['Wheel sha256']}, sdist {rows['Sdist sha256']})\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
