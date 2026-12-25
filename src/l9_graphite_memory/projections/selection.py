# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/projections/selection.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-07-26
"""Which active records a projection target receives (ADR-084, amendment 2026-12-25).

Every projected record costs a paid extraction, one at a time per namespace. The
records a session leaves about itself, its continuation, its close and the pull
requests it published, are the bulk of what arrives. They are read by tag and
recency (``hydrate``), never by meaning, so they stay in the canonical store and
are not projected.
"""

from __future__ import annotations

from collections.abc import Iterable

#: A record that carries any of these tags is not projected.
UNPROJECTED_TAGS: tuple[str, ...] = ("session_continuation", "session-close")


def is_projected(tags: Iterable[str]) -> bool:
    """Whether a record with ``tags`` is delivered to projection targets."""

    return not set(UNPROJECTED_TAGS).intersection(tags)
