# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/conformance/active/test_l3_adp_19.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-11-22

"""ADP-19: the ports module names adapter modules that exist."""

from __future__ import annotations

import importlib
import re

from l9_graphite_memory.active import ports


def test_ports_docstring_names_real_modules() -> None:
    doc = ports.__doc__ or ""
    assert "l9_graphite_memory.active.adapters" not in doc
    named = re.findall(r"`(l9_graphite_memory\.active\.[a-z_]+)`", doc)
    assert named
    for module in named:
        importlib.import_module(module)
