"""L3-MCP MCP-06 (operator decision D6): the human door is a documented presence flag.

``L9_MEMORY_HUMAN_DOOR_SECRET`` is a local-stdio presence flag whose value is
never compared, and HTTP never consults it. This is documentation of existing
behaviour: the docstring and an ADR-083 amendment say so, and the behaviour
they describe is pinned here.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from l9_graphite_memory import server
from l9_graphite_memory.config import MemorySettings

ADR_083 = next((Path(__file__).resolve().parents[2] / "docs" / "adr").glob("ADR-083-*.md"))


def test_the_docstring_names_a_presence_flag_whose_value_is_not_compared() -> None:
    doc = inspect.getdoc(server._human_door_principal) or ""
    assert "presence flag" in doc
    assert "never compared" in doc
    assert "HTTP transport never" in doc


def test_adr_083_carries_the_presence_flag_amendment() -> None:
    text = ADR_083.read_text(encoding="utf-8")
    heading = "## Amendment — human door is a local-stdio presence flag (2026-11-22)"
    assert heading in text
    amendment = text.split(heading, 1)[1]
    assert "presence flag" in amendment and "never consults" in amendment


@pytest.mark.parametrize("value", ["x", "any other value", "0"])
def test_any_non_empty_value_opens_the_stdio_door(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("L9_MEMORY_HUMAN_DOOR_SECRET", value)
    principal = server._human_door_principal(MemorySettings())
    assert principal is not None and principal.is_admin


def test_http_never_consults_the_human_door(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L9_MEMORY_HUMAN_DOOR_SECRET", "set")
    monkeypatch.delenv("L9_MEMORY_AGENTS_DOOR_SECRET", raising=False)
    consulted: list[str] = []
    monkeypatch.setattr(
        server, "_human_door_principal", lambda _s: consulted.append("human") or None
    )
    principal = server._http_local_principal(MemorySettings())
    assert consulted == []
    assert not principal.is_admin
