# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/test_g34d_fact_assertions.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.4.0
#   updated: 2026-12-02
"""Regression tests for the G34-D fact-search assertions.

The audit counterexample was a response with six facts from the wrong scope
and no marker string: the old tests accepted it because they checked only
"not None" and marker absence. These tests prove the strengthened helper
rejects that response on group identity, the max_facts bound and episode
support, and still accepts a legitimate empty or well-scoped answer.
"""

from __future__ import annotations

import pytest

from tests.qualification.test_graphiti_mcp_http_live import (
    assert_evidence_linked,
    assert_scoped_facts,
)

GROUP = "group-a"
KNOWN = {"episode-1", "episode-2"}


def _fact(*, group_id: str = GROUP, episodes: list[str] | None = None) -> dict:
    return {
        "uuid": "fact-uuid",
        "group_id": group_id,
        "source_node_uuid": "source-uuid",
        "target_node_uuid": "target-uuid",
        "episodes": list(KNOWN) if episodes is None else episodes,
        "fact": "synthetic fact",
    }


def test_an_empty_result_is_valid() -> None:
    assert_scoped_facts([], group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_a_well_scoped_fact_with_episode_support_is_valid() -> None:
    assert_scoped_facts([_fact()], group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_six_facts_from_the_wrong_scope_are_rejected() -> None:
    # The audit's exact counterexample: six facts, another group, no marker.
    facts = [_fact(group_id="group-b") for _ in range(6)]
    with pytest.raises(AssertionError):
        assert_scoped_facts(facts, group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_a_single_fact_from_the_wrong_scope_is_rejected() -> None:
    with pytest.raises(AssertionError):
        assert_scoped_facts(
            [_fact(group_id="group-b")], group_id=GROUP, known_episodes=KNOWN, limit=5
        )


def test_more_than_max_facts_is_rejected_even_in_the_right_scope() -> None:
    facts = [_fact() for _ in range(6)]
    with pytest.raises(AssertionError, match="exceed max_facts"):
        assert_scoped_facts(facts, group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_a_fact_without_episode_support_is_rejected() -> None:
    with pytest.raises(AssertionError, match="no episode support"):
        assert_scoped_facts([_fact(episodes=[])], group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_a_fact_citing_an_episode_outside_the_group_is_rejected() -> None:
    with pytest.raises(AssertionError, match="outside the requested group"):
        assert_scoped_facts(
            [_fact(episodes=["episode-other"])], group_id=GROUP, known_episodes=KNOWN, limit=5
        )


def test_a_fact_without_endpoints_is_rejected() -> None:
    fact = _fact()
    fact["source_node_uuid"] = ""
    with pytest.raises(AssertionError):
        assert_scoped_facts([fact], group_id=GROUP, known_episodes=KNOWN, limit=5)


def test_a_fact_citing_the_confirmed_episode_is_evidence_linked() -> None:
    assert_evidence_linked([_fact(episodes=["episode-1"])], episode_uuid="episode-1")


def test_an_empty_result_is_not_evidence_linked() -> None:
    with pytest.raises(AssertionError):
        assert_evidence_linked([], episode_uuid="episode-1")


def test_facts_citing_only_other_episodes_are_not_evidence_linked() -> None:
    with pytest.raises(AssertionError):
        assert_evidence_linked([_fact(episodes=["episode-2"])], episode_uuid="episode-1")


def test_one_linked_fact_is_enough_even_when_others_are_unlinked() -> None:
    facts = [_fact(episodes=["episode-2"]), _fact(episodes=["episode-1"])]
    assert_evidence_linked(facts, episode_uuid="episode-1")
