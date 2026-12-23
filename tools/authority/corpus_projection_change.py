#!/usr/bin/env python3
"""Decide whether a regenerated corpus projection is worth a pull request, and describe it.

The projection records the Quantum-L9/.github revision it was generated from, so
its bytes change on every authority commit. Only a change to the projected
repositories, or to the group registry generated from them, changes what this
package does. This tool compares the working tree with ``HEAD`` with the
provenance left out:

- ``repository_corpus.yaml`` without its ``projection`` block (the recorded
  revision and digests);
- ``config/group_registry.yaml`` as parsed YAML (its header comment carries the
  revision; the packaged mirror is byte-identical and is checked separately).

``--github-output`` receives ``changed=true|false``. ``--body-file`` receives the
pull request text: the repositories added, removed or changed, what that does to
memory grants, and the rollback. Reads only; writes no projection file.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

CORPUS = "src/l9_graphite_memory/resources/repository_corpus.yaml"
REGISTRY = "config/group_registry.yaml"


class ChangeError(RuntimeError):
    pass


def _mapping(raw: str, label: str) -> dict[str, Any]:
    value = yaml.safe_load(raw)
    if not isinstance(value, dict):
        raise ChangeError(f"{label} is not a YAML mapping")
    return value


def _substance(corpus: Mapping[str, Any]) -> dict[str, Any]:
    """The corpus without the block that records where it came from."""

    return {key: value for key, value in corpus.items() if key != "projection"}


def _members(corpus: Mapping[str, Any], label: str) -> dict[str, dict[str, Any]]:
    entries = corpus.get("repositories")
    if not isinstance(entries, list) or not entries:
        raise ChangeError(f"{label} lists no repositories")
    return {str(entry["id"]): entry for entry in entries}


def material_change(
    before_corpus: Mapping[str, Any],
    after_corpus: Mapping[str, Any],
    before_registry: Mapping[str, Any],
    after_registry: Mapping[str, Any],
) -> bool:
    return _substance(before_corpus) != _substance(after_corpus) or before_registry != (
        after_registry
    )


def _listing(entries: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- `{entry['id']}` ({entry['coordinate']['organization']}/"
        f"{entry['coordinate']['repository']}), namespace `{entry['namespace']}`,"
        f" {entry['lifecycle']}"
        for entry in entries
    )


def describe(before_corpus: Mapping[str, Any], after_corpus: Mapping[str, Any]) -> str:
    """The pull request body for this projection."""

    before = _members(before_corpus, "the committed corpus")
    after = _members(after_corpus, "the regenerated corpus")
    projection = after_corpus["projection"]
    added = [after[key] for key in sorted(after.keys() - before.keys())]
    removed = [before[key] for key in sorted(before.keys() - after.keys())]
    changed = [
        after[key] for key in sorted(after.keys() & before.keys()) if after[key] != before[key]
    ]
    source = f"{projection['source_repository']}@{projection['source_revision']}"
    intro = (
        f"Machine-generated projection from {source}. Do not edit the generated corpus or"
        " receipt manually. This pull request is never auto-merged."
    )
    parts = [intro]
    for title, entries in (
        ("Repositories added", added),
        ("Repositories removed", removed),
        ("Repositories changed (new values)", changed),
    ):
        if entries:
            parts.append(f"## {title}\n\n{_listing(entries)}")
    if not (added or removed or changed):
        parts.append("## Repositories\n\nNone added, removed or changed.")
    parts.append(
        "## Effect\n\n"
        "Nothing changes until a release that carries this projection is in use. From then on,"
        " wherever a principal's grant names `@l9-repositories`, that field covers the namespaces"
        " of the current repositories listed here: an added repository is granted, a removed one is"
        " not (ADR-107). A checkout of an added repository resolves to its registered namespace."
    )
    parts.append(
        "## Rollback\n\n"
        "Revert this commit and release again. Stored records are not moved or deleted by either"
        " step. Records written under an added namespace stay there and then need an explicit grant"
        " to be read."
    )
    return "\n\n".join(parts) + "\n"


def _committed(root: Path, path: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), "show", f"HEAD:{path}"],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise ChangeError(f"cannot read the committed {path}: {result.stderr.strip()}")
    return result.stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--github-output", type=Path, required=True)
    parser.add_argument("--body-file", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        before_corpus = _mapping(_committed(args.root, CORPUS), f"HEAD:{CORPUS}")
        after_corpus = _mapping((args.root / CORPUS).read_text(encoding="utf-8"), CORPUS)
        before_registry = _mapping(_committed(args.root, REGISTRY), f"HEAD:{REGISTRY}")
        after_registry = _mapping((args.root / REGISTRY).read_text(encoding="utf-8"), REGISTRY)
        changed = material_change(before_corpus, after_corpus, before_registry, after_registry)
        body = describe(before_corpus, after_corpus)
    except (ChangeError, OSError, KeyError, yaml.YAMLError) as exc:
        sys.stderr.write(f"cannot compare the projection: {exc!r}\n")
        return 1
    args.body_file.write_text(body, encoding="utf-8")
    with args.github_output.open("a", encoding="utf-8") as handle:
        handle.write(f"changed={'true' if changed else 'false'}\n")
    sys.stdout.write(
        "a projected repository or registration changed\n"
        if changed
        else "only the recorded revision and digests moved; no pull request\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
