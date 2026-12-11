# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/topology_publication/test_scope_observations.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 1.0.0
#   updated: 2026-12-11

"""Plan contract 1.1.0: ``scope_observations`` is parsed, never consumed, never dropped.

Memory accepts a 1.1.0 plan only while it carries no scope observation. A non-empty
one states scope currentness and retirement (producer ADR-0041), which Memory has no
consumer for. Such a plan is refused whole, in parsing and in both execution modes,
rather than ingested with those statements silently lost. A 1.0.0 plan does not
define the field, and an unknown plan version is refused as before.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.ingestion import (
    TopologyPlanError,
    execute_topology_publication,
    load_publication_plan,
    load_verified_bundle,
)
from l9_graphite_memory.ingestion.topology_publication import (
    SCOPE_OBSERVATIONS_UNCONSUMED,
    TopologyPublicationPlanModel,
)
from l9_graphite_memory.services import MemoryService
from tests.unit.topology_publication.conftest import (
    make_candidate,
    make_plan_document,
    make_topology_bundle,
    write_bundle,
)


def _observation() -> dict[str, Any]:
    """One synthetic observation shaped like the producer's v4.1.0 ``ScopeObservation``."""
    return {
        "operation": "l9.scope-observation",
        "scope_id": "repo:alpha",
        "coverage": "complete",
        "coverage_policy": "l9-topology-scope-currentness",
        "tree_hash": "sha256:" + "6" * 64,
        "exclusions": [],
        "truncations": [],
        "observed": [
            {
                "candidate_id": "c-1",
                "idempotency_key": "l9-topology-publication/v3:" + "7" * 64,
                "disposition": "no-longer-supported",
            }
        ],
        "operation_key": "l9.scope-observation-id/v1:" + "8" * 64,
    }


_ABSENT = object()


def _document(*, plan_version: str, scope_observations: Any = _ABSENT) -> dict[str, Any]:
    document = make_plan_document(
        [make_candidate(candidate_id="c-1", status="eligible")], plan_version=plan_version
    )
    if scope_observations is not _ABSENT:
        document["scope_observations"] = scope_observations
    return document


def _bundle(root: Path, document: dict[str, Any]) -> Path:
    return write_bundle(
        root,
        {"publication-plan.json": document},
        {
            "packet_id": document["plan_id"],
            "packet_type": document["plan_type"],
            "packet_version": document["plan_version"],
            "semantic_hash": document["semantic_hash"],
        },
    )


def _load(root: Path):
    return load_publication_plan(load_verified_bundle(root))


def test_1_1_0_plan_with_empty_scope_observations_parses(tmp_path: Path) -> None:
    plan = _load(_bundle(tmp_path / "plan", _document(plan_version="1.1.0", scope_observations=[])))
    assert plan.plan_version == "1.1.0"
    assert plan.scope_observations == ()


def test_1_1_0_plan_omitting_scope_observations_parses(tmp_path: Path) -> None:
    """The producer defaults the field to empty, so omitting it states nothing."""
    plan = _load(_bundle(tmp_path / "plan", _document(plan_version="1.1.0")))
    assert plan.scope_observations is None


def test_1_1_0_plan_with_a_scope_observation_is_refused_with_the_typed_reason(
    tmp_path: Path,
) -> None:
    root = _bundle(
        tmp_path / "plan", _document(plan_version="1.1.0", scope_observations=[_observation()])
    )
    with pytest.raises(TopologyPlanError) as raised:
        _load(root)
    assert str(raised.value) == (
        f"{SCOPE_OBSERVATIONS_UNCONSUMED}: Memory does not consume scope "
        "observations (plan carries 1)"
    )


@pytest.mark.parametrize("mode", ["preflight", "apply"])
def test_a_scope_observation_refuses_both_execution_modes_and_writes_nothing(
    tmp_path: Path, topology_principal, mode: str
) -> None:
    """Refused at execution too, not only at parse: a model built without parsing still stops."""
    plan = TopologyPublicationPlanModel.model_validate(
        _document(plan_version="1.1.0", scope_observations=[_observation()])
    )
    service = MemoryService(SQLiteRecordStore(tmp_path / "canonical.sqlite3"), NullProjection())
    service.initialize()
    with pytest.raises(TopologyPlanError, match=f"^{SCOPE_OBSERVATIONS_UNCONSUMED}: "):
        execute_topology_publication(
            plan=plan,
            topology_bundle=load_verified_bundle(make_topology_bundle(tmp_path / "topo")),
            principal=topology_principal,
            memory_service=service,
            mode=mode,
        )
    assert service.store.stats()["records"] == 0


@pytest.mark.parametrize("scope_observations", [[], [_observation()]])
def test_1_0_0_plan_carrying_scope_observations_is_refused(
    tmp_path: Path, scope_observations: list[dict[str, Any]]
) -> None:
    root = _bundle(
        tmp_path / "plan",
        _document(plan_version="1.0.0", scope_observations=scope_observations),
    )
    with pytest.raises(
        TopologyPlanError, match="plan version 1.0.0 does not define scope_observations"
    ):
        _load(root)


@pytest.mark.parametrize("plan_version", ["1.2.0", "2.0.0", "0.9.0"])
def test_unknown_plan_version_is_refused(tmp_path: Path, plan_version: str) -> None:
    root = _bundle(tmp_path / "plan", _document(plan_version=plan_version, scope_observations=[]))
    with pytest.raises(TopologyPlanError, match=f"unsupported plan version: {plan_version}"):
        _load(root)


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda o: o.update(surprise=True),
        lambda o: o.update(coverage="total"),
        lambda o: o["observed"][0].update(disposition="retired"),
        lambda o: o.update(operation="memory.ingest"),
    ],
    ids=["extra-field", "unknown-coverage", "unknown-disposition", "wrong-operation"],
)
def test_a_malformed_scope_observation_fails_parsing(tmp_path: Path, corrupt) -> None:
    observation = _observation()
    corrupt(observation)
    root = _bundle(
        tmp_path / "plan", _document(plan_version="1.1.0", scope_observations=[observation])
    )
    with pytest.raises(TopologyPlanError, match="publication plan is invalid"):
        _load(root)
