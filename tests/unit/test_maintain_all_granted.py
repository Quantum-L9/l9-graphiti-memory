"""``l9-memory maintain --all-granted``: one receipt per MAINTAIN grant (D-MAINT).

The C1 scheduled job runs this one command, so it must cover every concrete
namespace the ``nightly-maintenance`` principal is granted, skip wildcard
grants, fail on a principal with no grant, and keep ``--group-id`` exclusive.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from l9_graphite_memory import cli


@pytest.fixture
def maintenance_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    for name in (
        "L9_MEMORY_CONFIG",
        "L9_MEMORY_POSTGRES_DSN",
        "L9_MEMORY_MAINTENANCE_NAMESPACES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("L9_MEMORY_STORE_BACKEND", "sqlite")
    monkeypatch.setenv("L9_MEMORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("L9_MEMORY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("L9_MEMORY_DATABASE_PATH", str(tmp_path / "data" / "memory.sqlite3"))
    monkeypatch.setenv("L9_MEMORY_PROJECTION_BACKEND", "none")
    monkeypatch.setenv("L9_MEMORY_LOCAL_PRINCIPAL_ID", "nightly-maintenance")
    monkeypatch.setenv("L9_MEMORY_LOCAL_TENANT_ID", "l9")
    monkeypatch.chdir(tmp_path)


def _grant(monkeypatch: pytest.MonkeyPatch, namespaces: str) -> None:
    monkeypatch.setenv("L9_MEMORY_LOCAL_READ_NAMESPACES", namespaces)
    monkeypatch.setenv("L9_MEMORY_LOCAL_MAINTAIN_NAMESPACES", namespaces)


def test_all_granted_runs_every_concrete_maintain_grant(
    maintenance_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _grant(monkeypatch, "repo-a,repo-b,team-*")

    code = cli.main(["maintain", "--all-granted", "--reason", "scheduled test run"])

    receipts = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    assert code == 0
    assert [receipt["namespace"] for receipt in receipts] == ["repo-a", "repo-b"]
    # Without --apply the run is a dry run: nothing is applied, and the
    # actor on every receipt is the tenant-qualified maintenance principal.
    assert all(receipt["applied"] is False for receipt in receipts)
    assert {receipt["actor"] for receipt in receipts} == {"l9:nightly-maintenance"}


def test_all_granted_narrows_to_an_override_subset(
    maintenance_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An override may name a subset of the principal's concrete MAINTAIN grants."""

    _grant(monkeypatch, "repo-a,repo-b,team-*")
    monkeypatch.setenv("L9_MEMORY_MAINTENANCE_NAMESPACES", "repo-b")

    code = cli.main(["maintain", "--all-granted", "--reason", "scheduled test run"])

    captured = capsys.readouterr()
    receipts = [json.loads(line) for line in captured.out.splitlines() if line]
    assert code == 0
    assert [receipt["namespace"] for receipt in receipts] == ["repo-b"]
    assert captured.err == ""


def test_all_granted_refuses_an_override_that_widens_authorization(
    maintenance_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _grant(monkeypatch, "repo-a,repo-b")
    monkeypatch.setenv("L9_MEMORY_MAINTENANCE_NAMESPACES", "repo-a,repo-c")

    code = cli.main(["maintain", "--all-granted"])

    captured = capsys.readouterr()
    assert code == 1
    assert "widens authorization" in captured.err
    assert "repo-c" in captured.err
    assert captured.out == ""


def test_blank_override_keeps_every_concrete_grant(
    maintenance_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _grant(monkeypatch, "repo-a,repo-b,team-*")
    monkeypatch.setenv("L9_MEMORY_MAINTENANCE_NAMESPACES", " , ")

    code = cli.main(["maintain", "--all-granted", "--reason", "scheduled test run"])

    captured = capsys.readouterr()
    receipts = [json.loads(line) for line in captured.out.splitlines() if line]
    assert code == 0
    assert [receipt["namespace"] for receipt in receipts] == ["repo-a", "repo-b"]
    assert captured.err == ""


def test_all_granted_refuses_a_principal_without_a_concrete_grant(
    maintenance_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _grant(monkeypatch, "team-*")

    code = cli.main(["maintain", "--all-granted"])

    captured = capsys.readouterr()
    assert code == 1
    assert "no concrete MAINTAIN grant" in captured.err
    assert captured.out == ""


def test_group_id_and_all_granted_are_exclusive(maintenance_env) -> None:
    with pytest.raises(SystemExit) as exited:
        cli.main(["maintain", "--all-granted", "--group-id", "repo-a"])
    assert exited.value.code == 2
