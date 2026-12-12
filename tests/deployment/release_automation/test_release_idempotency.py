# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/release_automation/test_release_idempotency.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-12

"""MEM-CONV-335 F01: a release is idempotent, not only serialized.

Serialization (test_release_concurrency.py) makes two runs for one version
wait for each other. It does not stop the second from uploading again, and PyPI
files are immutable: a receipt-triggered release and a manual dispatch of the
same version both saw the version absent, both dispatched publish.yml, and the
later upload failed. Idempotency is decided from the receipt digests: publish
compares PyPI's files with the receipt before uploading. Equal is success
with no upload; a different digest refuses; an absent file is uploaded. The
GitHub Release is create-or-verify and the tag is never moved.

These tests drive the real decision code, ``scripts/release_receipt_check.py``
(``plan``, ``pypi``, ``upload``), through a model of release.yml and
publish.yml whose upload behaviour is read from publish.yml itself. PyPI and
GitHub are in-memory fakes with PyPI's immutability. Nothing touches the
network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "release_receipt_check.py"
PUBLISH = ROOT / ".github" / "workflows" / "publish.yml"
VERSION = "3.2.0"
TAG = f"v{VERSION}"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
TAG_OBJECT = "fedcba9876543210fedcba9876543210fedcba98"
WHEEL = f"l9_graphite_memory-{VERSION}-py3-none-any.whl"
SDIST = f"l9_graphite_memory-{VERSION}.tar.gz"
WHEEL_BYTES = b"admitted wheel bytes"
SDIST_BYTES = b"admitted sdist bytes"
PYPI_ACTION = "pypa/gh-action-pypi-publish@"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_receipt_check_f01", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _receipt_root(base: Path) -> Path:
    rows = {
        "Package": f"`l9-graphite-memory` `{VERSION}`",
        "Admitted source": f"`{COMMIT}`",
        "Wheel": f"`{WHEEL}`",
        "Wheel sha256": f"`{_sha(WHEEL_BYTES)}`",
        "Sdist": f"`{SDIST}`",
        "Sdist sha256": f"`{_sha(SDIST_BYTES)}`",
        "Build recipe": "`scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1700000000`",
    }
    body = "\n".join(f"| {key} | {value} |" for key, value in rows.items())
    receipts = base / "docs" / "receipts"
    receipts.mkdir(parents=True)
    (receipts / f"l9-memory-release-{VERSION}.md").write_text(
        f"# release admission\n\n| Coordinate | Value |\n|---|---|\n{body}\n", encoding="utf-8"
    )
    return base


class Interrupted(RuntimeError):
    """The publish job died between two file uploads."""


class FileExists(RuntimeError):
    """PyPI's answer to a second upload of a file name: files are immutable."""


@dataclass
class FakePyPI:
    files: dict[str, bytes] = field(default_factory=dict)
    uploads: list[str] = field(default_factory=list)
    interrupt_after: int | None = None

    def document(self) -> dict[str, Any] | None:
        if not self.files:
            return None  # PyPI answers 404 for a version with no files
        return {
            "urls": [
                {"filename": name, "digests": {"sha256": _sha(data)}}
                for name, data in sorted(self.files.items())
            ]
        }

    def upload(self, path: Path) -> None:
        if self.interrupt_after is not None and len(self.uploads) >= self.interrupt_after:
            self.interrupt_after = None
            raise Interrupted(path.name)
        if path.name in self.files:
            raise FileExists(f"400 File already exists: {path.name}")
        self.files[path.name] = path.read_bytes()
        self.uploads.append(path.name)


@dataclass
class FakeGitHub:
    tag: bool = False
    tags_created: int = 0
    releases_created: int = 0
    release_assets: dict[str, bytes] | None = None
    container_dispatches: int = 0


@dataclass
class World:
    tmp: Path
    pypi: FakePyPI
    github: FakeGitHub
    receipt_root: Path
    counter: int = 0

    def scratch(self, label: str) -> Path:
        self.counter += 1
        path = self.tmp / f"{self.counter:03d}-{label}"
        path.mkdir(parents=True)
        return path


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path, FakePyPI(), FakeGitHub(), _receipt_root(tmp_path / "main"))


def _write_json(path: Path, document: Any) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _outputs(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())


def _dist(world: World) -> Path:
    """The publish job's one build: byte-equal to the receipt (reproducible)."""

    dist = world.scratch("dist")
    (dist / WHEEL).write_bytes(WHEEL_BYTES)
    (dist / SDIST).write_bytes(SDIST_BYTES)
    return dist


# -- publish.yml, as the workflow file wires it --------------------------------


def _publish_steps() -> list[dict[str, Any]]:
    document = yaml.safe_load(PUBLISH.read_text(encoding="utf-8"))
    steps = document["jobs"]["validate-and-publish"]["steps"]
    assert isinstance(steps, list)
    return steps


@dataclass
class PublishWiring:
    """What publish.yml does before and at the PyPI upload, read from the file."""

    decision: bool  # a step runs the receipt-digest check before the upload
    skip_existing: bool  # the upload skips files PyPI already holds
    packages_dir: str


def _publish_wiring() -> PublishWiring:
    steps = _publish_steps()
    upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith(PYPI_ACTION))
    decision = any(
        "release_receipt_check.py upload" in str(step.get("run", "")) for step in steps[:upload]
    )
    inputs = steps[upload].get("with", {})
    return PublishWiring(
        decision=decision,
        skip_existing=str(inputs.get("skip-existing", "false")).lower() == "true",
        packages_dir=str(inputs["packages-dir"]).rstrip("/"),
    )


def publish_run(world: World) -> str:
    """One publish.yml run on the tag: ``success``, ``refused`` or ``failed``."""

    dist = _dist(world)
    wiring = _publish_wiring()
    assert wiring.packages_dir == "dist", "the upload ships the validated dist/"
    if wiring.decision:
        out = world.scratch("publish-out")
        argv = [
            "upload",
            "--receipt-root",
            str(world.receipt_root),
            "--version",
            VERSION,
            "--dist",
            str(dist),
            "--github-output",
            str(out / "GITHUB_OUTPUT"),
        ]
        document = world.pypi.document()
        if document is not None:
            argv += ["--pypi-json", str(_write_json(out / "pypi.json", document))]
        if CHECK.main(argv) != 0:
            return "refused"
    try:
        for path in sorted(dist.iterdir()):
            # twine --skip-existing: a file name PyPI already holds is skipped.
            if wiring.skip_existing and path.name in world.pypi.files:
                continue
            world.pypi.upload(path)
    except (Interrupted, FileExists):
        return "failed"
    return "success"


# -- release.yml: tag job (plan, tag, dispatch) and the later jobs ------------


@dataclass
class TagJob:
    outputs: dict[str, str]
    publish: str | None = None  # outcome of the publish.yml run it dispatched


def _tag_documents(world: World, scratch: Path) -> list[str]:
    if not world.github.tag:
        return []
    ref = {"ref": f"refs/tags/{TAG}", "object": {"type": "tag", "sha": TAG_OBJECT}}
    obj = {"sha": TAG_OBJECT, "tag": TAG, "object": {"type": "commit", "sha": COMMIT}}
    return [
        "--tag-ref-json",
        str(_write_json(scratch / "ref.json", ref)),
        "--tag-object-json",
        str(_write_json(scratch / "tag.json", obj)),
    ]


def _release_documents(world: World, scratch: Path) -> list[str]:
    if world.github.release_assets is None:
        return []
    assets = scratch / "release-assets"
    assets.mkdir()
    for name, data in world.github.release_assets.items():
        (assets / name).write_bytes(data)
    release = {"tag_name": TAG, "draft": False}
    return [
        "--release-json",
        str(_write_json(scratch / "release.json", release)),
        "--release-assets",
        str(assets),
    ]


def plan(world: World) -> dict[str, str] | None:
    scratch = world.scratch("plan")
    argv = [
        "plan",
        "--receipt-root",
        str(world.receipt_root),
        "--version",
        VERSION,
        "--admitted-commit",
        COMMIT,
        "--github-output",
        str(scratch / "GITHUB_OUTPUT"),
        *_tag_documents(world, scratch),
        *_release_documents(world, scratch),
    ]
    document = world.pypi.document()
    if document is not None:
        argv += ["--pypi-json", str(_write_json(scratch / "pypi.json", document))]
    if CHECK.main(argv) != 0:
        return None
    return _outputs(scratch / "GITHUB_OUTPUT")


def tag_job(world: World) -> TagJob | None:
    """Plan, create the tag if planned, and dispatch publish.yml if planned."""

    outputs = plan(world)
    if outputs is None:
        return None
    if outputs["tag_action"] == "create":
        assert not world.github.tag, "REST refuses to create an existing ref"
        world.github.tag = True
        world.github.tags_created += 1
    return TagJob(outputs)


def _pypi_equals_receipt(world: World) -> bool:
    scratch = world.scratch("pypi-check")
    document = world.pypi.document() or {"urls": []}
    argv = [
        "pypi",
        "--receipt-root",
        str(world.receipt_root),
        "--version",
        VERSION,
        "--pypi-json",
        str(_write_json(scratch / "pypi.json", document)),
    ]
    return CHECK.main(argv) == 0


def later_jobs(world: World, job: TagJob) -> str:
    """github-release, verify and container for one release run."""

    if job.outputs["pypi_action"] == "publish" and job.publish != "success":
        return "failed"  # gh run watch --exit-status on the dispatched run
    if not _pypi_equals_receipt(world):
        return "failed"
    # The create step re-reads the Release first: create-or-verify.
    if job.outputs["release_action"] == "create" and world.github.release_assets is None:
        sums = CHECK.sha256sums(CHECK.read_receipt(world.receipt_root, VERSION)[0])
        world.github.release_assets = {
            WHEEL: WHEEL_BYTES,
            SDIST: SDIST_BYTES,
            "SHA256SUMS": sums.encode(),
        }
        world.github.releases_created += 1
    verified = plan(world)
    if verified is None or (
        verified["tag_action"],
        verified["pypi_action"],
        verified["release_action"],
    ) != ("reuse", "skip", "verify"):
        return "failed"
    world.github.container_dispatches += 1
    return "success"


def release_run(world: World) -> str:
    job = tag_job(world)
    if job is None:
        return "refused"
    if job.outputs["pypi_action"] == "publish":
        job.publish = publish_run(world)
    return later_jobs(world, job)


def _published_once(world: World) -> None:
    assert sorted(world.pypi.uploads) == sorted([WHEEL, SDIST])
    assert world.pypi.files == {WHEEL: WHEEL_BYTES, SDIST: SDIST_BYTES}


# -- the eight scenarios -------------------------------------------------------


def test_1_receipt_push_and_manual_dispatch_of_one_version(world: World) -> None:
    # The receipt push starts release.yml; an operator dispatches it by hand
    # for the same version. The tag jobs serialize per version, so the second
    # plans after the first created the tag but before its publish ran: both
    # see PyPI without the version and both dispatch publish.yml.
    pushed = tag_job(world)
    dispatched = tag_job(world)
    assert pushed is not None and dispatched is not None
    assert pushed.outputs["pypi_action"] == dispatched.outputs["pypi_action"] == "publish"
    assert dispatched.outputs["tag_action"] == "reuse"
    # publish.yml's group runs the two publishes one after the other.
    pushed.publish = publish_run(world)
    dispatched.publish = publish_run(world)
    assert (pushed.publish, dispatched.publish) == ("success", "success")
    assert later_jobs(world, pushed) == "success"
    assert later_jobs(world, dispatched) == "success"
    _published_once(world)
    assert world.github.tags_created == 1
    assert world.github.releases_created == 1


def test_2_a_second_release_before_the_first_publish_completes(world: World) -> None:
    first = tag_job(world)
    assert first is not None
    # The first publish is queued, not finished, when the second run plans.
    second = tag_job(world)
    assert second is not None and second.outputs["pypi_action"] == "publish"
    first.publish = publish_run(world)
    second.publish = publish_run(world)
    assert second.publish == "success", "the queued second publish must not re-upload"
    assert [later_jobs(world, first), later_jobs(world, second)] == ["success", "success"]
    _published_once(world)
    assert world.github.releases_created == 1


def test_3_a_second_release_after_the_first_completes(world: World) -> None:
    assert release_run(world) == "success"
    # release.yml again: every step is already in the admitted state.
    again = tag_job(world)
    assert again is not None
    assert again.outputs == {**again.outputs, "tag_action": "reuse", "pypi_action": "skip"}
    assert again.outputs["release_action"] == "verify"
    assert later_jobs(world, again) == "success"
    # publish.yml again on the same tag (a tag push by another credential or
    # a manual dispatch): success, nothing uploaded.
    assert publish_run(world) == "success"
    _published_once(world)
    assert world.github.tags_created == 1
    assert world.github.releases_created == 1


def test_4_identical_artifacts_already_on_pypi_succeed_without_an_upload(world: World) -> None:
    world.github.tag = True
    world.pypi.files = {WHEEL: WHEEL_BYTES, SDIST: SDIST_BYTES}
    assert publish_run(world) == "success"
    assert world.pypi.uploads == []


@pytest.mark.parametrize(
    "on_pypi",
    [
        {WHEEL: b"other wheel bytes", SDIST: SDIST_BYTES},
        {WHEEL: b"other wheel bytes"},
        {WHEEL: WHEEL_BYTES, SDIST: SDIST_BYTES, "l9_graphite_memory-extra.whl": b"x"},
    ],
    ids=["digest-differs", "differs-and-partial", "unadmitted-file"],
)
def test_5_mismatched_artifacts_on_pypi_fail_closed(
    world: World, on_pypi: dict[str, bytes]
) -> None:
    world.github.tag = True
    world.pypi.files = dict(on_pypi)
    # The decision refuses before any upload: no attempt, PyPI unchanged.
    assert publish_run(world) == "refused"
    assert world.pypi.uploads == []
    assert world.pypi.files == on_pypi
    # And release.yml refuses at plan time.
    assert release_run(world) == "refused"
    assert world.github.releases_created == 0


def test_6_an_interrupted_publish_then_recovery(world: World) -> None:
    world.pypi.interrupt_after = 1  # the job dies after the first file
    assert release_run(world) == "failed"
    assert len(world.pypi.files) == 1
    assert world.github.releases_created == 0
    # Recovery: run the release again. The partial PyPI state is publishable,
    # and only the missing file is uploaded.
    recovered = tag_job(world)
    assert recovered is not None and recovered.outputs["pypi_action"] == "publish"
    recovered.publish = publish_run(world)
    assert recovered.publish == "success"
    assert later_jobs(world, recovered) == "success"
    _published_once(world)
    assert world.github.tags_created == 1
    assert world.github.releases_created == 1


def test_7_a_repeated_github_release_is_created_once_then_verified(world: World) -> None:
    # Two runs both plan release=create before either creates it.
    first, second = tag_job(world), tag_job(world)
    assert first is not None and second is not None
    assert first.outputs["release_action"] == second.outputs["release_action"] == "create"
    first.publish = publish_run(world)
    second.publish = publish_run(world)
    assert later_jobs(world, first) == "success"
    assert later_jobs(world, second) == "success"
    assert world.github.releases_created == 1
    # A third run verifies the Release and changes nothing.
    assert release_run(world) == "success"
    assert world.github.releases_created == 1
    _published_once(world)


def test_8_a_stage_failure_and_retry_has_no_duplicate_downstream_effects(world: World) -> None:
    # publish.yml dies after the wheel; release.yml's github-release job then
    # fails on the dispatched run's failure.
    world.pypi.interrupt_after = 1
    job = tag_job(world)
    assert job is not None
    job.publish = publish_run(world)
    assert job.publish == "failed"
    assert later_jobs(world, job) == "failed"
    # Retry: re-run the failed publish.yml run, then the release run's failed
    # jobs (github-release, verify, container) with the tag job's outputs.
    job.publish = publish_run(world)
    assert job.publish == "success"
    assert later_jobs(world, job) == "success"
    _published_once(world)  # each file uploaded exactly once
    assert world.github.tags_created == 1
    assert world.github.releases_created == 1
    assert world.github.container_dispatches == 1


# -- the wiring the model reads, and the decision code ------------------------


def test_publish_checks_pypi_against_the_receipt_before_a_skip_existing_upload() -> None:
    wiring = _publish_wiring()
    assert wiring.decision, "the PyPI upload must follow the receipt-digest check"
    assert wiring.skip_existing, "a file PyPI holds (proven admitted) must not fail the upload"
    assert wiring.packages_dir == "dist"
    steps = _publish_steps()
    names = [step.get("name") for step in steps]
    admission = names.index("Verify the exact-release admission")
    [decision] = [
        i for i, s in enumerate(steps) if "release_receipt_check.py upload" in str(s.get("run", ""))
    ]
    upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith(PYPI_ACTION))
    assert admission < decision < upload
    # The check runs exactly when publication would; a refusal stops the job.
    assert steps[decision]["if"] == steps[upload]["if"] == steps[admission]["if"]
    assert not steps[decision].get("continue-on-error")
    run = str(steps[decision]["run"])
    # The checker comes from the default-branch admission checkout, never the tag.
    assert "python build/release-admission/scripts/release_receipt_check.py upload" in run
    assert "--receipt-root build/release-admission" in run
    # PyPI 404 means absent; any other non-200 answer stops the run.
    assert '200) args+=(--pypi-json "$RUNNER_TEMP/pypi.json")' in run
    assert "404) ;;" in run
    assert "exit 1" in run
    assert "${{" not in run


def _rows(tmp_path: Path) -> dict[str, str]:
    rows, failures = CHECK.read_receipt(_receipt_root(tmp_path), VERSION)
    assert failures == []
    return rows


def _doc(files: dict[str, bytes]) -> dict[str, Any]:
    return {"urls": [{"filename": n, "digests": {"sha256": _sha(b)}} for n, b in files.items()]}


def test_decide_pypi_publishes_a_partial_upload_and_refuses_a_foreign_digest(
    tmp_path: Path,
) -> None:
    rows = _rows(tmp_path)
    assert CHECK.decide_pypi(rows, None) == ("publish", [])
    assert CHECK.decide_pypi(rows, _doc({WHEEL: WHEEL_BYTES})) == ("publish", [])
    assert CHECK.decide_pypi(rows, _doc({WHEEL: WHEEL_BYTES, SDIST: SDIST_BYTES})) == ("skip", [])
    action, failures = CHECK.decide_pypi(rows, _doc({WHEEL: b"other"}))
    assert action is None and any("is not the admitted" in failure for failure in failures)
    # The post-publish check still requires every admitted file.
    assert CHECK.check_pypi(rows, _doc({WHEEL: WHEEL_BYTES})) == [
        f"PyPI does not list the admitted file {SDIST}"
    ]


def test_the_upload_plan_refuses_a_dist_that_is_not_the_admitted_bytes(tmp_path: Path) -> None:
    rows = _rows(tmp_path / "main")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / WHEEL).write_bytes(b"rebuilt differently")
    (dist / SDIST).write_bytes(SDIST_BYTES)
    names, failures = CHECK.plan_upload(rows, None, dist)
    assert names == [] and any("is not the admitted" in failure for failure in failures)


def test_the_upload_mode_names_what_remains_and_writes_nothing_else(tmp_path: Path) -> None:
    root = _receipt_root(tmp_path / "main")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / WHEEL).write_bytes(WHEEL_BYTES)
    (dist / SDIST).write_bytes(SDIST_BYTES)
    pypi = _write_json(tmp_path / "pypi.json", _doc({WHEEL: WHEEL_BYTES}))
    out = tmp_path / "GITHUB_OUTPUT"
    argv = ["upload", "--receipt-root", str(root), "--version", VERSION, "--dist", str(dist)]
    assert CHECK.main([*argv, "--pypi-json", str(pypi), "--github-output", str(out)]) == 0
    assert _outputs(out) == {"upload": "true", "upload_files": SDIST}
    assert sorted(path.name for path in dist.iterdir()) == sorted([WHEEL, SDIST])
