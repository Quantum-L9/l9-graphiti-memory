"""No test source holds a literal credential shape (DOC-2 fixture convention).

Secret scanners (gitleaks, GitGuardian) and readers cannot tell a fake
credential from a real one by its shape. So no file under ``tests/`` may hold:

* a URL that carries a user and password before its host;
* a GitHub token (``gh?_`` + body, ``github_pat_``);
* an AWS access key id (``AKIA`` / ``ASIA`` + 16);
* a Slack token (``xox?-``, ``xapp-``, ``xwfp-``);
* a JWT-shaped triple (``eyJ…`` . ``eyJ…`` . signature).

Tests build such values at runtime with ``tests/secret_fixtures.py`` and use
the ``l9-test-placeholder-<purpose>`` form for arbitrary fake secrets. The
patterns here are built from parts, so this file does not match itself.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.secret_fixtures import credentialed_url, placeholder

TESTS = Path(__file__).resolve().parents[1]
_QUOTE = "\"'`"
_BODY = rf"[^\s{_QUOTE}/@]"
SHAPES: dict[str, re.Pattern[str]] = {
    "credentialed URL": re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*:/" + rf"/{_BODY}*:{_BODY}*@"),
    "GitHub token": re.compile(r"(?<![A-Za-z0-9_])gh[pousr]" + r"_[A-Za-z0-9]{20,}"),
    "GitHub fine-grained token": re.compile(r"github" + r"_pat_[A-Za-z0-9_]{20,}"),
    "AWS access key id": re.compile(
        r"(?<![A-Za-z0-9])(?:AK|AS)" + r"IA[A-Z0-9]{16}(?![A-Za-z0-9])"
    ),
    "Slack token": re.compile(
        r"(?<![A-Za-z0-9])(?:xo" + r"x[a-z]|xa" + r"pp|xw" + r"fp)-[A-Za-z0-9\-]{10,}"
    ),
    "JWT triple": re.compile(
        r"ey" + r"J[A-Za-z0-9_\-]{8,}\.ey" + r"J[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"
    ),
}


def _sources() -> list[Path]:
    paths = []
    for path in sorted(TESTS.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        try:
            path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        paths.append(path)
    return paths


def test_no_test_source_holds_a_literal_credential_shape() -> None:
    sources = _sources()
    assert any(path.name == "test_secret_disclosure.py" for path in sources)
    found = []
    for path in sources:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for name, pattern in SHAPES.items():
                if pattern.search(line):
                    found.append(f"{path.relative_to(TESTS.parent)}:{number}: {name}")
    assert found == [], "build these at runtime (tests/secret_fixtures.py):\n" + "\n".join(found)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("credentialed URL", credentialed_url("https", "u", placeholder("p"), "h.example/x")),
        ("credentialed URL", credentialed_url("redis", "", placeholder("p"), "h.invalid:6379/0")),
        ("GitHub token", "g" + "hp_" + "A" * 36),
        ("GitHub fine-grained token", "git" + "hub_pat_" + "B" * 30),
        ("AWS access key id", "AK" + "IA" + "C" * 16),
        ("Slack token", "xo" + "xb-" + "1" * 12),
        ("JWT triple", "ey" + "J" + "a" * 10 + ".ey" + "J" + "b" * 10 + ".c"),
    ],
)
def test_each_shape_is_detected(name: str, value: str) -> None:
    """The guard is live: every shape it names is caught in a line of source."""

    assert SHAPES[name].search(f'    value = "{value}"')


@pytest.mark.parametrize(
    "line",
    [
        "https://memory.example.test/mcp",
        "postgresql://localhost:5432/l9memtest",
        "redis://localhost:6379/0",
        'credentialed_url("https", "user", placeholder("userinfo"), "memory.example")',
        "l9-test-placeholder-redis-password",
        "commit 5f2b9c1e0d4a7b3c6e8f9a0b1c2d3e4f5a6b7c8d",
    ],
)
def test_ordinary_test_text_is_not_a_credential_shape(line: str) -> None:
    assert not any(pattern.search(line) for pattern in SHAPES.values())


def test_the_fixture_builders_produce_the_shapes_at_runtime() -> None:
    url = credentialed_url("https", "user", placeholder("userinfo"), "memory.example")
    assert url == "https:/" + "/user" + ":l9-test-placeholder-userinfo" + "@memory.example"
    assert placeholder("x") == "l9-test-placeholder-x"
