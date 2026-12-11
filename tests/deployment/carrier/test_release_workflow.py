# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/carrier/test_release_workflow.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.0.1
#   updated: 2026-11-23

"""The container release is one thin, admission-gated call to l9-ci-core.

l9-ci-core's container-release action is the only OCI publisher and the only
producer of ``l9.deployment-request/v2``. This file proves the Memory caller
reaches it once, at the pinned v2 producer revision, only after the exact
release is admitted, the carrier proof has run and the same-run Core analysis
gate has passed, and that nothing else in the repository builds, pushes or
dispatches an image.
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
ADMISSION_TOOL = ROOT / "tools" / "assurance" / "verify_release_admission.py"
# l9-ci-core main carrying the l9.deployment-request/v2 producer
# (container-release emits l9.release.requested.v2, the only event l9-deploy accepts).
# Moved from 89c9bc4e to ff4d6c9a on 2026-11-23: .github/actions/container-release
# is the same git tree (b80cf42a) at both revisions, so the producer is unchanged
# byte for byte; analyze-semgrep.yml differs only in two pins inside Core.
CORE = "Quantum-L9/l9-ci-core"
CORE_REVISION = "ff4d6c9a11c28db306caf053463a1e8a705a0048"
CONTAINER_RELEASE = f"{CORE}/.github/actions/container-release@{CORE_REVISION}"
ANALYSIS = f"{CORE}/.github/workflows/analyze-semgrep.yml@{CORE_REVISION}"
FULL_SHA = re.compile(r"@[0-9a-f]{40}$")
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


def test_the_core_publisher_is_called_exactly_once_at_the_v2_producer_revision() -> None:
    every_use = [use for path in sorted(WORKFLOWS.glob("*.y*ml")) for use in _uses(_workflow(path))]
    assert [use for use in every_use if "container-release" in use] == [CONTAINER_RELEASE]
    release_uses = _uses(_jobs()["release"])
    assert CONTAINER_RELEASE in release_uses
    assert _jobs()["analysis"]["uses"] == ANALYSIS
    # Every third-party reference in the caller is immutable.
    assert all(FULL_SHA.search(use) for use in _uses(_workflow())), _uses(_workflow())


def test_no_other_workflow_builds_pushes_or_dispatches_an_image() -> None:
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        for name, job in _workflow(path).get("jobs", {}).items():
            assert not PUBLISHING.search(_runs(job)), f"{path.name}:{name} publishes outside Core"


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
