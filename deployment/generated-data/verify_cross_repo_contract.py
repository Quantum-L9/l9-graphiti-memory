# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: deployment/generated-data/verify_cross_repo_contract.py
#   layer: repository
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-12-01

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from collections.abc import Iterable
from pathlib import Path

try:
    import yaml
except ImportError as exc:
    raise SystemExit("PyYAML is required") from exc


DEPLOYMENT = Path(__file__).resolve().parent
GENERATED_DATA_AGENT_DIR = Path("environment/agents/generated-data")
CAPABILITY_MANIFEST = "capability-manifest.yaml"
#: Prefix of an ``other_producer_classes`` value: a path in the Cursor-Governance checkout.
CURSOR_PRODUCER_PREFIX = "cursor-governance/"


def locate_cursor_root(explicit: str | None) -> Path:
    candidates = [
        explicit,
        os.environ.get("CURSOR_GOVERNANCE_ROOT"),
        "../Cursor-Governance",
        "../cursor-governance",
        "../../Cursor-Governance",
        "../../cursor-governance",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        root = Path(candidate).expanduser().resolve()
        if (
            root.is_dir()
            and (root / GENERATED_DATA_AGENT_DIR / "adapters" / "graphiti_memory.py").is_file()
        ):
            return root
    raise FileNotFoundError("Cursor-Governance checkout not found")


def strings_in_python(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def extract_known_values(
    strings: Iterable[str],
    expected: set[str],
) -> set[str]:
    return expected & set(strings)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def other_producer_differences(
    declared: object,
    supported_classes: set[str],
    cursor: Path,
) -> tuple[set[str], dict[str, Path], list[str]]:
    """Validate ``candidate_ingress.other_producer_classes`` (D20).

    Returns the exempt classes, their producer files and the differences. A
    declared class is exempt from the generated-data producer check only when
    it is a supported class and its declared Cursor-Governance producer file
    exists and names it. Anything malformed fails closed: nothing is exempted
    from a declaration that cannot be verified.
    """

    if declared is None:
        return set(), {}, []
    if not isinstance(declared, dict):
        return set(), {}, ["other_producer_classes must be a mapping of class to producer path"]
    exempt: set[str] = set()
    files: dict[str, Path] = {}
    differences: list[str] = []
    for name, producer in sorted(declared.items(), key=lambda item: str(item[0])):
        if name not in supported_classes:
            differences.append(f"Other-producer class is not a supported class: {name}")
            continue
        if not isinstance(producer, str) or not producer.startswith(CURSOR_PRODUCER_PREFIX):
            differences.append(
                f"Other-producer class {name} must name a {CURSOR_PRODUCER_PREFIX}<path> producer"
            )
            continue
        relative = Path(producer[len(CURSOR_PRODUCER_PREFIX) :])
        path = (cursor / relative).resolve()
        if relative.is_absolute() or ".." in relative.parts or not path.is_file():
            differences.append(f"Other-producer file for {name} not found: {producer}")
            continue
        if name not in strings_in_python(path):
            differences.append(f"Other-producer file for {name} does not name it: {producer}")
            continue
        exempt.add(name)
        files[name] = path
    return exempt, files, differences


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cursor-root")
    parser.add_argument(
        "--manifest",
        default=str(DEPLOYMENT / CAPABILITY_MANIFEST),
        help="capability manifest to verify (default: the deployed manifest)",
    )
    args = parser.parse_args()

    cursor = locate_cursor_root(args.cursor_root)
    manifest_path = Path(args.manifest)

    producer_files = {
        "candidate": (cursor / GENERATED_DATA_AGENT_DIR / "adapters" / "graphiti_memory.py"),
        "query": (cursor / GENERATED_DATA_AGENT_DIR / "retrieval" / "context_query.py"),
        "reuse": (cursor / GENERATED_DATA_AGENT_DIR / "retrieval" / "reuse_recorder.py"),
        "invalidation": (
            cursor / GENERATED_DATA_AGENT_DIR / "invalidation" / "repository_event_bridge.py"
        ),
    }

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    supported_classes = set(manifest["candidate_ingress"]["supported_classes"])
    reuse_outcomes = set(manifest["reuse"]["supported_outcomes"])
    invalidation_events = set(manifest["invalidation"]["supported_event_types"])

    classifier = cursor / GENERATED_DATA_AGENT_DIR / "runtime" / "classifier.py"
    unit_schema = cursor / GENERATED_DATA_AGENT_DIR / "schemas" / "generated-data-unit.schema.json"
    extra_class_strings: set[str] = set()
    if classifier.is_file():
        extra_class_strings |= strings_in_python(classifier)
    if unit_schema.is_file():
        extra_class_strings |= set(
            json.loads(unit_schema.read_text(encoding="utf-8"))
            .get("properties", {})
            .get("primary_class", {})
            .get("enum", [])
        )
    candidate_strings = strings_in_python(producer_files["candidate"]) | extra_class_strings
    reuse_strings = strings_in_python(producer_files["reuse"])
    invalidation_strings = strings_in_python(producer_files["invalidation"])

    producer_supported = extract_known_values(
        candidate_strings,
        supported_classes | set(manifest["candidate_ingress"]["rejected_classes"]),
    )
    producer_reuse = extract_known_values(
        reuse_strings,
        reuse_outcomes,
    )
    producer_invalidation = extract_known_values(
        invalidation_strings,
        invalidation_events,
    )

    other_classes, other_files, differences = other_producer_differences(
        manifest["candidate_ingress"].get("other_producer_classes"),
        supported_classes,
        cursor,
    )

    missing_supported = supported_classes - producer_supported - other_classes
    if missing_supported:
        differences.append(
            "Producer adapter does not expose expected classes: "
            + ", ".join(sorted(missing_supported))
        )

    missing_reuse = reuse_outcomes - producer_reuse
    if missing_reuse:
        differences.append(
            "Producer reuse recorder does not expose outcomes: " + ", ".join(sorted(missing_reuse))
        )

    # The producer may generate only a subset directly. It must at least support
    # repository path changes for this activation pack.
    if "repository_path_changed" not in invalidation_strings:
        differences.append("Producer invalidation bridge lacks repository_path_changed")

    fixture_candidate = json.loads(
        (DEPLOYMENT / "fixtures" / "governed-candidate.json").read_text(encoding="utf-8")
    )
    fixture_reuse = json.loads(
        (DEPLOYMENT / "fixtures" / "reuse-event.json").read_text(encoding="utf-8")
    )
    fixture_invalidation = json.loads(
        (DEPLOYMENT / "fixtures" / "path-invalidation.json").read_text(encoding="utf-8")
    )

    if fixture_candidate["knowledge"]["primary_class"] not in supported_classes:
        differences.append("Candidate fixture class is not supported")
    if fixture_reuse["outcome"] not in reuse_outcomes:
        differences.append("Reuse fixture outcome is not supported")
    if fixture_invalidation["event_type"] not in invalidation_events:
        differences.append("Invalidation fixture event is not supported")

    result = {
        "graphiti_sha": _git_sha(Path.cwd()),
        "cursor_governance_sha": _git_sha(cursor),
        "producer_files": {
            key: {
                "path": str(path),
                "sha256": sha256(path),
            }
            for key, path in producer_files.items()
        },
        "other_producer_files": {
            name: {
                "path": str(path),
                "sha256": sha256(path),
            }
            for name, path in other_files.items()
        },
        "consumer_files": {
            "manifest": {
                "path": str(manifest_path),
                "sha256": sha256(manifest_path),
            }
        },
        "observed": {
            "producer_supported_classes": sorted(producer_supported),
            "other_producer_classes": sorted(other_classes),
            "producer_reuse_outcomes": sorted(producer_reuse),
            "producer_invalidation_events": sorted(producer_invalidation),
        },
        "compatible": not differences,
        "differences": differences,
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not differences else 1


def _git_sha(root: Path) -> str:
    import subprocess

    completed = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
