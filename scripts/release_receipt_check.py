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

``plan``
    Before any write. It decides each idempotent step from the observed state
    and refuses every state that is not admitted:

    * tag: ``create`` when absent; ``reuse`` when ``v<version>`` is an
      annotated tag peeling to the admitted commit; otherwise refuse (never
      re-created or moved).
    * pypi: ``publish`` when PyPI has no such version; ``skip`` when PyPI
      lists exactly the admitted wheel and sdist digests; otherwise refuse.
    * release: ``create`` when no GitHub Release exists for the tag;
      ``verify`` when one exists, is bound to the tag, and its assets (hashed
      locally) are exactly the admitted wheel, sdist and SHA256SUMS; otherwise
      refuse. A present Release is never changed.

``assets``
    It checks that a directory holds exactly the admitted wheel and sdist,
    each byte-equal to the receipt digest. A ``SHA256SUMS`` is allowed only
    when its lines are exactly the admitted ones.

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


DEFAULT_EPOCH = "1784592000"
_EPOCH = re.compile(r"SOURCE_DATE_EPOCH=(\d+)")


def build_epoch(rows: dict[str, str]) -> str:
    """The receipt's recorded SOURCE_DATE_EPOCH, else the repository default."""

    match = _EPOCH.search(rows.get("Build recipe", ""))
    return match.group(1) if match else DEFAULT_EPOCH


def sha256sums(rows: dict[str, str]) -> str:
    """The exact SHA256SUMS text for the admitted wheel and sdist."""

    return f"{rows['Wheel sha256']}  {rows['Wheel']}\n{rows['Sdist sha256']}  {rows['Sdist']}\n"


def decide_tag(
    ref_type: str | None, peeled: str | None, admitted_commit: str
) -> tuple[str | None, list[str]]:
    """``create`` when absent, ``reuse`` when it peels to the commit, else refuse."""

    if ref_type is None:
        return "create", []
    if ref_type != "tag":
        return None, [f"the release tag exists but is not annotated (object type {ref_type!r})"]
    if peeled != admitted_commit:
        return None, [f"the release tag peels to {peeled!r}, not the admitted {admitted_commit!r}"]
    return "reuse", []


def tag_state(tag: str, ref: Any, tag_object: Any) -> tuple[str | None, str | None, list[str]]:
    """(object type, peeled commit, failures) from the ``gh api`` documents.

    ``ref`` is ``GET git/ref/tags/<tag>`` (None when absent); ``tag_object`` is
    ``GET git/tags/<sha>`` for an annotated tag.
    """

    if ref is None:
        return None, None, []
    if not isinstance(ref, dict) or not isinstance(ref.get("object"), dict):
        return None, None, ["the tag ref document is malformed"]
    if ref.get("ref") != f"refs/tags/{tag}":
        return None, None, [f"the tag ref document names {ref.get('ref')!r}, not refs/tags/{tag}"]
    ref_type = ref["object"].get("type")
    if ref_type != "tag":
        return str(ref_type), None, []
    if not isinstance(tag_object, dict) or not isinstance(tag_object.get("object"), dict):
        return "tag", None, ["the annotated tag object was not read"]
    if tag_object.get("sha") != ref["object"].get("sha"):
        return "tag", None, ["the tag object read is not the one the ref points at"]
    if tag_object.get("tag") != tag:
        return "tag", None, [f"the tag object is named {tag_object.get('tag')!r}, not {tag!r}"]
    if tag_object["object"].get("type") != "commit":
        return "tag", None, ["the annotated tag does not point at a commit"]
    return "tag", tag_object["object"].get("sha"), []


def decide_pypi(
    rows: dict[str, str], document: dict[str, Any] | None
) -> tuple[str | None, list[str]]:
    """``publish`` when absent, ``skip`` when the digests are admitted, else refuse."""

    if document is None:
        return "publish", []
    failures = check_pypi(rows, document)
    return (None, failures) if failures else ("skip", [])


def check_assets(rows: dict[str, str], directory: Path, *, sums_required: bool) -> list[str]:
    """Failures unless ``directory`` holds exactly the admitted files, byte-equal."""

    if not directory.is_dir():
        return [f"asset directory does not exist: {directory}"]
    admitted = {rows["Wheel"]: rows["Wheel sha256"], rows["Sdist"]: rows["Sdist sha256"]}
    present = {path.name: path for path in directory.iterdir()}
    allowed = set(admitted) | {"SHA256SUMS"}
    failures = [f"unadmitted asset: {name}" for name in sorted(set(present) - allowed)]
    for name, digest in sorted(admitted.items()):
        path = present.get(name)
        if path is None or not path.is_file():
            failures.append(f"missing admitted asset: {name}")
            continue
        observed = ADMISSION._sha256(path)
        if observed != digest:
            failures.append(f"{name} sha256 {observed} is not the admitted {digest}")
    sums = present.get("SHA256SUMS")
    if sums is None:
        if sums_required:
            failures.append("missing asset: SHA256SUMS")
    elif not sums.is_file() or sums.read_text(encoding="utf-8") != sha256sums(rows):
        failures.append("SHA256SUMS is not exactly the admitted digests")
    return failures


def decide_release(
    rows: dict[str, str], tag: str, release: dict[str, Any] | None, assets: Path | None
) -> tuple[str | None, list[str]]:
    """``create`` when absent, ``verify`` when bound and exactly admitted, else refuse."""

    if release is None:
        return "create", []
    failures: list[str] = []
    if release.get("tag_name") != tag:
        failures.append(f"the Release is bound to {release.get('tag_name')!r}, not {tag!r}")
    if release.get("draft"):
        failures.append("the Release is a draft")
    if assets is None:
        failures.append("the Release exists but its assets were not downloaded")
    else:
        failures += check_assets(rows, assets, sums_required=True)
    return (None, failures) if failures else ("verify", [])


def _load_json(path: Path | None) -> tuple[Any, list[str]]:
    if path is None:
        return None, []
    try:
        return json.loads(path.read_text(encoding="utf-8")), []
    except (OSError, ValueError) as exc:
        return None, [f"cannot read {path}: {exc}"]


def plan(args: argparse.Namespace, rows: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Every step's decision, or every reason the run must stop."""

    tag = f"v{args.version}"
    failures = check_receipt(rows, args.version, args.admitted_commit)
    ref_doc, ref_read = _load_json(args.tag_ref_json)
    object_doc, object_read = _load_json(args.tag_object_json)
    ref_type, peeled, tag_read = tag_state(tag, ref_doc, object_doc)
    tag_action, tag_failures = decide_tag(ref_type, peeled, args.admitted_commit)
    tag_failures = ref_read + object_read + tag_read + tag_failures
    pypi_doc, pypi_read = _load_json(args.pypi_json)
    release_doc, release_read = _load_json(args.release_json)
    failures += tag_failures + pypi_read + release_read
    if pypi_doc is not None and not isinstance(pypi_doc, dict):
        failures.append("the PyPI document is not a JSON object")
        pypi_doc = {}
    if release_doc is not None and not isinstance(release_doc, dict):
        failures.append("the Release document is not a JSON object")
        release_doc = {}
    pypi_action, pypi_failures = decide_pypi(rows, pypi_doc)
    release_action, release_failures = decide_release(rows, tag, release_doc, args.release_assets)
    failures += pypi_failures + release_failures
    if tag_action == "create" and (pypi_action == "skip" or release_action == "verify"):
        failures.append("PyPI or a Release already holds this version, but the tag is absent")
    decisions = {
        "tag_action": tag_action or "",
        "pypi_action": pypi_action or "",
        "release_action": release_action or "",
        "epoch": build_epoch(rows),
    }
    return decisions, failures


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
    planner = sub.add_parser("plan", help="decide each idempotent release step")
    planner.add_argument("--admitted-commit", required=True)
    planner.add_argument(
        "--tag-ref-json", type=Path, help="gh api git/ref/tags/v<version>; omit if absent"
    )
    planner.add_argument(
        "--tag-object-json", type=Path, help="gh api git/tags/<sha> for an annotated tag"
    )
    planner.add_argument("--pypi-json", type=Path, help="PyPI version document; omit if absent")
    planner.add_argument("--release-json", type=Path, help="GitHub Release; omit if absent")
    planner.add_argument("--release-assets", type=Path, help="downloaded assets of that Release")
    planner.add_argument("--github-output", type=Path)
    assets = sub.add_parser("assets", help="a directory holds exactly the admitted files")
    assets.add_argument("--dir", type=Path, required=True)
    assets.add_argument("--require-sums", action="store_true")
    assets.add_argument(
        "--write-sums",
        action="store_true",
        help="after a pass, write the admitted SHA256SUMS into the directory",
    )
    for each in (receipt, pypi, planner, assets):
        each.add_argument(
            "--receipt-root",
            type=Path,
            required=True,
            help="checkout of the protected default branch holding docs/receipts/",
        )
        each.add_argument("--version", required=True)
    args = parser.parse_args(argv)

    rows, failures = read_receipt(args.receipt_root, args.version)
    decisions: dict[str, str] = {}
    if not failures:
        if args.mode == "plan":
            decisions, failures = plan(args, rows)
        elif args.mode == "assets":
            failures = check_assets(rows, args.dir, sums_required=args.require_sums)
            if not failures and args.write_sums:
                (args.dir / "SHA256SUMS").write_text(sha256sums(rows), encoding="utf-8")
        elif args.mode == "receipt":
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
    if args.mode in {"receipt", "plan"} and args.github_output is not None:
        _write_outputs(args.github_output, rows)
        with args.github_output.open("a", encoding="utf-8") as handle:
            handle.write("".join(f"{key}={value}\n" for key, value in decisions.items()))
    if decisions:
        sys.stdout.write("".join(f"{key}: {value}\n" for key, value in decisions.items()))
    sys.stdout.write(
        f"PASS: {args.mode}: the default-branch receipt admits"
        f" {ADMISSION.DISTRIBUTION} {args.version} at {rows['Admitted source']}"
        f" (wheel {rows['Wheel sha256']}, sdist {rows['Sdist sha256']})\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
