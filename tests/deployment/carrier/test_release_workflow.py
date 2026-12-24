# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/carrier/test_release_workflow.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.13
#   updated: 2026-12-24

"""The container release is one thin, admission-gated call to l9-ci-core.

l9-ci-core's container-release action is the only OCI publisher and the only
producer of ``l9.deployment-request/v2``. This file proves the Memory caller
reaches it once, at the pinned v2 producer revision, only after the exact
release is admitted, the carrier proof has run and the same-run Core analysis
gate has passed, and that nothing else in the repository builds, pushes or
dispatches an image, except the Graphiti MCP server's own workflow (ADR-022,
amendment 2026-12-24).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.deployment.carrier.profile_contract import IMAGE, ROOT

WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE = WORKFLOWS / "release-container.yml"
DOCKERFILE = ROOT / "Dockerfile"
GRAPHITI = WORKFLOWS / "graphiti-mcp-image.yml"
ADMISSION_TOOL = ROOT / "tools" / "assurance" / "verify_release_admission.py"
BINDINGS = ROOT / ".l9" / "bindings.yaml"
# l9-ci-core carries the l9.deployment-request/v2 producer (container-release
# emits l9.release.requested.v2, the only event l9-deploy accepts). WHICH Core
# revision the caller pins is not this test's to say: .l9/bindings.yaml enrolls
# the pins in the binding engine (class core-ref, channel v2), and the engine's
# own pull request moves them. This test proves the shape the engine must keep:
# one publisher call, both Core call sites at one full SHA, each marked with the
# binding's channel.
CORE = "Quantum-L9/l9-ci-core"
CONTAINER_RELEASE_SURFACE = ".github/actions/container-release"
ANALYSIS_SURFACE = ".github/workflows/analyze-semgrep.yml"
FULL_SHA = re.compile(r"@[0-9a-f]{40}$")
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_CORE_PIN = re.compile(
    r"^\s*(?:-\s*)?uses:\s*(?P<repository>[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)/"
    r"(?P<surface>[^@\s]+)@(?P<ref>[^\s#]+)\s*(?:#\s*(?P<comment>\S.*?))?\s*$"
)
PUBLISHING = re.compile(r"--push\b|docker\s+(login|push)\b|\bghcr\.io\b|/dispatches\b")


def _workflow(path: Path = RELEASE) -> dict[str, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _jobs() -> dict[str, Any]:
    jobs: dict[str, Any] = _workflow()["jobs"]
    return jobs


def _uses(document: Any) -> list[str]:
    if isinstance(document, dict):
        found = [document["uses"]] if isinstance(document.get("uses"), str) else []
        return found + [use for value in document.values() for use in _uses(value)]
    if isinstance(document, list):
        return [use for value in document for use in _uses(value)]
    return []


def _runs(job: dict[str, Any]) -> str:
    return "\n".join(str(step.get("run", "")) for step in job.get("steps", []))


def _step(job: str, name: str) -> dict[str, Any]:
    matches = [s for s in _jobs()[job]["steps"] if s.get("name") == name]
    assert len(matches) == 1, name
    step: dict[str, Any] = matches[0]
    return step


def test_dispatch_is_the_only_trigger() -> None:
    # PyYAML reads the bare `on:` key as boolean True.
    triggers = _workflow()[True]
    assert set(triggers) == {"workflow_dispatch"}
    assert triggers["workflow_dispatch"]["inputs"]["environment"]["options"] == ["production"]


def _core_binding() -> dict[str, Any]:
    """The binding that governs the release workflow's Core pins."""
    document = yaml.safe_load(BINDINGS.read_text(encoding="utf-8"))
    governing = [
        binding
        for binding in document["bindings"]
        if binding.get("file") == RELEASE.relative_to(ROOT).as_posix()
    ]
    assert len(governing) == 1, governing
    binding: dict[str, Any] = governing[0]
    assert binding["producer"] == CORE
    assert binding["class"] == "core-ref"
    assert binding["version_source"] == {"kind": "core-qualified"}
    return binding


def _verify_core_caller(release_text: str, other_texts: list[str], channel: str) -> str:
    """The one Core revision the release workflow pins, or AssertionError.

    Both Core call sites (the analysis gate and the publisher) are pinned at the
    same full 40-hex SHA and marked with the binding's channel; the publisher is
    Core's container-release action and is called exactly once across every
    workflow.
    """
    pins = [
        match
        for line in release_text.splitlines()
        if (match := _CORE_PIN.match(line)) and match["repository"] == CORE
    ]
    surfaces = sorted(pin["surface"] for pin in pins)
    assert surfaces == sorted([ANALYSIS_SURFACE, CONTAINER_RELEASE_SURFACE]), surfaces
    for pin in pins:
        assert _REVISION.fullmatch(pin["ref"]), f"{pin['surface']} pins {pin['ref']!r}"
        assert pin["comment"] == channel, f"{pin['surface']} is not marked # {channel}"
    revisions = {pin["ref"] for pin in pins}
    assert len(revisions) == 1, f"Core call sites pin different revisions: {sorted(revisions)}"
    publishers = [
        line.split("uses:", 1)[1].split("#", 1)[0].strip()
        for text in [release_text, *other_texts]
        for line in text.splitlines()
        if "uses:" in line and "container-release" in line.split("#", 1)[0]
    ]
    (revision,) = revisions
    assert publishers == [f"{CORE}/{CONTAINER_RELEASE_SURFACE}@{revision}"], publishers
    return revision


def _workflow_texts() -> tuple[str, list[str]]:
    others = [
        path.read_text(encoding="utf-8")
        for path in sorted(WORKFLOWS.glob("*.y*ml"))
        if path != RELEASE
    ]
    return RELEASE.read_text(encoding="utf-8"), others


def test_the_core_publisher_is_called_exactly_once_at_the_v2_producer_revision() -> None:
    channel = _core_binding()["channel"]
    assert channel == "v2"
    release_text, others = _workflow_texts()
    revision = _verify_core_caller(release_text, others, channel)
    container_release = f"{CORE}/{CONTAINER_RELEASE_SURFACE}@{revision}"
    every_use = [use for path in sorted(WORKFLOWS.glob("*.y*ml")) for use in _uses(_workflow(path))]
    assert [use for use in every_use if "container-release" in use] == [container_release]
    assert container_release in _uses(_jobs()["release"])
    assert _jobs()["analysis"]["uses"] == f"{CORE}/{ANALYSIS_SURFACE}@{revision}"
    # Every third-party reference in the caller is immutable.
    assert all(FULL_SHA.search(use) for use in _uses(_workflow())), _uses(_workflow())


_MAIN = "ff4d6c9a11c28db306caf053463a1e8a705a0048"


def _swap_core_revision(text: str, revision: str) -> str:
    current = _verify_core_caller(text, [], "v2")
    return text.replace(current, revision)


@pytest.mark.parametrize(
    "revision",
    [_MAIN, "5fdd4742e76e85cabb12aeff30a0ce1866ea3a3c"],
    ids=["main-ff4d6c9a", "engine-pr-5fdd4742"],
)
def test_the_caller_check_holds_for_any_revision_the_engine_moves_to(revision: str) -> None:
    release_text, others = _workflow_texts()
    moved = _swap_core_revision(release_text, revision)
    assert _verify_core_caller(moved, others, "v2") == revision


def _broken(mutate: Any) -> str:
    release_text, _ = _workflow_texts()
    return str(mutate(release_text))


@pytest.mark.parametrize(
    ("mutate", "others", "reason"),
    [
        (
            lambda t: t.replace(_verify_core_caller(t, [], "v2"), "v2", 1),
            [],
            "a floating tag instead of a full SHA",
        ),
        (
            lambda t: t.replace(
                _verify_core_caller(t, [], "v2"), _verify_core_caller(t, [], "v2")[:12]
            ),
            [],
            "an abbreviated SHA",
        ),
        (
            lambda t: t.replace(CONTAINER_RELEASE_SURFACE + "@", ".github/actions/container-push@"),
            [],
            "the wrong Core action path",
        ),
        (
            lambda t: t.replace(" # v2\n", "\n", 1),
            [],
            "a Core pin without its # v2 channel comment",
        ),
        (
            lambda t: t.replace(" # v2\n", " # v1\n", 1),
            [],
            "a Core pin marked with another channel",
        ),
        (
            lambda t: t.replace(_verify_core_caller(t, [], "v2"), "0" * 40, 1),
            [],
            "two different Core SHAs",
        ),
        (
            lambda t: t,
            [
                (
                    "jobs:\n  again:\n    steps:\n      - uses: "
                    f"{CORE}/{CONTAINER_RELEASE_SURFACE}@{_MAIN} # v2\n"
                )
            ],
            "a second container-release call",
        ),
    ],
    ids=[
        "floating-tag",
        "short-sha",
        "wrong-action-path",
        "missing-channel-comment",
        "wrong-channel-comment",
        "two-shas",
        "second-call",
    ],
)
def test_the_caller_check_refuses(mutate: Any, others: list[str], reason: str) -> None:
    broken = _broken(mutate)
    assert broken != _workflow_texts()[0] or others, reason
    with pytest.raises(AssertionError):
        _verify_core_caller(broken, others, "v2")


def test_no_other_workflow_builds_pushes_or_dispatches_an_image() -> None:
    for path in sorted(set(WORKFLOWS.glob("*.y*ml")) - {GRAPHITI}):
        for name, job in _workflow(path).get("jobs", {}).items():
            assert not PUBLISHING.search(_runs(job)), f"{path.name}:{name} publishes outside Core"


def test_the_graphiti_image_is_published_from_main_and_deploys_nothing() -> None:
    workflow = _workflow(GRAPHITI)
    assert set(workflow[True]) == {"push", "workflow_dispatch"}
    assert workflow[True]["push"]["branches"] == ["main"]
    assert workflow["permissions"] == {}
    assert set(workflow["jobs"]) == {"image"}
    job = workflow["jobs"]["image"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    assert "environment" not in job
    # Never a tag that could be taken for the service's own image.
    assert job["env"] == {"TAG": IMAGE + ":graphiti-mcp-${{ github.sha }}"}
    runs = _runs(job)
    assert runs.count("docker push") == 1
    assert 'docker push --quiet "$TAG"' in runs
    assert "/dispatches" not in runs
    assert "secrets." not in GRAPHITI.read_text(encoding="utf-8")
    assert "${{" not in runs
    assert all(FULL_SHA.search(use) for use in _uses(workflow))


def test_the_release_needs_admission_carrier_proof_and_a_passing_same_run_gate() -> None:
    release = _jobs()["release"]
    assert set(release["needs"]) == {"admission", "carrier-smoke", "analysis"}
    assert "needs.analysis.outputs.gate-status == 'pass'" in release["if"]
    assert "startsWith(github.ref, 'refs/tags/v')" in release["if"]
    assert _jobs()["carrier-smoke"]["needs"] == "admission"
    assert _jobs()["analysis"]["needs"] == "admission"
    # The operator's release authorization is the protected `release` environment.
    assert release["environment"] == "release"
    publish = _step("release", "Publish and request deployment")["with"]
    assert publish["deployment-profile"] == ".l9/deployment.yaml"
    assert publish["image-repository"] == IMAGE
    assert publish["analysis-artifact"] == "${{ needs.analysis.outputs.artifact-name }}"
    assert publish["matrix-id"] == _jobs()["analysis"]["with"]["matrix-id"] == "release-semgrep"
    assert publish["source-revision-build-arg-name"] == "L9_SOURCE_REVISION"
    assert _jobs()["analysis"]["with"]["profile"] == "release"
    assert _jobs()["analysis"]["with"]["event"] == "release"


def test_only_the_release_job_may_write_packages() -> None:
    assert _workflow()["permissions"] == {"contents": "read"}
    for name, job in _jobs().items():
        writes = job.get("permissions", {}).get("packages") == "write"
        assert writes == (name == "release"), name


def test_the_emitted_deployment_request_becomes_a_release_asset() -> None:
    """Core's binding dispatcher re-emits the request published with the Release.

    l9-ci-core tools/l9_bindings/dispatch.py reads ``deployment-request.json``
    from the release; container-release writes it to
    ``.l9/release/deployment-request.json`` and exposes no output for it.
    """
    keep = _step("release", "Keep the emitted deployment request")
    assert keep["uses"].startswith("actions/upload-artifact@")
    assert FULL_SHA.search(keep["uses"])
    assert keep["with"]["path"] == ".l9/release/deployment-request.json"
    assert keep["with"]["if-no-files-found"] == "error"
    names = [step.get("name") for step in _jobs()["release"]["steps"]]
    assert names.index("Publish and request deployment") < names.index(
        "Keep the emitted deployment request"
    )
    # A refused dispatch fails the publisher after the image is out. The request it
    # wrote must survive that, or the published image could never be deployed.
    assert keep["if"] == (
        "${{ !cancelled() && hashFiles('.l9/release/deployment-request.json') != '' }}"
    )
    # The job holding packages and id-token never writes the Release.
    assert _jobs()["release"]["permissions"]["contents"] == "read"

    asset = _jobs()["release-asset"]
    assert asset["needs"] == "release"
    assert asset["permissions"] == {"contents": "write"}
    download = asset["steps"][0]
    assert download["uses"].startswith("actions/download-artifact@")
    assert FULL_SHA.search(download["uses"])
    assert download["with"]["name"] == keep["with"]["name"]
    bound = _step("release-asset", "Require the request to describe this release")["run"]
    assert '.schema == "l9.deployment-request/v2"' in bound
    assert ".source.commit_sha == $sha" in bound
    assert '--arg sha "$GITHUB_SHA"' in bound
    attach = _step("release-asset", "Attach deployment-request.json to the Release for the tag")
    assert (
        'gh release upload "$GITHUB_REF_NAME" request/deployment-request.json --clobber'
        in attach["run"]
    )
    for step in asset["steps"][1:]:
        assert "${{" not in step["run"], step["name"]
        assert "set -euo pipefail" in step["run"], step["name"]


def test_the_private_tag_fetch_authenticates_as_github_git_requires() -> None:
    """github.com git HTTP takes the job token only as Basic x-access-token.

    A Bearer header is refused and git falls back to an interactive prompt,
    which is how v3.4.0 and v3.4.1 both failed exact-release admission
    ("could not read Username", runs 46983022442 and 47156041979).
    """
    fetch = _step("admission", "Fetch the release tag object")
    run = fetch["run"]
    assert fetch["env"]["FETCH_TOKEN"] == "${{ github.token }}"
    assert "printf 'x-access-token:%s' \"${FETCH_TOKEN}\" | base64 -w0" in run
    assert 'http.extraheader="AUTHORIZATION: basic ${basic}"' in run
    assert "authorization: bearer" not in run.lower()
    assert "::add-mask::${basic}" in run


def test_admission_binds_an_annotated_tag_to_the_admitted_exact_release() -> None:
    guard = _step("admission", "Require a release tag run")["run"]
    assert 'GITHUB_REF_TYPE" != tag' in guard
    assert "^refs/tags/v[0-9]+\\.[0-9]+\\.[0-9]+$" in guard
    annotated = _step("admission", "Require an annotated tag on the run's exact commit")["run"]
    assert 'git cat-file -t "$GITHUB_REF")" = tag' in annotated
    assert '"$GITHUB_REF^{commit}")" = "$GITHUB_SHA"' in annotated
    record = _step("admission", "Check out the release admission record (default branch)")
    assert record["with"]["ref"] == "${{ github.event.repository.default_branch }}"
    verify = _step("admission", "Verify the exact-release admission")["run"]
    assert "tools/assurance/verify_release_admission.py" in verify
    for argument in (
        "--admission-root build/release-admission",
        "--artifact-dir dist",
        '--source-revision "$GITHUB_SHA"',
        '--tag "$GITHUB_REF_NAME"',
    ):
        assert argument in verify
    assert "${{" not in _runs(_jobs()["admission"])
    assert not any(
        step.get("continue-on-error") for job in _jobs().values() for step in job.get("steps", [])
    )


def test_the_carrier_proof_cannot_pass_by_skipping() -> None:
    smoke = _jobs()["carrier-smoke"]
    assert "--push" not in _runs(smoke)
    suite = _step("carrier-smoke", "Run the carrier suite against the image")
    assert suite["env"]["L9_MEMORY_TEST_CARRIER_IMAGE"] == "l9-graphite-memory:carrier-smoke"
    assert "tests/deployment/carrier" in suite["run"]
    assert "^SKIPPED" in _step("carrier-smoke", "Fail if any carrier test skipped")["run"]


def test_every_piped_run_step_fails_when_any_command_in_the_pipe_fails() -> None:
    # GitHub runs an unspecified Linux shell as `bash -e {0}`, which has no
    # pipefail: `pytest ... | tee log` then exits with tee's status and a
    # failing test passes the step. Only an explicit `shell: bash` runs
    # `bash --noprofile --norc -eo pipefail {0}` (workflow syntax, "defaults.run.shell").
    workflow = _workflow()
    workflow_shell = workflow.get("defaults", {}).get("run", {}).get("shell")
    piped = []
    for name, job in _jobs().items():
        job_shell = job.get("defaults", {}).get("run", {}).get("shell", workflow_shell)
        for step in job.get("steps", []):
            if "|" in str(step.get("run", "")):
                piped.append((name, step.get("name")))
                assert step.get("shell", job_shell) == "bash", (name, step.get("name"))
    assert ("carrier-smoke", "Run the carrier suite against the image") in piped


@pytest.mark.parametrize(
    ("tag", "source", "expected"),
    [
        ("v3.0.0", "0" * 40, "no release admission receipt"),
        ("v3.0.1", "0" * 40, "release tag 'v3.0.1' is not v3.0.0"),
    ],
    ids=["unadmitted", "tag-mismatched"],
)
def test_the_admission_the_workflow_runs_refuses_an_unadmitted_release(
    tmp_path: Path, tag: str, source: str, expected: str
) -> None:
    import subprocess
    import sys

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "l9_graphite_memory-3.0.0-py3-none-any.whl").write_bytes(b"wheel")
    (dist / "l9_graphite_memory-3.0.0.tar.gz").write_bytes(b"sdist")
    result = subprocess.run(
        [
            sys.executable,
            str(ADMISSION_TOOL),
            "--admission-root",
            str(tmp_path / "default-branch"),
            "--artifact-dir",
            str(dist),
            "--version",
            "3.0.0",
            "--source-revision",
            source,
            "--tag",
            tag,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert expected in result.stdout + result.stderr


def test_the_dockerfile_is_the_profile_carrier() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    # Bases are pinned by digest; the source revision is mandatory and the one
    # the release action passes.
    froms = re.findall(r"^FROM\s+(\S+)", text, flags=re.MULTILINE)
    assert len(froms) == 2, froms
    assert all("@sha256:" in image for image in froms), froms
    assert "ARG L9_SOURCE_REVISION" in text
    assert "--extra server --extra postgres" in text
    # Dependencies come from wheels only; no third-party setup script runs.
    assert "--no-build --no-install-project" in text
    assert "--no-deps --no-build" in text
    assert re.search(r"^EXPOSE 8200$", text, flags=re.MULTILINE)
    assert re.search(r"^USER 10001:10001$", text, flags=re.MULTILINE)
    assert "L9_MEMORY_STORE_BACKEND=postgres" in text
    # Settings loading mkdirs these; under a read-only root they must pre-exist,
    # and must not be writable by the service.
    assert "install -d -o root -g root -m 0555" in text
    assert "L9_MEMORY_DATA_DIR=/var/lib/l9-memory/data" in text
    assert "L9_MEMORY_STATE_DIR=/var/lib/l9-memory/state" in text
    assert "--host 0.0.0.0 --port 8200" in text
    assert "/readyz" in text
    for refused in (
        "L9_MEMORY_STORE_BACKEND must be postgres",
        "L9_MEMORY_POSTGRES_DSN is required",
        "L9_MEMORY_HTTP_AUTH_REQUIRED must be true",
        "is not a hosted door (ADR-100)",
        "L9_MEMORY_HTTP_AUTH_MODE must be oauth, the hosted door (ADR-100, ADR-102)",
        "L9_MEMORY_HTTP_OAUTH_ISSUER is required by the hosted OAuth door (ADR-102)",
        "L9_MEMORY_PROJECTION_BACKEND must be none",
        "L9_MEMORY_PROJECTION_RUNTIME must be legacy or manifest",
        "L9_MEMORY_GRAPH_BACKEND must be none when L9_MEMORY_PROJECTION_RUNTIME=legacy",
        "L9_MEMORY_GRAPH_BACKEND must be neo4j when L9_MEMORY_PROJECTION_RUNTIME=manifest",
        "L9_MEMORY_PROJECTION_MANIFEST is required",
        "L9_MEMORY_GRAPH_NEO4J_URI is required when L9_MEMORY_GRAPH_BACKEND=neo4j",
        "GRAPHITI_MCP_URL is required when L9_MEMORY_PROJECTION_RUNTIME=manifest",
        "L9_MEMORY_ACTIVE_BACKEND must be none",
    ):
        assert refused in text
    # ADR-100: no door is baked into the image (the profile pins it), and both
    # retired doors are refused by name.
    assert "L9_MEMORY_HTTP_AUTH_MODE=" not in text.replace("L9_MEMORY_HTTP_AUTH_MODE=${", "")
    assert "signed-agent|bearer)" in text
    guard = text[text.index("refuse() {") : text.index("exec l9-memory-server")]
    # The door is decided last, after every store and backend check.
    assert guard.rindex("L9_MEMORY_HTTP_AUTH_MODE") > guard.rindex("L9_MEMORY_ACTIVE_BACKEND")
    head = 'case "${L9_MEMORY_HTTP_AUTH_MODE:-}" in'
    door = guard[guard.index(head) + len(head) :]
    arms = [arm for arm in door.split(";;") if ")" in arm and "esac" not in arm]
    # Exactly one arm admits, the literal oauth, and only with an issuer; every
    # other value (unset included, through *) refuses (ADR-102, issue #108).
    assert [arm.split(")", 1)[0].strip() for arm in arms] == ["oauth", "signed-agent|bearer", "*"]
    admitted, *refused = arms
    assert '[ -n "${L9_MEMORY_HTTP_OAUTH_ISSUER:-}" ]' in admitted
    assert "|| refuse " in admitted
    assert all("refuse " in arm for arm in refused), refused
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "*" in ignore, "the build context is an allow-list"
