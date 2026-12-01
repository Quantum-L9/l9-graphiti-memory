"""scripts/release_receipt_check.py binds release.yml to the merged admission receipt.

`receipt` mode refuses a release whose dispatched commit is not the receipt's
``Admitted source``. `pypi` mode refuses a publication whose PyPI digests are
not the admitted ones. Both read the receipt through the one parser that
publish.yml's admission gate uses.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release_receipt_check.py"
VERSION = "3.2.0"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
WHEEL = f"l9_graphite_memory-{VERSION}-py3-none-any.whl"
SDIST = f"l9_graphite_memory-{VERSION}.tar.gz"
WHEEL_SHA = "a" * 64
SDIST_SHA = "b" * 64


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_receipt_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load()


def _receipt(**overrides: str) -> str:
    rows = {
        "Package": f"`l9-graphite-memory` `{VERSION}`",
        "Admitted source": f"`{COMMIT}`",
        "Wheel": f"`{WHEEL}`",
        "Wheel sha256": f"`{WHEEL_SHA}`",
        "Sdist": f"`{SDIST}`",
        "Sdist sha256": f"`{SDIST_SHA}`",
    }
    rows.update(overrides)
    body = "\n".join(f"| {key} | {value} |" for key, value in rows.items() if value != "<drop>")
    return f"# release admission\n\n| Coordinate | Value |\n|---|---|\n{body}\n"


def _root(tmp_path: Path, text: str | None, version: str = VERSION) -> Path:
    receipts = tmp_path / "docs" / "receipts"
    receipts.mkdir(parents=True)
    if text is not None:
        (receipts / f"l9-memory-release-{version}.md").write_text(text, encoding="utf-8")
    return tmp_path


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    code = CHECK.main(list(argv))
    return code, capsys.readouterr().out


def _receipt_mode(root: Path, commit: str = COMMIT, *extra: str) -> list[str]:
    return [
        "receipt",
        "--receipt-root",
        str(root),
        "--version",
        VERSION,
        "--admitted-commit",
        commit,
        *extra,
    ]


# -- receipt mode ----------------------------------------------------------------


def test_a_receipt_admitting_the_dispatched_commit_passes_and_exports_digests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _receipt())
    output = tmp_path / "github-output"
    code, out = _run(capsys, *_receipt_mode(root, COMMIT, "--github-output", str(output)))
    assert code == 0, out
    assert out.startswith("PASS: receipt:")
    assert output.read_text(encoding="utf-8").splitlines() == [
        f"wheel={WHEEL}",
        f"wheel_sha256={WHEEL_SHA}",
        f"sdist={SDIST}",
        f"sdist_sha256={SDIST_SHA}",
    ]


def test_a_receipt_admitting_another_commit_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path, _receipt())
    other = "f" * 40
    code, out = _run(capsys, *_receipt_mode(root, other))
    assert code == 1
    assert f"receipt admits source {COMMIT!r}, not {other!r}" in out


def test_a_missing_receipt_refuses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path, None)
    code, out = _run(capsys, *_receipt_mode(root))
    assert code == 1
    assert "no release admission receipt at" in out


def test_a_receipt_filed_for_another_version_does_not_admit_this_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path, _receipt(), version="3.1.9")
    code, out = _run(capsys, *_receipt_mode(root))
    assert code == 1
    assert "no release admission receipt at" in out


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (_receipt(**{"Admitted source": "<drop>"}), "receipt does not name 'Admitted source'"),
        (_receipt(**{"Wheel sha256": "<drop>"}), "receipt does not name 'Wheel sha256'"),
        ("no table here\n", "receipt does not name 'Package'"),
        (_receipt() + f"| Admitted source | `{COMMIT}` |\n", "more than once"),
        (_receipt(**{"Sdist sha256": "`not-a-digest`"}), "Sdist sha256 is not a sha256 digest"),
        (_receipt(Package="`l9-graphite-memory` `3.1.0`"), "receipt admits"),
        (_receipt(Wheel="`../evil.whl`"), "receipt Wheel is not a .whl file name"),
        (_receipt(Sdist="`l9_graphite_memory.zip`"), "is not a .tar.gz file name"),
    ],
    ids=[
        "no-source",
        "no-wheel-digest",
        "no-table",
        "duplicated-source",
        "bad-digest",
        "other-package-version",
        "wheel-path",
        "sdist-suffix",
    ],
)
def test_a_malformed_or_incomplete_receipt_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, reason: str
) -> None:
    root = _root(tmp_path, text)
    output = tmp_path / "github-output"
    code, out = _run(capsys, *_receipt_mode(root, COMMIT, "--github-output", str(output)))
    assert code == 1
    assert reason in out
    assert not output.exists()


@pytest.mark.parametrize("commit", [COMMIT[:12], COMMIT.upper(), COMMIT + "0", ""])
def test_the_dispatched_commit_must_be_40_lowercase_hex(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], commit: str
) -> None:
    root = _root(tmp_path, _receipt())
    code, out = _run(capsys, *_receipt_mode(root, commit))
    assert code == 1
    assert "admitted_commit is not a 40-hex commit" in out


@pytest.mark.parametrize("version", ["3.2", "v3.2.0", "../3.2.0", "3.2.0-rc1"])
def test_a_version_that_is_not_major_minor_patch_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str
) -> None:
    root = _root(tmp_path, _receipt())
    argv = ["receipt", "--receipt-root", str(root), "--version", version]
    code, out = _run(capsys, *argv, "--admitted-commit", COMMIT)
    assert code == 1
    assert "is not MAJOR.MINOR.PATCH" in out


# -- pypi mode -------------------------------------------------------------------


def _pypi(files: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "info": {"version": VERSION},
        "urls": [{"filename": name, "digests": {"sha256": digest}} for name, digest in files],
    }


def _pypi_mode(tmp_path: Path, document: Any) -> list[str]:
    path = tmp_path / "pypi.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    root = tmp_path / "main"
    if not root.exists():
        _root(root, _receipt())
    return ["pypi", "--receipt-root", str(root), "--version", VERSION, "--pypi-json", str(path)]


def test_pypi_listing_exactly_the_admitted_files_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document = _pypi([(WHEEL, WHEEL_SHA), (SDIST, SDIST_SHA)])
    code, out = _run(capsys, *_pypi_mode(tmp_path, document))
    assert code == 0, out
    assert out.startswith("PASS: pypi:")


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ([(WHEEL, "c" * 64), (SDIST, SDIST_SHA)], f"PyPI {WHEEL} sha256"),
        ([(WHEEL, WHEEL_SHA)], f"PyPI does not list the admitted file {SDIST}"),
        (
            [(WHEEL, WHEEL_SHA), (SDIST, SDIST_SHA), ("extra-3.2.0.whl", "d" * 64)],
            "PyPI lists an unadmitted file: extra-3.2.0.whl",
        ),
        ([(WHEEL, WHEEL_SHA), (WHEEL, WHEEL_SHA), (SDIST, SDIST_SHA)], "more than once"),
        ([], "PyPI does not list the admitted file"),
    ],
    ids=["wheel-digest", "missing-sdist", "extra-file", "duplicate", "empty"],
)
def test_pypi_digests_that_are_not_the_admitted_ones_refuse(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], files: list[tuple[str, str]], reason: str
) -> None:
    code, out = _run(capsys, *_pypi_mode(tmp_path, _pypi(files)))
    assert code == 1
    assert reason in out


@pytest.mark.parametrize("document", [[], {"info": {}}, {"urls": "x"}, {"urls": [{"x": 1}]}])
def test_a_malformed_pypi_document_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], document: Any
) -> None:
    code, out = _run(capsys, *_pypi_mode(tmp_path, document))
    assert code == 1
    assert "FAIL:" in out


def test_an_unreadable_pypi_document_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _pypi_mode(tmp_path, {})
    Path(argv[-1]).write_text("{not json", encoding="utf-8")
    code, out = _run(capsys, *argv)
    assert code == 1
    assert "cannot read the PyPI document" in out


def test_the_established_3_1_0_receipt_binds_its_admitted_source(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rows, failures = CHECK.read_receipt(ROOT, "3.1.0")
    assert failures == []
    assert CHECK.check_receipt(rows, "3.1.0", rows["Admitted source"]) == []
