# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/active/redis_adapters.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Redis 7.2+ adapters for active-memory ports.

The optional `redis` dependency is imported lazily, keeping the base
package importable without Redis support installed.
"""

from __future__ import annotations

import contextlib
import json
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from l9_graphite_memory.active.deployment import (
    ActiveDeployment,
    derive_deployment_hash,
)
from l9_graphite_memory.active.errors import (
    ActiveMemoryUnavailableError,
    ContextVersionConflictError,
    LeaseExpiredError,
    LeaseHeldError,
)
from l9_graphite_memory.active.models import (
    ActiveContext,
    ActiveContextDraft,
    ActiveObservation,
    AgentEvent,
    AgentEventType,
    AgentIdentity,
    AgentLease,
    AgentPresence,
    AgentScope,
    AgentStatus,
    AgentSubscription,
    LeaseGrant,
)

Clock = Callable[[], datetime]


def _redis_modules() -> tuple[Any, type[Exception], type[Exception]]:
    try:
        import redis.asyncio as redis
        from redis.exceptions import NoScriptError, RedisError

        return redis, NoScriptError, RedisError
    except ImportError as exc:
        raise ActiveMemoryUnavailableError(
            "Redis adapter requires optional dependency redis>=5,<7"
        ) from exc


def _default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (tuple, frozenset)):
        return list(value)
    raise TypeError(type(value).__name__)


def _dump(value: Any) -> str:
    return json.dumps(asdict(value), default=_default, separators=(",", ":"), sort_keys=True)


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _identity(data: Mapping[str, Any]) -> AgentIdentity:
    return AgentIdentity(
        agent_id=data["agent_id"],
        instance_id=data["instance_id"],
        role=data["role"],
        principal_id=data["principal_id"],
        capabilities=frozenset(data.get("capabilities", [])),
        session_id=data.get("session_id"),
        memory_group_ids=tuple(data.get("memory_group_ids", [])),
        metadata=data.get("metadata", {}),
    )


def _presence(data: Mapping[str, Any]) -> AgentPresence:
    return AgentPresence(
        identity=_identity(data["identity"]),
        status=AgentStatus(data["status"]),
        deployment_id=data["deployment_id"],
        started_at=_dt(data["started_at"]),
        heartbeat_at=_dt(data["heartbeat_at"]),
        expires_at=_dt(data["expires_at"]),
        presence_version=data["presence_version"],
    )


def _observation(data: Mapping[str, Any]) -> ActiveObservation:
    return ActiveObservation(
        observation_id=data["observation_id"],
        kind=data["kind"],
        summary=data["summary"],
        created_at=_dt(data["created_at"]),
        confidence=data.get("confidence"),
        relevance=data.get("relevance"),
        source_reference=data.get("source_reference"),
        promotable=data.get("promotable", False),
    )


def _draft(data: Mapping[str, Any]) -> ActiveContextDraft:
    return ActiveContextDraft(
        objective=data.get("objective"),
        status=AgentStatus(data["status"]),
        working_on=tuple(data.get("working_on", [])),
        blockers=tuple(data.get("blockers", [])),
        observations=tuple(_observation(o) for o in data.get("observations", [])),
        graph_references=tuple(data.get("graph_references", [])),
    )


def _context(data: Mapping[str, Any]) -> ActiveContext:
    return ActiveContext(
        agent_id=data["agent_id"],
        instance_id=data["instance_id"],
        role=data["role"],
        deployment_id=data["deployment_id"],
        group_id=data["group_id"],
        draft=_draft(data["draft"]),
        version=data["version"],
        updated_at=_dt(data["updated_at"]),
        expires_at=_dt(data["expires_at"]),
        schema_version=data.get("schema_version", 1),
    )


@dataclass(slots=True)
class RedisHealth:
    """Result of the startup capability probe the deployment contract requires.

    ``capabilities`` names each probe step that completed (``ping``,
    ``scalar``, ``sorted_set``, ``publish``). ``connectivity`` is ``healthy``
    only when every step the adapter needs completed; ``authentication`` is
    ``failed`` when the server refused the credential, ``authenticated``
    otherwise.
    """

    backend: str = "redis"
    connectivity: str = "healthy"
    authentication: str = "authenticated"
    capabilities: tuple[str, ...] = ()
    error: str | None = None


def _classify_failure(exc: Exception) -> tuple[str, str]:
    """Map a Redis failure to (connectivity, authentication) for the probe."""

    try:
        from redis.exceptions import AuthenticationError, NoPermissionError
    except ImportError:  # pragma: no cover - redis extra missing
        return "unavailable", "unknown"
    if isinstance(exc, AuthenticationError):
        return "unavailable", "failed"
    if isinstance(exc, NoPermissionError):
        return "healthy", "insufficient_acl"
    return "unavailable", "unknown"


@dataclass(slots=True)
class RedisPage:
    items: tuple[AgentPresence, ...]
    next_cursor: str | None


# Lua prelude shared by every lifecycle script. The lease value is JSON
# {"lease_id", "expires_at" (ISO), "expires_epoch" (seconds)}; the script judges
# expiry against ARGV "now" (the adapter's clock), never the key's TTL, so the
# Redis adapter answers exactly as the in-memory reference adapter does.
_LUA_LEASE = """
local function lease_of(raw)
  if not raw then return nil, nil end
  local ok, d = pcall(cjson.decode, raw)
  if ok and type(d) == 'table' then
    return tostring(d.lease_id or ''), tonumber(d.expires_epoch)
  end
  return raw, nil
end
local function live(expires, now)
  return expires == nil or expires > now
end
"""


class RedisActiveStore:
    """Redis ActiveStore using bounded keys, TTLs, indexes, and Lua CAS.

    Every lifecycle operation (register, renew, unregister, put_context) is one
    Lua script that verifies the lease id, its expiry and the record version
    and performs every write in the same atomic step (ADR-067 amendment,
    2026-11-22). No lease check happens outside the script that writes.
    """

    # KEYS: presence, lease, index.
    # ARGV: lease_id, now, lease_value, lease_ttl, presence_tail, presence_ttl,
    #       member, score.
    # Returns {-3} for a live foreign lease, else {presence_version}.
    _REGISTER = (
        _LUA_LEASE
        + """
local held_id, held_exp = lease_of(redis.call('GET', KEYS[2]))
local now = tonumber(ARGV[2])
if held_id and held_id ~= ARGV[1] and live(held_exp, now) then return {-3} end
local v = 1
local prev = redis.call('GET', KEYS[1])
if prev then
  local ok, d = pcall(cjson.decode, prev)
  if ok and type(d) == 'table' and tonumber(d.presence_version) then
    v = tonumber(d.presence_version) + 1
  end
end
redis.call('SET', KEYS[1], '{"presence_version":' .. v .. ARGV[5], 'EX', ARGV[6])
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[4])
redis.call('ZADD', KEYS[3], ARGV[8], ARGV[7])
return {v}
"""
    )

    # KEYS: presence, lease, index.
    # ARGV: lease_id, now, lease_value, lease_ttl, expected_presence_version,
    #       presence_json, presence_ttl, member, score.
    # Returns {-2} lease missing/foreign/lapsed or presence gone, {-5} presence
    # changed since it was read, else {1}.
    _RENEW = (
        _LUA_LEASE
        + """
local held_id, held_exp = lease_of(redis.call('GET', KEYS[2]))
if not held_id or held_id ~= ARGV[1] or not live(held_exp, tonumber(ARGV[2])) then
  return {-2}
end
local cur = redis.call('GET', KEYS[1])
if not cur then return {-2} end
local ok, d = pcall(cjson.decode, cur)
if not ok or type(d) ~= 'table' or tonumber(d.presence_version) ~= tonumber(ARGV[5]) then
  return {-5}
end
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[4])
redis.call('SET', KEYS[1], ARGV[6], 'EX', ARGV[7])
redis.call('ZADD', KEYS[3], ARGV[9], ARGV[8])
return {1}
"""
    )

    # KEYS: presence, context, lease, index.  ARGV: lease_id, member.
    # Deletes only when the stored lease carries this lease id; idempotent.
    _UNREGISTER = (
        _LUA_LEASE
        + """
local held_id = lease_of(redis.call('GET', KEYS[3]))
if not held_id or held_id ~= ARGV[1] then return 0 end
redis.call('UNLINK', KEYS[1], KEYS[2], KEYS[3])
redis.call('ZREM', KEYS[4], ARGV[2])
return 1
"""
    )

    # KEYS: presence, context, lease.
    # ARGV: expected_version, context_json, context_ttl, lease_id, now.
    # Returns {-2} lease missing/foreign/lapsed or presence gone, {-1, v} on a
    # version conflict, else {v, context_json}.
    _CAS = (
        _LUA_LEASE
        + """
local held_id, held_exp = lease_of(redis.call('GET', KEYS[3]))
if not held_id or held_id ~= ARGV[4] or not live(held_exp, tonumber(ARGV[5])) then
  return {-2}
end
local p = redis.call('GET', KEYS[1])
if not p then return {-2} end
local c = redis.call('GET', KEYS[2])
local v = 0
if c then v = cjson.decode(c).version end
if ARGV[1] ~= '' and tonumber(ARGV[1]) ~= v then return {-1, v} end
local d = cjson.decode(ARGV[2])
d.version = v + 1
local out = cjson.encode(d)
redis.call('SET', KEYS[2], out, 'EX', ARGV[3])
return {v + 1, out}
"""
    )

    _RENEW_ATTEMPTS = 5

    def __init__(
        self,
        url: str,
        deployment: ActiveDeployment,
        *,
        key_prefix: str = "l9gm:active",
        context_ttl_seconds: int = 60,
        presence_ttl_seconds: int = 30,
        client: Any | None = None,
        clock: Clock | None = None,
    ) -> None:
        redis, _, _ = _redis_modules()
        self._r = client or redis.from_url(url, decode_responses=True)
        self._d = deployment
        self._prefix = f"{key_prefix}:v1:{derive_deployment_hash(deployment)}"
        self._ct = context_ttl_seconds
        self._pt = presence_ttl_seconds
        self._shas: dict[str, str] = {}
        self._clock: Clock = clock or (lambda: datetime.now(timezone.utc))

    def _agent_key(self, a: str, i: str, suffix: str) -> str:
        """Build an instance key with injective, length-prefixed segments.

        Identifiers may contain ':', so joining them with ':' let
        ``("a:b", "c")`` and ``("a", "b:c")`` share a key. Each segment is
        written as ``<len>:<value>``; the encoding is decodable left to right,
        hence injective, and stays under the ACL pattern ``{prefix}:agent:*``
        (ADR-068 amendment, 2026-11-22). The index key ``agent:index`` cannot
        collide: an encoded key always continues ``agent:<digit>``.
        """

        return f"{self._prefix}:agent:{len(a)}:{a}:{len(i)}:{i}:{suffix}"

    def _presence_key(self, a: str, i: str) -> str:
        return self._agent_key(a, i, "presence")

    def _context_key(self, a: str, i: str) -> str:
        return self._agent_key(a, i, "context")

    def _lease_key(self, a: str, i: str) -> str:
        return self._agent_key(a, i, "lease")

    def _index_key(self) -> str:
        return f"{self._prefix}:agent:index"

    @staticmethod
    def _member(a: str, i: str) -> str:
        # '|' is outside the identifier alphabet, so this join is injective.
        return f"{a}|{i}"

    @staticmethod
    def _lease_ttl_seconds(lease: AgentLease) -> int:
        return max(1, int((lease.expires_at - lease.issued_at).total_seconds()))

    def _lease_value(self, lease: AgentLease, now: datetime) -> str:
        """Serialise the lease as held: its id and the instant it lapses.

        The expiry is recorded explicitly rather than left to the key's TTL so
        every check, inside the lifecycle scripts, judges it against the
        adapter's own clock, exactly as the in-memory reference adapter does.
        The TTL stays on the key as garbage collection, not as the source of
        truth.
        """

        expires_at = now + timedelta(seconds=self._lease_ttl_seconds(lease))
        return json.dumps(
            {
                "lease_id": lease.lease_id,
                "expires_at": expires_at.isoformat(),
                "expires_epoch": expires_at.timestamp(),
            },
            separators=(",", ":"),
        )

    async def _call(self, method: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await method(*args, **kwargs)
        except Exception as exc:
            _, _, redis_error_cls = _redis_modules()
            if isinstance(exc, redis_error_cls):
                raise ActiveMemoryUnavailableError(str(exc)) from exc
            raise

    async def _eval(self, script: str, keys: list[str], args: list[str]) -> Any:
        """Run a lifecycle script by SHA, loading it once and again on NOSCRIPT.

        The ACL grants EVALSHA and SCRIPT LOAD, never EVAL
        (``resources/active_memory_redis_capabilities.yaml``).
        """

        sha = self._shas.get(script)
        if sha is None:
            sha = await self._call(self._r.script_load, script)
            self._shas[script] = sha
        try:
            return await self._r.evalsha(sha, len(keys), *keys, *args)
        except Exception as exc:
            _, no_script_error_cls, redis_error_cls = _redis_modules()
            if isinstance(exc, no_script_error_cls):
                sha = await self._call(self._r.script_load, script)
                self._shas[script] = sha
                return await self._call(self._r.evalsha, sha, len(keys), *keys, *args)
            if isinstance(exc, redis_error_cls):
                raise ActiveMemoryUnavailableError(str(exc)) from exc
            raise

    async def register_lease(
        self,
        identity: AgentIdentity,
        *,
        lease_ttl_seconds: int,
        heartbeat_interval_seconds: int,
    ) -> LeaseGrant:
        now = self._clock()
        lease = AgentLease(
            lease_id=uuid.uuid4().hex,
            agent_id=identity.agent_id,
            instance_id=identity.instance_id,
            issued_at=now,
            expires_at=now + timedelta(seconds=lease_ttl_seconds),
            heartbeat_interval_seconds=heartbeat_interval_seconds,
        )
        presence = await self._register_at(identity, lease, now)
        return LeaseGrant(presence=presence, lease=lease)

    async def register(self, identity: AgentIdentity, lease: AgentLease) -> AgentPresence:
        return await self._register_at(identity, lease, self._clock())

    async def _register_at(
        self, identity: AgentIdentity, lease: AgentLease, now: datetime
    ) -> AgentPresence:
        a, i = identity.agent_id, identity.instance_id
        draft = AgentPresence(
            identity=identity,
            status=AgentStatus.STARTING,
            deployment_id=self._d.deployment_id,
            started_at=now,
            heartbeat_at=now,
            expires_at=now + timedelta(seconds=self._pt),
            presence_version=0,
        )
        # presence_version is documented as monotonic per instance, so the
        # script continues from the stored version rather than restarting at
        # 1. It splices the number in front of the rest of the record instead
        # of decoding and re-encoding it: cjson would turn empty arrays into
        # objects and round floats in the identity metadata.
        body = asdict(draft)
        body.pop("presence_version")
        rest = json.dumps(body, default=_default, separators=(",", ":"), sort_keys=True)
        result = await self._eval(
            self._REGISTER,
            [self._presence_key(a, i), self._lease_key(a, i), self._index_key()],
            [
                lease.lease_id,
                repr(now.timestamp()),
                self._lease_value(lease, now),
                str(self._lease_ttl_seconds(lease)),
                "," + rest[1:],
                str(self._pt),
                self._member(a, i),
                repr(draft.expires_at.timestamp()),
            ],
        )
        if int(result[0]) == -3:
            raise LeaseHeldError(a, i)
        return replace(draft, presence_version=int(result[0]))

    async def renew(self, lease: AgentLease) -> AgentPresence:
        a, i = lease.agent_id, lease.instance_id
        for _ in range(self._RENEW_ATTEMPTS):
            now = self._clock()
            raw = await self._call(self._r.get, self._presence_key(a, i))
            if not raw:
                raise LeaseExpiredError(a, i)
            old = _presence(json.loads(raw))
            if old.is_expired(now):
                raise LeaseExpiredError(a, i)
            presence = replace(
                old,
                heartbeat_at=now,
                expires_at=now + timedelta(seconds=self._pt),
                presence_version=old.presence_version + 1,
            )
            result = await self._eval(
                self._RENEW,
                [self._presence_key(a, i), self._lease_key(a, i), self._index_key()],
                [
                    lease.lease_id,
                    repr(now.timestamp()),
                    self._lease_value(lease, now),
                    str(self._lease_ttl_seconds(lease)),
                    str(old.presence_version),
                    _dump(presence),
                    str(self._pt),
                    self._member(a, i),
                    repr(presence.expires_at.timestamp()),
                ],
            )
            code = int(result[0])
            if code == -2:
                raise LeaseExpiredError(a, i)
            if code == 1:
                return presence
            # -5: the presence record moved between the read and the script
            # (a concurrent heartbeat of the same holder). Re-read and retry.
        raise ActiveMemoryUnavailableError(
            f"renew for agent_id={a!r} instance_id={i!r} lost {self._RENEW_ATTEMPTS} "
            "consecutive races on its presence record"
        )

    async def unregister(self, lease: AgentLease) -> None:
        a, i = lease.agent_id, lease.instance_id
        # Idempotent for the holder, inert for anyone else, and a no-op when
        # no lease is stored: without one there is no proof of ownership.
        await self._eval(
            self._UNREGISTER,
            [
                self._presence_key(a, i),
                self._context_key(a, i),
                self._lease_key(a, i),
                self._index_key(),
            ],
            [lease.lease_id, self._member(a, i)],
        )

    async def put_context(
        self,
        lease: AgentLease,
        expected_version: int | None,
        draft: ActiveContextDraft,
    ) -> ActiveContext:
        presence = await self.get_presence(lease.agent_id, lease.instance_id)
        if presence is None:
            raise LeaseExpiredError(lease.agent_id, lease.instance_id)
        now = self._clock()
        group_id = (
            presence.identity.memory_group_ids[0]
            if presence.identity.memory_group_ids
            else "default"
        )
        data = {
            "agent_id": lease.agent_id,
            "instance_id": lease.instance_id,
            "role": presence.identity.role,
            "deployment_id": self._d.deployment_id,
            "group_id": group_id,
            "version": 0,
            "draft": json.loads(_dump(draft)),
            "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=self._ct)).isoformat(),
            "schema_version": 1,
        }
        result = await self._eval(
            self._CAS,
            [
                self._presence_key(lease.agent_id, lease.instance_id),
                self._context_key(lease.agent_id, lease.instance_id),
                self._lease_key(lease.agent_id, lease.instance_id),
            ],
            [
                "" if expected_version is None else str(expected_version),
                json.dumps(data, separators=(",", ":")),
                str(self._ct),
                lease.lease_id,
                repr(now.timestamp()),
            ],
        )
        if int(result[0]) == -2:
            raise LeaseExpiredError(lease.agent_id, lease.instance_id)
        if int(result[0]) == -1:
            raise ContextVersionConflictError(expected_version, int(result[1]))
        return _context(json.loads(result[1]))

    async def get_context(
        self, agent_id: str, instance_id: str | None = None
    ) -> ActiveContext | None:
        if instance_id is None:
            return None
        raw = await self._call(self._r.get, self._context_key(agent_id, instance_id))
        if not raw:
            return None
        context = _context(json.loads(raw))
        # The key's TTL is garbage collection; the recorded expiry judged
        # against this adapter's clock is the contract, as in the reference
        # adapter, so a stale value never reads as live between sweeps.
        return None if context.is_expired(self._clock()) else context

    async def get_presence(
        self, agent_id: str, instance_id: str | None = None
    ) -> AgentPresence | None:
        if instance_id is None:
            return None
        raw = await self._call(self._r.get, self._presence_key(agent_id, instance_id))
        if not raw:
            return None
        presence = _presence(json.loads(raw))
        return None if presence.is_expired(self._clock()) else presence

    async def list_active(self, scope: AgentScope, cursor: str | None, limit: int) -> RedisPage:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        start = int(cursor or 0)
        # Presence keys expire on their own; the index does not. Drop members
        # whose recorded expiry has passed so the index cannot grow without
        # bound and a page cannot come back empty while live agents sit
        # further along it.
        await self._call(
            self._r.zremrangebyscore, self._index_key(), "-inf", self._clock().timestamp()
        )
        members = await self._call(self._r.zrange, self._index_key(), start, start + limit - 1)
        items = []
        for member in members:
            agent_id, instance_id = member.split("|", 1)
            presence = await self.get_presence(agent_id, instance_id)
            if (
                presence
                and presence.deployment_id == scope.deployment_id
                and (scope.group_id is None or scope.group_id in presence.identity.memory_group_ids)
                and (scope.role is None or scope.role == presence.identity.role)
            ):
                items.append(presence)
        return RedisPage(tuple(items), str(start + limit) if len(members) == limit else None)

    async def health(self) -> RedisHealth:
        """Run the capability probe: PING, scalar read/write, sorted-set read/write.

        This is the startup probe `docs/ACTIVE_MEMORY_DEPLOYMENT_CONTRACT.md`
        item 6 requires, over the commands the store actually issues
        (``resources/active_memory_redis_capabilities.yaml``), under a probe
        key inside this deployment's prefix so a restricted ACL is exercised
        exactly as production traffic would be. Raises
        `ActiveMemoryUnavailableError` when the server is unreachable; returns
        a non-healthy snapshot when a step is refused.
        """

        completed: list[str] = []
        probe_key = f"{self._prefix}:probe:{self._clock().timestamp()}"
        steps: tuple[tuple[str, Callable[[], Any]], ...] = (
            ("ping", lambda: self._r.ping()),
            ("scalar", lambda: self._probe_scalar(probe_key)),
            ("sorted_set", lambda: self._probe_sorted_set(probe_key)),
        )
        for name, step in steps:
            try:
                await step()
            except Exception as exc:
                _, _, redis_error_cls = _redis_modules()
                if not isinstance(exc, redis_error_cls):
                    raise
                _connectivity, authentication = _classify_failure(exc)
                if authentication == "unknown":
                    # The server itself is out of reach: a typed unavailable
                    # error, as every other store operation reports it.
                    raise ActiveMemoryUnavailableError(f"{name} probe failed: {exc}") from exc
                # The server answered and refused the credential or the
                # command: that classification is the finding, so it is
                # returned, never collapsed into "unreachable".
                return RedisHealth(
                    connectivity="unavailable" if authentication == "failed" else "degraded",
                    authentication=authentication,
                    capabilities=tuple(completed),
                    error=f"{name} probe failed: {exc}",
                )
            completed.append(name)
        return RedisHealth(capabilities=tuple(completed))

    async def _probe_scalar(self, key: str) -> None:
        await self._r.set(key, "probe", ex=5)
        if await self._r.get(key) != "probe":
            raise ActiveMemoryUnavailableError("scalar probe read back a different value")
        await self._r.unlink(key)

    async def _probe_sorted_set(self, key: str) -> None:
        zkey = f"{key}:zset"
        await self._r.zadd(zkey, {"probe": 1.0})
        try:
            await self._r.expire(zkey, 5)
            if await self._r.zrange(zkey, 0, 0) != ["probe"]:
                raise ActiveMemoryUnavailableError("sorted-set probe read back a different member")
            await self._r.zremrangebyscore(zkey, "-inf", "+inf")
            await self._r.zrem(zkey, "probe")
            await self._r.unlink(zkey)
        except Exception:
            # A step after ZADD failed (an ACL that permits ZADD but denies
            # EXPIRE, a dropped connection): the timestamped probe key would
            # otherwise outlive this poll with no TTL, one per poll. Removing
            # the only member deletes the sorted set. Best effort: a refused
            # cleanup never replaces the failure being reported.
            _, _, redis_error_cls = _redis_modules()
            with contextlib.suppress(redis_error_cls):
                await self._r.zrem(zkey, "probe")
            raise

    async def close(self) -> None:
        await self._r.aclose()


class RedisAwarenessBus:
    """Redis Pub/Sub AwarenessBus using exact SUBSCRIBE channels only."""

    def __init__(
        self,
        url: str,
        deployment: ActiveDeployment,
        *,
        channel_prefix: str = "l9gm:active",
        client: Any | None = None,
    ) -> None:
        redis, _, _ = _redis_modules()
        self._r = client or redis.from_url(url, decode_responses=True)
        self._d = deployment
        self._base = f"{channel_prefix}.v1.{derive_deployment_hash(deployment)}"

    def _channel(self, group_id: str | None) -> str:
        return f"{self._base}.group.{group_id}" if group_id else f"{self._base}.global"

    async def publish(self, event: AgentEvent) -> None:
        try:
            await self._r.publish(self._channel(event.group_id), _dump(event))
        except Exception as exc:
            raise ActiveMemoryUnavailableError(str(exc)) from exc

    @staticmethod
    def _matches(scope: AgentScope, event: AgentEvent) -> bool:
        # The channel already partitions by deployment hash and group; the
        # scope's deployment and role filters are applied here so every
        # AwarenessBus adapter answers a subscription identically.
        if event.deployment_id != scope.deployment_id:
            return False
        if scope.role is not None and event.role != scope.role:
            return False
        return scope.group_id is None or event.group_id == scope.group_id

    async def subscribe(self, subscription: AgentSubscription) -> AsyncIterator[AgentEvent]:
        channel = self._channel(subscription.scope.group_id)
        _, _, redis_error_cls = _redis_modules()
        try:
            pubsub = self._r.pubsub()
            await pubsub.subscribe(channel)
        except redis_error_cls as exc:
            raise ActiveMemoryUnavailableError(str(exc)) from exc
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                data = json.loads(message["data"])
                event = AgentEvent(
                    event_id=data["event_id"],
                    event_type=AgentEventType(data["event_type"]),
                    agent_id=data["agent_id"],
                    instance_id=data["instance_id"],
                    role=data["role"],
                    deployment_id=data["deployment_id"],
                    occurred_at=_dt(data["occurred_at"]),
                    schema_version=data.get("schema_version", 1),
                    group_id=data.get("group_id"),
                    state_version=data.get("state_version"),
                    trace_id=data.get("trace_id"),
                )
                if self._matches(subscription.scope, event):
                    yield event
        except redis_error_cls as exc:
            # The port requires a typed error the session can catch to
            # resynchronize, never a silent end of the stream.
            raise ActiveMemoryUnavailableError(str(exc)) from exc
        finally:
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.aclose()
            except redis_error_cls:
                # Teardown of a subscription whose connection already failed:
                # the typed error (if any) was raised above, and a second
                # failure while releasing the socket adds nothing a caller
                # could act on.
                pass

    async def health(self) -> RedisHealth:
        """Probe PING and PUBLISH on the deployment's probe channel."""

        completed: list[str] = []
        try:
            await self._r.ping()
            completed.append("ping")
            await self._r.publish(f"{self._base}.probe", "probe")
            completed.append("publish")
        except Exception as exc:
            _, _, redis_error_cls = _redis_modules()
            if not isinstance(exc, redis_error_cls):
                raise
            _connectivity, authentication = _classify_failure(exc)
            if authentication == "unknown":
                raise ActiveMemoryUnavailableError(f"awareness probe failed: {exc}") from exc
            return RedisHealth(
                connectivity="unavailable" if authentication == "failed" else "degraded",
                authentication=authentication,
                capabilities=tuple(completed),
                error=f"awareness probe failed: {exc}",
            )
        return RedisHealth(capabilities=tuple(completed))

    async def close(self) -> None:
        await self._r.aclose()
