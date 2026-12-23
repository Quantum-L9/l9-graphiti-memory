# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/group_resolver.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Deterministically map a repository to its configured memory namespace."""

from __future__ import annotations

import os
import re
import subprocess
from fnmatch import fnmatch
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from l9_graphite_memory.config import MemorySettings
from l9_graphite_memory.errors import ConfigurationError

#: A repository with an origin remote but no registry entry (operator decision
#: 2026-11-20: memory works in every repository a session works in). The
#: namespace is derived deterministically from the remote's ``owner/name``; it is
#: an address the caller requests, never a grant. Same name and rule as
#: Cursor-Governance ``ops/memory/namespace_context.py``.
METHOD_DERIVED = "derived_from_remote"
#: ``owner/name`` at the end of an origin URL (https, ssh, scp-like, proxy).
_REMOTE_SLUG = re.compile(r"[:/](?P<owner>[^/:]+)/(?P<name>[^/]+?)(?:\.git)?/?$")
#: The memory store's namespace grammar.
_NAMESPACE_GRAMMAR = re.compile(r"^[a-z][a-z0-9-]{0,61}$")


class GroupResolution(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_id: str | None
    method: str
    readonly: bool
    error: str | None = None
    warning: str | None = None
    matches: tuple[str, ...] = ()
    #: Namespaces the resolved repository wrote under before its namespace
    #: changed: the registry entry's declared ones, and the one its origin
    #: remote derived to before it was registered. Read-only: they keep stored
    #: history reachable and are never a write target.
    legacy_group_ids: tuple[str, ...] = ()


def remote_identity(remote: str | None) -> str | None:
    """``owner/name`` from an origin remote URL, or ``None``."""

    if not remote:
        return None
    match = _REMOTE_SLUG.search(remote.strip())
    if match is None:
        return None
    return f"{match.group('owner')}/{match.group('name')}"


def derive_namespace(identity: str | None) -> str | None:
    """A namespace for an unregistered repository, from its ``owner/name``.

    Lowercase, every run of other characters becomes one hyphen, trimmed
    (``acme/My_Repo`` -> ``acme-my-repo``). ``None`` when the result does not fit
    the memory store's grammar ``^[a-z][a-z0-9-]{0,61}$``.
    """

    if not identity or "/" not in identity:
        return None
    candidate = re.sub(r"[^a-z0-9]+", "-", identity.lower()).strip("-")
    return candidate if _NAMESPACE_GRAMMAR.match(candidate) else None


def _legacy_group_ids(config: Any, forbidden: set[str]) -> tuple[str, ...]:
    if not isinstance(config, dict):
        return ()
    return tuple(
        str(value)
        for value in config.get("legacy_namespaces") or []
        if str(value).strip() and str(value) not in forbidden
    )


def _reserved_namespaces(
    repositories: dict[str, Any], forbidden: set[str], workspace: str
) -> set[str]:
    """Every namespace the registry already gives a meaning; a derivation never takes one."""

    reserved = {str(slug) for slug in repositories} | forbidden | {workspace}
    for config in repositories.values():
        if isinstance(config, dict):
            reserved.update(str(value) for value in config.get("legacy_namespaces") or [])
    return reserved


def _former_namespaces(
    slug: str,
    remote: str,
    repositories: dict[str, Any],
    forbidden: set[str],
    workspace: str,
) -> tuple[str, ...]:
    """Namespaces this checkout wrote under before it resolved to ``slug``.

    The entry's declared legacy namespaces, then the namespace its origin remote
    derived to while the repository was unregistered (ADR-107 amendment
    2026-12-23). A derivation the registry gives another meaning was never
    written to, so it is not reported.
    """

    declared = _legacy_group_ids(repositories.get(slug), forbidden)
    derived = derive_namespace(remote_identity(remote))
    if derived is None or derived in _reserved_namespaces(repositories, forbidden, workspace):
        return declared
    return (*declared, derived)


def registry_path(settings: MemorySettings | None = None) -> Path:
    configured = settings.registry_path if settings else None
    env_path = os.environ.get("L9_MEMORY_REGISTRY_PATH")
    if configured:
        return configured.expanduser()
    if env_path:
        return Path(env_path).expanduser()
    return Path(str(files("l9_graphite_memory.resources").joinpath("group_registry.yaml")))


def load_registry(settings: MemorySettings | None = None) -> dict[str, Any]:
    path = registry_path(settings)
    if not path.is_file():
        raise ConfigurationError(f"group registry not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigurationError("group registry root must be a mapping")
    return dict(raw)


def _git_remote_url(cwd: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "remote", "get-url", "origin"],
            capture_output=True,
            check=False,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def resolve_group(
    cwd: Path | None = None,
    *,
    explicit: str | None = None,
    settings: MemorySettings | None = None,
) -> GroupResolution:
    registry = load_registry(settings)
    forbidden = {str(value) for value in registry.get("forbidden_groups") or []}
    workspace = str(
        registry.get("workspace_group")
        or (settings.workspace_namespace if settings else "l9-workspace")
    )
    current = (cwd or Path.cwd()).resolve()

    selected = (
        explicit or os.environ.get("L9_MEMORY_NAMESPACE") or os.environ.get("GRAPHITI_GROUP_ID")
    )
    if selected:
        selected = selected.strip()
        if selected in forbidden:
            return GroupResolution(
                group_id=None,
                method="explicit",
                readonly=True,
                error=f"forbidden namespace: {selected}",
            )
        return GroupResolution(group_id=selected, method="explicit", readonly=False)

    repositories = registry.get("repos") or {}
    if not isinstance(repositories, dict):
        raise ConfigurationError("registry repos must be a mapping")
    remote = _git_remote_url(current)
    path_text = str(current)
    remote_matches: list[str] = []
    path_matches: list[str] = []
    for slug, raw_config in repositories.items():
        if not isinstance(raw_config, dict):
            continue
        patterns = raw_config.get("remote_patterns") or []
        hints = raw_config.get("path_hints") or []
        if remote and any(fnmatch(remote, str(pattern)) for pattern in patterns):
            remote_matches.append(str(slug))
            continue
        if any(str(hint).casefold() in path_text.casefold() for hint in hints):
            path_matches.append(str(slug))

    # Resolution order is git_remote before path_hint: a checkout nested under a
    # directory carrying another repository's hint keeps its own remote identity.
    unique = tuple(sorted(set(remote_matches or path_matches)))
    if len(unique) == 1:
        return GroupResolution(
            group_id=unique[0],
            method="registry",
            readonly=False,
            matches=unique,
            legacy_group_ids=_former_namespaces(
                unique[0], remote, repositories, forbidden, workspace
            ),
        )
    if len(unique) > 1:
        return GroupResolution(
            group_id=None,
            method="registry",
            readonly=True,
            error=f"ambiguous namespace match: {list(unique)}",
            matches=unique,
        )

    # An unregistered repository with an origin remote gets the namespace its
    # owner/name derives to, unless that namespace already means something in
    # the registry (a registered slug, a legacy namespace, the workspace
    # namespace) or is forbidden. A checkout without a remote derives nothing.
    identity = remote_identity(remote)
    derived = derive_namespace(identity)
    if derived and derived not in _reserved_namespaces(repositories, forbidden, workspace):
        return GroupResolution(
            group_id=derived,
            method=METHOD_DERIVED,
            readonly=False,
            warning=(
                f"repository {identity} is not in the namespace registry; "
                f"namespace {derived!r} is derived from its origin remote"
            ),
        )

    on_failure = str(
        (registry.get("resolution") or {}).get("on_failure") or "abort_write_allow_readonly"
    )
    if on_failure == "abort_write_allow_readonly":
        return GroupResolution(
            group_id=workspace,
            method="fallback_readonly",
            readonly=True,
            warning=f"no repository match for {current}",
        )
    return GroupResolution(
        group_id=None, method="unresolved", readonly=True, error="no namespace match"
    )


def resolve_group_id(
    cwd: Path | None = None,
    explicit: str | None = None,
    settings: MemorySettings | None = None,
) -> dict[str, Any]:
    """Compatibility wrapper returning the v1 dictionary shape."""

    return resolve_group(cwd, explicit=explicit, settings=settings).model_dump(mode="json")
