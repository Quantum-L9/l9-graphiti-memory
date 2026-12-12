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


# -- plan mode: one idempotent decision per step ---------------------------------

TAG = f"v{VERSION}"


def _assets(directory: Path, wheel: bytes, sdist: bytes, *, sums: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / WHEEL).write_bytes(wheel)
    (directory / SDIST).write_bytes(sdist)
    if sums is not None:
        (directory / "SHA256SUMS").write_text(sums, encoding="utf-8")
    return directory


def _digest_receipt(wheel: bytes, sdist: bytes) -> str:
    import hashlib

    return _receipt(
        **{
            "Wheel sha256": f"`{hashlib.sha256(wheel).hexdigest()}`",
            "Sdist sha256": f"`{hashlib.sha256(sdist).hexdigest()}`",
            "Build recipe": "`scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1700000000`",
        }
    )


WHEEL_BYTES = b"synthetic wheel bytes"
SDIST_BYTES = b"synthetic sdist bytes"


def _rows() -> dict[str, str]:
    rows, failures = CHECK.ADMISSION.parse_receipt(_digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    assert failures == []
    return rows


def _sums(rows: dict[str, str]) -> str:
    return CHECK.sha256sums(rows)


@pytest.mark.parametrize(
    ("ref_type", "peeled", "action", "reason"),
    [
        (None, None, "create", None),
        ("tag", COMMIT, "reuse", None),
        ("tag", "f" * 40, None, "peels to"),
        ("commit", COMMIT, None, "not annotated"),
    ],
    ids=["absent", "matches", "other-commit", "lightweight"],
)
def test_the_tag_decision(
    ref_type: str | None, peeled: str | None, action: str | None, reason: str | None
) -> None:
    decided, failures = CHECK.decide_tag(ref_type, peeled, COMMIT)
    assert decided == action
    assert (reason is None) == (failures == [])
    if reason:
        assert reason in failures[0]


def test_pypi_absent_publishes_equal_skips_and_different_refuses() -> None:
    rows = _rows()
    assert CHECK.decide_pypi(rows, None) == ("publish", [])
    equal = _pypi([(WHEEL, rows["Wheel sha256"]), (SDIST, rows["Sdist sha256"])])
    assert CHECK.decide_pypi(rows, equal) == ("skip", [])
    different = _pypi([(WHEEL, "c" * 64), (SDIST, rows["Sdist sha256"])])
    action, failures = CHECK.decide_pypi(rows, different)
    assert action is None
    assert any("is not the admitted" in failure for failure in failures)


def test_a_release_absent_is_created(tmp_path: Path) -> None:
    assert CHECK.decide_release(_rows(), TAG, None, None) == ("create", [])


def test_a_present_release_bound_to_the_tag_with_admitted_assets_is_verified(
    tmp_path: Path,
) -> None:
    rows = _rows()
    assets = _assets(tmp_path / "a", WHEEL_BYTES, SDIST_BYTES, sums=_sums(rows))
    release = {"tag_name": TAG, "draft": False}
    assert CHECK.decide_release(rows, TAG, release, assets) == ("verify", [])


@pytest.mark.parametrize(
    ("release", "wheel", "sums", "reason"),
    [
        ({"tag_name": "v3.1.9"}, WHEEL_BYTES, True, "bound to 'v3.1.9'"),
        ({"tag_name": TAG, "draft": True}, WHEEL_BYTES, True, "is a draft"),
        ({"tag_name": TAG}, b"rebuilt differently", True, "is not the admitted"),
        ({"tag_name": TAG}, WHEEL_BYTES, False, "missing asset: SHA256SUMS"),
    ],
    ids=["other-tag", "draft", "asset-digest", "no-sums"],
)
def test_a_present_release_that_is_not_exactly_admitted_refuses(
    tmp_path: Path, release: dict[str, Any], wheel: bytes, sums: bool, reason: str
) -> None:
    rows = _rows()
    assets = _assets(tmp_path / "a", wheel, SDIST_BYTES, sums=_sums(rows) if sums else None)
    action, failures = CHECK.decide_release(rows, TAG, release, assets)
    assert action is None
    assert any(reason in failure for failure in failures), failures


def test_an_extra_release_asset_or_wrong_sums_refuses(tmp_path: Path) -> None:
    rows = _rows()
    assets = _assets(tmp_path / "a", WHEEL_BYTES, SDIST_BYTES, sums="tampered\n")
    (assets / "notes.txt").write_text("x", encoding="utf-8")
    failures = CHECK.check_assets(rows, assets, sums_required=True)
    assert "unadmitted asset: notes.txt" in failures
    assert "SHA256SUMS is not exactly the admitted digests" in failures


def test_the_build_epoch_comes_from_the_receipt_or_the_default() -> None:
    assert CHECK.build_epoch(_rows()) == "1700000000"
    assert CHECK.build_epoch({}) == "1784592000"


def _tag_docs(kind: str, peeled: str, name: str = TAG) -> tuple[dict[str, Any], dict[str, Any]]:
    """The two ``gh api`` documents for refs/tags/<name> as GitHub returns them."""

    object_sha = "e" * 40 if kind == "tag" else peeled
    ref = {"ref": f"refs/tags/{name}", "object": {"type": kind, "sha": object_sha}}
    tag_object = {"sha": object_sha, "tag": name, "object": {"type": "commit", "sha": peeled}}
    return ref, tag_object


@pytest.mark.parametrize(
    ("ref", "tag_object", "expected", "reason"),
    [
        (None, None, (None, None), None),
        (*_tag_docs("tag", COMMIT), ("tag", COMMIT), None),
        (*_tag_docs("commit", COMMIT), ("commit", None), None),
        (_tag_docs("tag", COMMIT)[0], None, ("tag", None), "was not read"),
        (*_tag_docs("tag", COMMIT, name="v9.9.9"), (None, None), "names 'refs/tags/v9.9.9'"),
        (
            _tag_docs("tag", COMMIT)[0],
            {"sha": "1" * 40, "tag": TAG, "object": {}},
            ("tag", None),
            "not the one",
        ),
        ({"ref": f"refs/tags/{TAG}"}, None, (None, None), "malformed"),
    ],
    ids=[
        "absent",
        "annotated",
        "lightweight",
        "object-unread",
        "other-name",
        "other-object",
        "malformed",
    ],
)
def test_the_tag_state_is_read_from_the_gh_api_documents(
    ref: Any, tag_object: Any, expected: tuple[Any, Any], reason: str | None
) -> None:
    kind, peeled, failures = CHECK.tag_state(TAG, ref, tag_object)
    assert (kind, peeled) == expected
    assert (reason is None) == (failures == [])
    if reason:
        assert reason in failures[0]


def _plan_argv(root: Path, tmp_path: Path, **state: Any) -> list[str]:
    argv = ["plan", "--receipt-root", str(root), "--version", VERSION]
    argv += ["--admitted-commit", COMMIT, "--github-output", str(tmp_path / "out")]
    if state.get("tag"):
        kind, peeled = state["tag"]
        state["ref"], state["object"] = _tag_docs(kind, peeled)
    for key, flag in (
        ("ref", "--tag-ref-json"),
        ("object", "--tag-object-json"),
        ("pypi", "--pypi-json"),
        ("release", "--release-json"),
    ):
        if key in state:
            path = tmp_path / f"{key}.json"
            path.write_text(json.dumps(state[key]), encoding="utf-8")
            argv += [flag, str(path)]
    if "assets" in state:
        argv += ["--release-assets", str(state["assets"])]
    return argv


def _outputs(tmp_path: Path) -> dict[str, str]:
    lines = (tmp_path / "out").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_plan_for_the_backfill_reuses_the_tag_skips_pypi_and_creates_the_release(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    rows = _rows()
    pypi = _pypi([(WHEEL, rows["Wheel sha256"]), (SDIST, rows["Sdist sha256"])])
    code, out = _run(capsys, *_plan_argv(root, tmp_path, tag=("tag", COMMIT), pypi=pypi))
    assert code == 0, out
    outputs = _outputs(tmp_path)
    assert outputs["tag_action"] == "reuse"
    assert outputs["pypi_action"] == "skip"
    assert outputs["release_action"] == "create"
    assert outputs["epoch"] == "1700000000"
    assert outputs["wheel_sha256"] == rows["Wheel sha256"]


def test_plan_for_a_fresh_release_creates_publishes_and_creates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    code, out = _run(capsys, *_plan_argv(root, tmp_path))
    assert code == 0, out
    outputs = _outputs(tmp_path)
    assert (outputs["tag_action"], outputs["pypi_action"], outputs["release_action"]) == (
        "create",
        "publish",
        "create",
    )


def test_plan_for_a_finished_release_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    rows = _rows()
    pypi = _pypi([(WHEEL, rows["Wheel sha256"]), (SDIST, rows["Sdist sha256"])])
    assets = _assets(tmp_path / "assets", WHEEL_BYTES, SDIST_BYTES, sums=_sums(rows))
    argv = _plan_argv(
        root,
        tmp_path,
        tag=("tag", COMMIT),
        pypi=pypi,
        release={"tag_name": TAG, "draft": False},
        assets=assets,
    )
    code, out = _run(capsys, *argv)
    assert code == 0, out
    assert _outputs(tmp_path)["release_action"] == "verify"


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ({"tag": ("tag", "f" * 40)}, "peels to"),
        ({"pypi": _pypi([(WHEEL, "c" * 64), (SDIST, "d" * 64)])}, "is not the admitted"),
        ({"release": {"tag_name": TAG}}, "assets were not downloaded"),
        # PyPI files come only from publish.yml on the tag: any PyPI state for
        # the version without the tag refuses (MEM-CONV-335 F01 made an
        # empty or partial PyPI state otherwise recoverable).
        ({"pypi": _pypi([])}, "but the tag is absent"),
    ],
    ids=["tag-mismatch", "pypi-differs", "release-unverifiable", "pypi-empty"],
)
def test_plan_refuses_any_state_that_is_not_admitted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], state: dict[str, Any], reason: str
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    code, out = _run(capsys, *_plan_argv(root, tmp_path, **state))
    assert code == 1
    assert reason in out
    assert not (tmp_path / "out").exists()


def test_plan_refuses_a_published_version_without_its_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    rows = _rows()
    pypi = _pypi([(WHEEL, rows["Wheel sha256"]), (SDIST, rows["Sdist sha256"])])
    code, out = _run(capsys, *_plan_argv(root, tmp_path, pypi=pypi))
    assert code == 1
    assert "but the tag is absent" in out


def test_the_assets_mode_checks_a_rebuilt_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    good = _assets(tmp_path / "dist", WHEEL_BYTES, SDIST_BYTES)
    argv = ["assets", "--receipt-root", str(root), "--version", VERSION, "--dir", str(good)]
    assert _run(capsys, *argv)[0] == 0
    (good / WHEEL).write_bytes(b"other bytes")
    code, out = _run(capsys, *argv)
    assert code == 1
    assert "is not the admitted" in out


def test_the_assets_mode_writes_the_admitted_sums_only_after_a_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path / "main", _digest_receipt(WHEEL_BYTES, SDIST_BYTES))
    dist = _assets(tmp_path / "dist", WHEEL_BYTES, SDIST_BYTES)
    argv = ["assets", "--receipt-root", str(root), "--version", VERSION, "--dir", str(dist)]
    assert _run(capsys, *argv, "--write-sums")[0] == 0
    assert (dist / "SHA256SUMS").read_text(encoding="utf-8") == _sums(_rows())
    assert _run(capsys, *argv, "--require-sums")[0] == 0
    bad = _assets(tmp_path / "bad", b"other", SDIST_BYTES)
    argv[-1] = str(bad)
    assert _run(capsys, *argv, "--write-sums")[0] == 1
    assert not (bad / "SHA256SUMS").exists()
