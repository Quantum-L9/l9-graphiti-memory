"""The remote consumer across processes on one PostgreSQL store (ADR-082, amendment 2026-10-16).

Every actor is its own operating-system process: two (or three) signed-agent
server processes on one fresh PostgreSQL schema, and each consumer call a
separate ``python -m l9_graphite_memory`` process with ``L9_MEMORY_REMOTE_URL``
set, exactly as a hook would invoke ``l9-memory``. Nothing is shared in memory.

Proven here:
- a governed candidate admitted by one agent through one server is hydrated
  by another agent through another server;
- a close replayed through a different server process collapses onto the
  first close record (idempotency is canonical, not per process);
- a phase lock granted through one process verifies through another;
- grants hold across processes (read-only agent, foreign namespace);
- records survive every server process stopping;
- the consumer never opens a local ledger, and a stopped server is a typed
  failure rather than a local answer.

Runs from the source tree and from the installed wheel alone. Skips visibly
without ``L9_MEMORY_TEST_POSTGRES_DSN``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from l9_graphite_memory.authz.signed_assertion import mint_assertion
from tests.integration import test_remote_mcp_postgres_multiprocess as _shared
from tests.integration.remote_mcp_harness import (
    AGENT_KEYS,
    FOREIGN_NAMESPACE,
    HOME_NAMESPACE,
    READER,
    REPOSITORY,
    WRITER,
    identity_body,
    seal,
)

# The shared-store fixtures and server launcher of the ADR-098 PostgreSQL
# proof, reused so both proofs start servers identically.
import_root = _shared.import_root
schema = _shared.schema
server = _shared.server

pytest.importorskip("psycopg2", reason="the shared store requires the [postgres] extra")

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "control_plane"


def _agent_env(agent_id: str) -> dict[str, str]:
    key = AGENT_KEYS[agent_id]
    sealed, mac = seal(identity_body(agent_id), key)
    return {
        "L9_MEMORY_AGENT_ASSERTION": mint_assertion(agent_id, key, ttl_seconds=900),
        "L9_MEMORY_IDENTITY_ASSERTION_JSON": json.dumps(sealed),
        "L9_MEMORY_IDENTITY_ASSERTION_HMAC": mac,
    }


class Consumer:
    """``l9-memory`` invoked as a fresh process per call, as a hook does."""

    def __init__(self, tmp_path: Path, root: Path, *, measure_coverage: bool = True) -> None:
        self.home = tmp_path / "consumer"
        self.home.mkdir()
        self.root = root
        # pytest-cov measures subprocesses through COV_CORE_* variables. A
        # consumer running a package tree other than this one (the pinned
        # 3.1.0 client) is not this package's source, so it is not measured.
        self.measure_coverage = measure_coverage

    def __call__(
        self, url: str, agent: str, argv: list[str], *, stdin: str | None = None
    ) -> tuple[int, Any, Any]:
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("L9_MEMORY_", "GRAPHITI_", "ZEP_"))
            and key != "PYTHONPATH"
            and (self.measure_coverage or not key.startswith("COV_CORE_"))
        }
        env.update(_agent_env(agent))
        env.update(
            {
                "PYTHONPATH": str(self.root),
                "HOME": str(self.home / "home"),
                "L9_MEMORY_DATA_DIR": str(self.home / "data"),
                "L9_MEMORY_STATE_DIR": str(self.home / "state"),
                "L9_MEMORY_JSON_LOGS": "0",
                "L9_MEMORY_REMOTE_URL": url,
            }
        )
        completed = subprocess.run(
            [sys.executable, "-m", "l9_graphite_memory", *argv],
            cwd=self.home,
            env=env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        out = json.loads(completed.stdout) if completed.stdout.strip() else None
        err = json.loads(completed.stderr) if completed.stderr.strip() else None
        return completed.returncode, out, err

    def assert_no_local_ledger(self) -> None:
        ledgers = [p for p in self.home.rglob("*") if p.suffix in {".sqlite3", ".sqlite", ".db"}]
        assert ledgers == [], f"the remote consumer opened a local store: {ledgers}"


def test_lifecycle_spans_server_processes_on_one_postgres_store(
    tmp_path: Path, schema: str, import_root: Path
) -> None:
    consumer = Consumer(tmp_path, import_root)
    candidate = (FIXTURE / "continuation_candidate.json").read_text(encoding="utf-8")
    close_key = f"close-{uuid.uuid4().hex}"
    signature = f"mp-{uuid.uuid4().hex[:24]}"
    with (
        server(tmp_path, schema, root=import_root) as (url_a, dir_a),
        server(tmp_path, schema, root=import_root) as (url_b, dir_b),
    ):
        code, health, _ = consumer(url_a, WRITER, ["health"])
        assert code == 0, health
        assert health["store"]["name"] == "postgres"

        # Governed candidate admission through A, hydration by another agent through B.
        code, admitted, err = consumer(
            url_a, WRITER, ["ingest-governed-candidate"], stdin=candidate
        )
        assert code == 0, err
        assert admitted["storage_committed"] is True
        code, bundle, err = consumer(
            url_b,
            READER,
            ["hydrate", "realign memory control plane", "--group-id", HOME_NAMESPACE],
        )
        assert code == 0, err
        hydrated = {rid for section in bundle["sections"] for rid in section["record_ids"]}
        assert admitted["record_id"] in hydrated

        # Close through A, replay through B: one close record.
        close = [
            "close",
            "--summary",
            "multi-process session",
            "--group-id",
            HOME_NAMESPACE,
            "--repository",
            REPOSITORY,
        ]
        close += ["--session-id", "mp-1", "--idempotency-key", close_key]
        code, first, err = consumer(url_a, WRITER, close)
        assert code == 0, err
        code, replay, err = consumer(url_b, WRITER, close)
        assert code == 0, err
        assert replay["replayed"] is True
        assert replay["record_id"] == first["record_id"]
        assert replay["replay_payload_matched"] is True

        # A phase lock granted through A verifies through B.
        code, lock, err = consumer(
            url_a,
            WRITER,
            ["phase-lock", "mp", "--group-id", HOME_NAMESPACE, "--task-signature", signature],
        )
        assert code == 0, err
        assert lock["granted"] is True, err
        code, verified, err = consumer(
            url_b, WRITER, ["verify-phase-lock", signature, "--group-id", HOME_NAMESPACE]
        )
        assert code == 0, err
        assert verified["valid"] is True, err

        # Grants are the server's, whichever process answers.
        code, refused, _ = consumer(
            url_b,
            READER,
            [
                "write",
                "the reader writes",
                "--group-id",
                HOME_NAMESPACE,
                "--repository",
                REPOSITORY,
            ],
        )
        assert code == 2
        assert refused["status"] == "rejected"
        code, _, err = consumer(url_a, WRITER, ["search", "x", "--group-id", FOREIGN_NAMESPACE])
        assert code == 1
        assert err["error"] == "AuthorizationError"

        for workdir in (dir_a, dir_b):
            ledgers = [p for p in workdir.rglob("*") if p.suffix in {".sqlite3", ".sqlite", ".db"}]
            assert ledgers == []
    consumer.assert_no_local_ledger()


def test_records_outlive_server_processes_and_a_stopped_server_is_not_answered_locally(
    tmp_path: Path, schema: str, import_root: Path
) -> None:
    consumer = Consumer(tmp_path, import_root)
    content = f"durable remote record {uuid.uuid4().hex}"
    with server(tmp_path, schema, root=import_root) as (url_a, _):
        code, written, err = consumer(
            url_a,
            WRITER,
            [
                "write",
                content,
                "--group-id",
                HOME_NAMESPACE,
                "--repository",
                REPOSITORY,
                "--kind",
                "decision",
            ],
        )
        assert code == 0, err
    stopped_url = url_a

    with server(tmp_path, schema, root=import_root) as (url_c, _):
        code, record, err = consumer(url_c, READER, ["get", written["record_id"]])
        assert code == 0, err
        assert record["content"] == content
        assert record["provenance"]["source_agent_id"] == WRITER

    for argv in (["health"], ["get", written["record_id"]]):
        code, out, err = consumer(stopped_url, READER, argv)
        assert code == 1
        assert out is None
        assert err["error"] == "ConnectionError"
        assert err["remote"]["failure_kind"] == "unreachable"
    consumer.assert_no_local_ledger()


def test_read_selectors_cross_the_wire_and_filter_on_the_shared_store(
    tmp_path: Path, schema: str, import_root: Path
) -> None:
    """M-C1 over the remote transport: the server applies ``author``,
    ``recorded_after`` and ``idempotency_key`` and echoes them on the receipt.
    A client that dropped a selector would return the unfiltered set, which
    this case refuses."""

    consumer = Consumer(tmp_path, import_root)
    marker = uuid.uuid4().hex[:12]
    keys = [f"sel-{marker}-{index}" for index in range(3)]
    with server(tmp_path, schema, root=import_root) as (url, _):
        written = []
        for key in keys:
            code, receipt, err = consumer(
                url,
                WRITER,
                [
                    "write",
                    f"selector wire {marker} {key}",
                    "--group-id",
                    HOME_NAMESPACE,
                    "--repository",
                    REPOSITORY,
                ]
                + ["--idempotency-key", key],
            )
            assert code == 0, err
            written.append(receipt["record_id"])

        base = ["search", f"selector wire {marker}", "--group-id", HOME_NAMESPACE]

        code, by_key, err = consumer(url, READER, [*base, "--idempotency-key", keys[1]])
        assert code == 0, err
        assert [hit["record"]["record_id"] for hit in by_key["hits"]] == [written[1]]
        assert by_key["idempotency_key"] == keys[1]
        assert by_key["selector_canonicalization"] == "memory.search-selectors/v2"

        # D27 (3): only 3.1.0 selectors, so the search is answered under v1.
        code, plain, err = consumer(url, READER, base)
        assert code == 0, err
        assert plain["selector_canonicalization"] == "memory.search-selectors/v1"

        code, by_author, err = consumer(url, READER, [*base, "--author", WRITER])
        assert code == 0, err
        assert {hit["record"]["record_id"] for hit in by_author["hits"]} >= set(written)
        assert by_author["author"] == WRITER
        code, by_reader, err = consumer(url, READER, [*base, "--author", READER])
        assert code == 0, err
        assert by_reader["hits"] == []

        code, first, err = consumer(url, READER, [*base, "--idempotency-key", keys[0]])
        assert code == 0, err
        after = first["hits"][0]["record"]["temporal"]["recorded_at"]
        code, later, err = consumer(url, READER, [*base, "--recorded-after", after])
        assert code == 0, err
        later_ids = {hit["record"]["record_id"] for hit in later["hits"]}
        assert written[0] not in later_ids
        assert {written[1], written[2]} <= later_ids
    consumer.assert_no_local_ledger()


#: The 3.1.0 release head: main after M-0 (#208) and the 3.1.0 change summary
#: (#207). D27 names this exact revision as the pinned client.
PINNED_3_1_0_REVISION = "e9ce2ef"


def _pinned_3_1_0_package(tmp_path: Path) -> Path:
    """The whole ``l9_graphite_memory`` package at the 3.1.0 revision, from git.

    Not a vendored copy of one module: the pinned client must run with its own
    contracts and parsing, so the package tree is extracted from the exact
    revision. CI checks out full history (``fetch-depth: 0``); a missing object
    fails this test loudly rather than skipping it.
    """

    root = Path(__file__).resolve().parents[2]
    target = tmp_path / "pinned-3.1.0"
    target.mkdir()
    archive = subprocess.run(
        ["git", "-C", str(root), "archive", PINNED_3_1_0_REVISION, "src/l9_graphite_memory"],
        capture_output=True,
        check=False,
    )
    assert archive.returncode == 0, (
        f"revision {PINNED_3_1_0_REVISION} is not in this checkout: "
        f"{archive.stderr.decode(errors='replace')}"
    )
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive.stdout, check=True)
    package = target / "src"
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from l9_graphite_memory.contracts import requests as r; "
                "print(r.SEARCH_SELECTOR_CANONICALIZATION)"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
        env={
            # Not this package's source, so not measured (COV_CORE_* off).
            **{
                k: v
                for k, v in os.environ.items()
                if k != "PYTHONPATH" and not k.startswith("COV_CORE_")
            },
            "PYTHONPATH": str(package),
        },
    )
    assert probe.stdout.strip() == "memory.search-selectors/v1", probe.stdout
    return package


def test_a_pinned_3_1_0_client_searches_this_server(
    tmp_path: Path, schema: str, import_root: Path
) -> None:
    """D27 (1): the 3.1.0 client, unchanged, searches a server carrying M-C1.

    It sends only v1 selectors, receives a v1 receipt it accepts, and tolerates
    the fields this server added to the receipt (M-0)."""

    pinned = _pinned_3_1_0_package(tmp_path)
    for name in ("writer", "pinned"):
        (tmp_path / name).mkdir()
    writer = Consumer(tmp_path / "writer", import_root)
    old_client = Consumer(tmp_path / "pinned", pinned, measure_coverage=False)
    marker = uuid.uuid4().hex[:12]
    with server(tmp_path, schema, root=import_root) as (url, _):
        code, written, err = writer(
            url,
            WRITER,
            [
                "write",
                f"pinned client {marker}",
                "--group-id",
                HOME_NAMESPACE,
                "--repository",
                REPOSITORY,
            ],
        )
        assert code == 0, err
        code, found, err = old_client(
            url, READER, ["search", f"pinned client {marker}", "--group-id", HOME_NAMESPACE]
        )
        assert code == 0, err
        assert written["record_id"] in [hit["record"]["record_id"] for hit in found["hits"]]
        assert found["selector_canonicalization"] == "memory.search-selectors/v1"
    old_client.assert_no_local_ledger()
