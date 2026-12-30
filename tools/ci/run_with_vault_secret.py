#!/usr/bin/env python3
"""Run a command with one Infisical secret, read at run time (ADR-093).

A secret copied into GitHub goes stale when it is renewed in Infisical. This
reads it from there instead, in the job that needs it:

1. ask GitHub for this job's own identity token (the job needs
   `id-token: write`; nothing is stored in GitHub);
2. exchange it at Infisical for a short-lived access token of the named
   machine identity;
3. read exactly one secret, mask it in the log, and replace this process with
   the command, whose environment holds the value in `--into`.

The value is written once, in the `::add-mask::` command, which GitHub's runner
consumes and does not log, and never to a file. The command does not inherit the
means to ask GitHub for another token. Everything fails closed:
a missing setting, a refused login or an empty value stops the job with one
plain sentence, and nothing falls back to a stored secret.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from typing import Any

API = "https://app.infisical.com"
AUDIENCE = "https://github.com/Quantum-L9"
TOKEN_URL = "ACTIONS_ID_TOKEN_REQUEST_URL"
TOKEN_BEARER = "ACTIONS_ID_TOKEN_REQUEST_TOKEN"
TIMEOUT_SECONDS = 30
_NAME = re.compile(r"[A-Z][A-Z0-9_]*")


class VaultError(RuntimeError):
    """One sentence for the log. It never holds a token, a value or a response body."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the bearer to another address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _call(step: str, url: str, *, bearer: str = "", form: Mapping[str, str] | None = None) -> Any:
    if not url.startswith("https://"):
        raise VaultError(f"{step}: the address is not https")
    request = urllib.request.Request(
        url, data=urllib.parse.urlencode(form).encode() if form is not None else None
    )
    if bearer:
        request.add_header("Authorization", f"Bearer {bearer}")
    try:
        with urllib.request.build_opener(_NoRedirect).open(
            request, timeout=TIMEOUT_SECONDS
        ) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as exc:
        raise VaultError(f"{step}: refused with HTTP {exc.code}") from None
    except (OSError, ValueError) as exc:
        raise VaultError(f"{step}: no usable answer ({type(exc).__name__})") from None


def _text(step: str, document: Any, *path: str) -> str:
    for key in path:
        document = document.get(key) if isinstance(document, dict) else None
    if not isinstance(document, str) or not document.strip():
        raise VaultError(f"{step}: the answer holds no {path[-1]}")
    return document


def read_secret(
    name: str, *, identity: str, project: str, environment: str, env: Mapping[str, str]
) -> str:
    """The value of one secret at `/` of a project environment."""

    if not identity.strip():
        raise VaultError(
            "no Infisical identity id is set, so the model key cannot be read; "
            "see docs/graph-intelligence/QUALIFICATION.md, The LLM key"
        )
    if not env.get(TOKEN_URL) or not env.get(TOKEN_BEARER):
        raise VaultError("GitHub offers no identity token; the job needs id-token: write")
    joiner = "&" if "?" in env[TOKEN_URL] else "?"
    step = "GitHub identity token"
    assertion = _text(
        step,
        _call(
            step,
            env[TOKEN_URL] + joiner + urllib.parse.urlencode({"audience": AUDIENCE}),
            bearer=env[TOKEN_BEARER],
        ),
        "value",
    )
    step = "Infisical login"
    access = _text(
        step,
        _call(
            step,
            f"{API}/api/v1/auth/oidc-auth/login",
            form={"identityId": identity.strip(), "jwt": assertion},
        ),
        "accessToken",
    )
    step = "Infisical project"
    listing = _call(step, f"{API}/api/v1/projects", bearer=access)
    projects = listing.get("projects") if isinstance(listing, dict) else None
    matches = [
        item
        for item in (projects if isinstance(projects, list) else [])
        if isinstance(item, dict) and item.get("slug") == project
    ]
    if len(matches) != 1:
        raise VaultError(f"{step}: the identity cannot see exactly one project named {project}")
    query = urllib.parse.urlencode(
        {
            "projectId": _text(step, matches[0], "id"),
            "environment": environment,
            "secretPath": "/",
            # The defaults are true, and would read other secrets too.
            "expandSecretReferences": "false",
            "includeImports": "false",
        }
    )
    step = f"Infisical secret {name}"
    document = _call(step, f"{API}/api/v4/secrets/{name}?{query}", bearer=access)
    found = document.get("secret") if isinstance(document, dict) else None
    # Without the readValue permission Infisical answers 200 and a placeholder.
    if isinstance(found, dict) and found.get("secretValueHidden") is not False:
        raise VaultError(f"{step}: the identity may see it but not read its value")
    value = _text(step, document, "secret", "secretValue").strip()
    if any(ord(character) < 32 for character in value):
        raise VaultError(f"{step}: the value holds a control character")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--secret", required=True, help="the secret's name in Infisical")
    parser.add_argument("--into", required=True, help="the variable the command reads")
    parser.add_argument("--project", required=True, help="the Infisical project slug")
    parser.add_argument("--environment", default="prod")
    parser.add_argument("--identity-variable", default="L9_QUAL_INFISICAL_IDENTITY_ID")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("name the command to run after --")
    for name in (args.secret, args.into):
        if not _NAME.fullmatch(name):
            parser.error("--secret and --into take upper-case names")
    try:
        value = read_secret(
            args.secret,
            identity=os.environ.get(args.identity_variable, ""),
            project=args.project,
            environment=args.environment,
            env=os.environ,
        )
    except VaultError as exc:
        sys.stdout.write(f"::error::{exc}\n")
        return 1
    # GitHub's one way to hide a value it does not know: the runner takes this line,
    # masks the value from here on and does not echo the line (actions/runner,
    # AddMaskCommandExtension). Outside a runner this is never reached: read_secret
    # needs the runner's identity token. `%` starts an escape, so it is escaped.
    sys.stdout.write("::add-mask::" + value.replace("%", "%25") + "\n")
    # The mask must reach the log before the command writes to it.
    sys.stdout.flush()
    child = {k: v for k, v in os.environ.items() if k not in (TOKEN_URL, TOKEN_BEARER)}
    child[args.into] = value
    try:
        os.execvpe(command[0], command, child)
    except OSError as exc:
        sys.stdout.write(f"::error::cannot start {command[0]} ({type(exc).__name__})\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
