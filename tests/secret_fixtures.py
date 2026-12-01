"""Fixture builders for fake credentials (DOC-2 fixture convention).

Test sources hold no literal credential shape: no URL that carries a user and
password before its host, and no vendor token. A test that needs one assembles it at runtime from
parts, so secret scanners see no credential in the source, and a reader sees
at once that the value is fake. Arbitrary fake secrets use the
``l9-test-placeholder-<purpose>`` form. A value that is shaped on purpose
(special characters, percent-encoding) keeps its shape and is still assembled
here. ``tests/unit/test_fixture_secret_shapes.py`` enforces the rule.
"""

from __future__ import annotations

PLACEHOLDER_PREFIX = "l9-test-placeholder-"


def placeholder(purpose: str) -> str:
    """An obviously fake secret value, named for its purpose."""

    return PLACEHOLDER_PREFIX + purpose


def credentialed_url(scheme: str, user: str, password: str, location: str) -> str:
    """A URL whose userinfo is ``user`` and ``password``, assembled at runtime."""

    return scheme + "://" + user + ":" + password + "@" + location
