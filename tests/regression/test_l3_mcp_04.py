"""L3-MCP MCP-04: a write whose outcome is unknown is reported as such.

A write that was sent and then timed out, or that the server answered with a
5xx, fails with ``RemoteFailureKind.OUTCOME_UNKNOWN`` and carries the
``idempotency_key`` it was sent under. A write call without a key is given a
client-generated one; a caller's own key is never touched. A timeout before
the request was sent, and every read, keep their existing kinds.
"""

from __future__ import annotations

import urllib.error
from typing import Any

import pytest
from _l3_mcp_support import NOW, FakeOpener, agent_credentials, connected, tool_result

from l9_graphite_memory.remote_client import (
    RemoteFailureKind,
    RemoteMemoryClient,
    RemoteMemoryError,
)

RECEIPT_ARGS = {"namespace": "repo", "content": "a fact"}


def _client(opener: FakeOpener) -> RemoteMemoryClient:
    return connected(
        RemoteMemoryClient("https://memory.example", agent_credentials(), clock=lambda: NOW),
        opener,
    )


def _sent_key(opener: FakeOpener) -> Any:
    return opener.requests[-1][1]["params"]["arguments"].get("idempotency_key")


def test_a_keyless_write_is_given_a_key_and_a_supplied_one_is_kept() -> None:
    opener = FakeOpener(tool_result({}))
    client = _client(opener)
    arguments = dict(RECEIPT_ARGS)
    client.call("write_agent", arguments)
    generated = _sent_key(opener)
    assert isinstance(generated, str) and generated
    assert "idempotency_key" not in arguments  # the caller's dict is not mutated
    client.call("write_agent", {**RECEIPT_ARGS, "idempotency_key": "caller-key"})
    assert _sent_key(opener) == "caller-key"
    client.call("search", {"query": "x"})
    assert _sent_key(opener) is None  # reads are never given a key


@pytest.mark.parametrize("failure", [TimeoutError("read timed out"), 502, 503, 500])
@pytest.mark.parametrize("operation", ["write_agent", "write_governed", "ingest", "close"])
def test_a_sent_write_that_times_out_or_meets_a_5xx_is_outcome_unknown(
    failure: Any, operation: str
) -> None:
    client = _client(FakeOpener(lambda _m: failure))
    with pytest.raises(RemoteMemoryError) as caught:
        client.call(operation, {**RECEIPT_ARGS, "idempotency_key": "k-1"})
    assert caught.value.kind is RemoteFailureKind.OUTCOME_UNKNOWN
    assert caught.value.idempotency_key == "k-1"
    assert caught.value.as_dict()["remote"]["idempotency_key"] == "k-1"


def test_a_read_keeps_its_existing_kinds() -> None:
    with pytest.raises(RemoteMemoryError) as timed_out:
        _client(FakeOpener(lambda _m: TimeoutError("read timed out"))).call("search", {})
    assert timed_out.value.kind is RemoteFailureKind.TIMEOUT
    with pytest.raises(RemoteMemoryError) as server_error:
        _client(FakeOpener(lambda _m: 503)).call("search", {})
    assert server_error.value.kind is RemoteFailureKind.UNREACHABLE


def test_a_write_that_was_never_sent_keeps_its_existing_kinds() -> None:
    not_sent = urllib.error.URLError(TimeoutError("connect timed out"))
    with pytest.raises(RemoteMemoryError) as connect_timeout:
        _client(FakeOpener(lambda _m: not_sent)).call("write_agent", dict(RECEIPT_ARGS))
    assert connect_timeout.value.kind is RemoteFailureKind.TIMEOUT
    refused = urllib.error.URLError(ConnectionRefusedError())
    with pytest.raises(RemoteMemoryError) as unreachable:
        _client(FakeOpener(lambda _m: refused)).call("write_agent", dict(RECEIPT_ARGS))
    assert unreachable.value.kind is RemoteFailureKind.UNREACHABLE
    with pytest.raises(RemoteMemoryError) as forbidden:
        _client(FakeOpener(lambda _m: 403)).call("write_agent", dict(RECEIPT_ARGS))
    assert forbidden.value.kind is RemoteFailureKind.PROTOCOL
