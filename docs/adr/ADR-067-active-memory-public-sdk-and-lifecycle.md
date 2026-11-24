# ADR-067: Active-Memory Public SDK and External-Runtime Lifecycle

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-067-active-memory-public-sdk-and-lifecycle.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->

## Status

Accepted (2026-07-28)

Related: ADR-013 (transport abstraction), ADR-038 (SDK/MCP/CLI/HTTP surface), ADR-043 (package wiring and public API governance)

## Context

External consumer applications previously had no supported integration
surface for the active-memory subsystem other than importing adapter
internals directly (e.g. a Redis-backed store class). This coupled
consumer code to internal implementation details, made backend
substitution (in-memory vs. Redis vs. a future backend) a breaking
change for consumers, and left lifecycle concerns (heartbeat
supervision, reconnect, resynchronization, lease expiry) as
undocumented, consumer-reimplemented logic.

## Decision

Introduce `ActiveAgentClient` and `ActiveAgentSession` as the sole
supported public integration surface, exported from
`l9_graphite_memory.active.__all__`. Internal adapter classes (Redis
store/bus implementations, when added) MUST NOT be exported from this
surface; `tools/assurance/check_active_memory_public_api.py` enforces
this in CI.

### Session lifecycle state machine

```
NEW --start()--> REGISTERING --success--> ACTIVE
REGISTERING --failure--> FAILED

ACTIVE --backend interruption--> DEGRADED
ACTIVE --drain()--> DRAINING
ACTIVE --lease rejected--> RE_REGISTERING

DEGRADED --recovery--> RESYNCHRONIZING
DEGRADED --drain()--> DRAINING
DEGRADED --terminal policy--> FAILED

RESYNCHRONIZING --valid lease--> ACTIVE
RESYNCHRONIZING --expired lease--> RE_REGISTERING
RESYNCHRONIZING --failure--> DEGRADED

RE_REGISTERING --success--> RESYNCHRONIZING
RE_REGISTERING --failure--> DEGRADED

DRAINING --unregister success--> CLOSED
FAILED --close()--> CLOSED
```

Enforced invariants:

- Context writes (`replace_context`) are permitted only in `ACTIVE`
  state; all other states reject writes with
  `ActiveMemoryUnavailableError`.
- Heartbeat renewal runs as one supervised background `asyncio.Task`
  per session. Any exception it raises is captured via
  `background_exception()` rather than being silently dropped.
- Heartbeats are serialized per session: one renewal, with any
  resynchronization or re-registration it triggers, completes before the
  next begins, whoever calls it. A later heartbeat renews the lease the
  earlier re-registration issued instead of re-registering a second time.
- A lease rejected as expired (`LeaseExpiredError`) triggers
  re-registration with a freshly generated `instance_id`; the
  `agent_id` remains stable across the restart.
- `close()` is idempotent: it may be called multiple times, and it
  unregisters the lease, cancels the heartbeat task, and awaits its
  completion before returning.
- Canonical Graphiti memory operations are outside this state machine
  entirely; active-memory degradation must never block or fail
  canonical memory reads/writes (see ADR-015 failure/degradation
  policy).

## Consequences

- Positive: consumer applications get a tested, documented lifecycle
  instead of re-implementing heartbeat/reconnect logic per
  application.
- Positive: backend substitution (adding a Redis adapter behind the
  same `ActiveStore`/`AwarenessBus` ports) is possible without any
  consumer-visible API change.
- Negative: the state machine intentionally rejects several
  theoretically-useful transitions (e.g. writing while
  `RESYNCHRONIZING`) in favor of strict correctness; consumers needing
  best-effort writes during resynchronization must implement their own
  buffering above this SDK.

## Alternatives Considered

- **Expose adapters directly and document a “best practice” lifecycle
  pattern in prose only.** Rejected: unenforceable; consumers would
  drift into inconsistent, untested lifecycle handling.
- **Synchronous/blocking session API.** Rejected: heartbeat supervision
  fundamentally requires background execution; an async API keeps the
  supervision model explicit and testable with a fake clock.

## Rejected Alternatives

Exposing adapters directly with prose-only lifecycle guidance was
rejected because it is unenforceable — nothing stops a consumer from
importing an internal adapter class or skipping heartbeat supervision,
and drift would only surface as production incidents. A synchronous
API was rejected because heartbeat renewal must run concurrently with
consumer application logic; forcing consumers to manage their own
polling thread would reintroduce exactly the reimplementation problem
this ADR eliminates.

## Invariants

`ActiveAgentClient`/`ActiveAgentSession` are the only supported public
entry points; `l9_graphite_memory.active.__all__` never includes an
adapter implementation class. Every state transition in the lifecycle
diagram is enforced in code, not merely documented: writes outside
`ACTIVE` always raise `ActiveMemoryUnavailableError`, exactly one
supervised heartbeat `asyncio.Task` exists per session, a rejected
lease always regenerates `instance_id` while preserving `agent_id`, and
`close()` is idempotent and awaits full teardown. Active-memory
degradation never propagates into canonical Graphiti memory operations.

## Security Impact

Restricting the public surface to `ActiveAgentClient`/
`ActiveAgentSession` prevents consumers from bypassing lease/heartbeat
enforcement by reaching into adapter internals directly, which would
otherwise let a misbehaving consumer hold a lease past its TTL or write
context without a valid, renewed lease. `tools/assurance/
check_active_memory_public_api.py` enforces this boundary in CI so a
future change cannot silently widen the exported surface.

## Migration Impact

No stored data changes. This ADR defines the first supported public
SDK surface for active-memory; there is no prior public API to migrate
away from. Any future backend addition (beyond in-memory and Redis)
must be introduced behind the existing `ActiveStore`/`AwarenessBus`
ports without a consumer-visible API change, per the stated
consequence of this decision.

## Validation Requirements

The conformance suite (`tests/conformance/active/`) must exercise every
transition in the lifecycle state machine identically across all
`ActiveStore`/`AwarenessBus` implementations. `tools/assurance/
check_active_memory_public_api.py` must run in CI and fail if any
adapter class is added to `l9_graphite_memory.active.__all__`. Tests
must cover heartbeat-task exception capture via
`background_exception()` and idempotent `close()` under repeated calls.

## Rollback Conditions

Revert to direct adapter exposure only if the `ActiveAgentClient`/
`ActiveAgentSession` abstraction is shown to be insufficiently flexible
for a real consumer's lifecycle needs and no incremental extension of
the session API can address it. Rollback would be a breaking change for
every consumer that has adopted the public SDK surface.

## Supersedes / Superseded By

Supersedes no prior ADR. Not superseded.

## Amendment — store-minted leases and atomic lifecycle operations (2026-11-22)

**Decision date:** 2026-11-22 (campaign layer3-memory-agent-interaction-repair-v1,
lane L3-ADP, WIs ADP-01, ADP-02, ADP-05; operator decision D2).

### The gap

`ActiveStore.register()` stored whatever `AgentLease` the caller passed and
overwrote any lease already held for the same `(agent_id, instance_id)`, so
anyone who knew an instance's ids could take over its live registration. In
the Redis adapter the lease check of `renew()` and `put_context()` ran as a
separate round trip before the writes, and register, renew and unregister were
three to five independent commands: an unregister landing between renew's
check and its writes was undone (the agent was resurrected), and a context
write could land under a lease that no longer held the instance. `unregister()`
with no stored lease still deleted presence and context.

### Decision

1. **The store mints and verifies leases (D2).** A new port operation,
   `ActiveStore.register_lease(identity, *, lease_ttl_seconds,
   heartbeat_interval_seconds) -> LeaseGrant`, generates the `lease_id` and
   stamps `issued_at`/`expires_at` from the store's clock, and returns the
   presence and the minted lease together.
2. **Registration never overwrites a live foreign lease.** Both
   `register_lease()` and `register()` raise the new typed
   `LeaseHeldError(ActiveMemoryError)` while a different, unexpired lease
   holds the instance. A lapsed lease may be replaced; re-registering under the
   lease id already held is allowed.
3. **Compatibility path.** `register(identity, lease)` keeps its signature and
   return type and accepts a caller-proposed lease id under rule 2, so the
   current `ActiveAgentSession` keeps working unchanged until the session lane
   (SES-01) switches to `register_lease()`. New callers use `register_lease()`.
4. **One atomic step per lifecycle operation.** In the Redis adapter, register,
   renew, unregister and put_context are each one Lua script that verifies the
   lease id, its expiry (judged against the adapter's clock, passed in) and the
   record version inside the script, and performs every write in that same
   step. The in-memory reference adapter already serializes them under its
   lock.
5. **Unregister proves ownership.** It removes presence and context only when
   the stored lease carries the caller's `lease_id`; with no stored lease, or a
   different one, it is a no-op. It stays idempotent and never raises for a
   missing or lapsed lease.

### Consequences

`NullActiveStore.register_lease()` raises `ActiveMemoryUnavailableError`, as
its other lifecycle operations do. No MCP tool, CLI, hook or HTTP surface
changes. The scripts use only EVALSHA and SCRIPT LOAD and commands the
ADR-068 manifest already grants.

### Validation

`tests/conformance/active/test_l3_adp_01.py`, `test_l3_adp_02.py` and
`test_l3_adp_05.py`, on the in-memory and Redis adapters, red on 16491ab and
green with this amendment.

### Rollback condition

Revert if a consumer is found that relies on `register()` replacing a live
lease held under a different id; that consumer is then performing the takeover
this amendment closes, and the fix is on its side.

## Amendment — adapter parity and port hardening (2026-11-22)

**Decision date:** 2026-11-22 (campaign layer3-memory-agent-interaction-repair-v1,
lane L3-ADP, WIs ADP-06 to ADP-15, ADP-17 to ADP-19).

### Decision

The in-memory reference adapter and the Redis adapter now answer every port
call identically, and the port states the shared contract:

1. **Context version (ADP-06).** One counter per registration, kept in its own
   key in Redis, survives eviction of the context record and restarts only
   with a new registration (a different lease id) or unregistration.
2. **Reads without an instance (ADP-07).** `get_presence(agent_id)` returns the
   most recently heartbeating live instance and `get_context(agent_id)` the
   most recently updated readable context, on both adapters (Redis used to
   return `None`).
3. **Paging (ADP-07, ADP-10).** Pages are in `(agent_id, instance_id)` order;
   the cursor is an opaque, length-prefixed encoding of the last instance
   returned, shared by both adapters, and the next page starts strictly after
   it. Redis pages over a lexicographic index whose order heartbeats do not
   move, and reads on until the page is full, so filters never shorten a page
   and renewals between pages neither skip nor repeat an agent. `next_cursor`
   is set only when a further match exists. Cursors issued before this
   amendment (Redis offsets) are refused with `InvalidCursorError`.
4. **Presence version (ADP-07)** is per instance on both adapters, and a write
   against an expired presence is refused with `LeaseExpiredError` on both.
5. **Liveness (ADP-08).** `renew` extends the context's expiry with the lease,
   and a context is never returned once its owner's presence is gone.
6. **Status (ADP-09).** New port operation `set_status(lease, status)`,
   lease-verified and atomic, so an instance can leave `STARTING`; the session
   calls it.
7. **Size (ADP-13).** `MAX_CONTEXT_BYTES` bounds the whole UTF-8 serialized
   draft (`serialized_context_bytes`), in the draft and in both adapters.
8. **Disabled store (ADP-14).** `NullActiveStore` reads raise
   `ActiveMemoryUnavailableError`, as its docstring always promised.
9. **Errors (ADP-15).** `DeploymentIdentityError`, `LifecycleTransitionError`
   and `CredentialResolutionError` gain the `ActiveMemoryError` base and keep
   `ValueError`. A lease held under a different id raises
   `LeaseMismatchError(LeaseExpiredError)`. Cursor and limit failures raise
   `InvalidCursorError` and `InvalidLimitError`, both also `ValueError`.
10. **Transport (ADP-12, ADP-17).** The store's Redis client has connect and
    command timeouts; the bus client has a connect timeout and a health check
    but no read timeout, because an idle `listen()` must not time out. The
    password-file URL percent-encodes its userinfo, brackets IPv6 hosts and is
    validated before use.

### Consequences

`ActiveStore.get_context` gains a keyword-only `authorized_group_ids`
(ADR-065 amendment) and the port gains `set_status`; existing positional calls
are unchanged. No MCP tool, CLI, hook or HTTP surface changes.

### Validation

`tests/conformance/active/test_l3_adp_06.py` to `test_l3_adp_19.py` on both
adapters (ADP-18 is a guard that is green before and after).

### Rollback condition

Revert a numbered item only with its conformance test; the adapters must stay
identical, so no item is reverted on one adapter alone.

## Amendment — awareness-bus contract (2026-11-22)

**Decision date:** 2026-11-22 (campaign layer3-memory-agent-interaction-repair-v1,
lane L3-ADP, WIs ADP-20 to ADP-26).

### Decision

1. **Deployment-wide leg (ADP-20).** A subscription with `group_id=None`
   receives only events published with `group_id=None`, on every adapter. The
   in-memory wildcard over every group is removed: under the ADR-065 amendment
   (D1′) groups are an authorization boundary, and the Redis adapter, which
   uses exact SUBSCRIBE channels only, never had it.
2. **Malformed frames (ADP-21)** are skipped, counted
   (`RedisAwarenessBus.malformed_frames`) and logged without their content.
   They neither end the subscription nor become events.
3. **Reconnects (ADP-22).** When the Redis client re-subscribes on its own
   after a dropped connection (a client with a retry policy), the bus yields a
   catch-up marker (`models.catch_up_marker`, `ACTIVE_MEMORY_RECOVERED` from
   `CATCH_UP_AGENT_ID`, recognised by `models.is_catch_up_marker`) and then
   resumes. The marker says events may have been missed, never which ones; the
   subscriber re-reads the store. A drop without reconnection raises
   `ActiveMemoryUnavailableError`, as before.
4. **Closing (ADP-23).** `close()` on either bus, and the in-memory outage
   toggle, end every running subscription with `SubscriptionClosedError`
   (an `ActiveMemoryUnavailableError`) instead of leaving it blocked. A
   subscription never ends silently.
5. **Publish (ADP-24, ADP-25).** Only Redis errors map to
   `ActiveMemoryUnavailableError`; a serialization or programming error
   surfaces as itself. An event whose `deployment_id` is not the bus's
   deployment raises `DeploymentMismatchError`.
6. **Eager subscription (ADP-26).** New port operation
   `open_subscription(subscription)`: when it returns, the backend has
   confirmed the subscription, so events published before the first iteration
   are delivered. `subscribe()` keeps its lazy form and is implemented on top.

### Validation

`tests/conformance/active/test_l3_adp_20.py` to `test_l3_adp_26.py` (ADP-21
and ADP-22 on the Redis leg), red on 16491ab and green with this amendment.

### Rollback condition

Revert item 1 only together with a new operator decision replacing D1′; the
other items are additive and revert with their tests.

## Amendment — session facade on the repaired ports (2026-11-22)

**Decision date:** 2026-11-22 (campaign layer3-memory-agent-interaction-repair-v1,
lane L3-SES, WIs SES-01 to SES-11; operator decisions D1′ and D2).

### The gaps

The session facade (`ActiveAgentSession`) still behaved as it did before the
port amendments above. It minted its own leases, read and subscribed across
every group, paged discovery once, never recorded its status, and could not
write a full `ActiveContextDraft`. Its lifecycle could also strand a session
short of CLOSED, let the heartbeat die silently, and drop a re-registered
instance's context without saying so.

### Decision

1. **Store-minted leases (SES-01, D2).** The session registers through
   `ActiveStore.register_lease` and holds the lease the store returns. The
   registration runs shielded. A cancelled `start()` therefore leaves it for
   `close()` to collect and release, and `close()` waits at most one lease
   TTL for it.
2. **Group authorization (SES-02, D1′).** A session's `authorized_group_ids`
   are the groups it was opened with. `get_peer_context`, `list_active` and
   `subscribe` pass them to the group-scoped ports. A group-scoped session
   publishes only on its groups' legs, never on the deployment-wide leg
   (ADR-065 amendment, item 4).
3. **Paged discovery (SES-03).** `list_active` drains cursor pages up to
   `LIST_ACTIVE_MAX_PEERS` (1000). It returns `ActivePeers`, a tuple whose
   `truncated` attribute reports that more peers matched than were read.
4. **Subscriptions (SES-04, SES-09).**
   - `open_subscription()` opens every leg eagerly through
     `AwarenessBus.open_subscription`, so delivery is live when it returns.
     `subscribe()` stays the lazy form.
   - Without a `group_id`, a session hears the deployment-wide leg and each
     authorized group's leg, merged.
   - All legs of one announcement carry one `event_id`, and the merged
     subscription yields it once.
   - NEW, FAILED and CLOSED sessions are refused.
   - `close()` ends every subscription it handed out with
     `SubscriptionClosedError`.
5. **Presence status (SES-05).** The session records `ACTIVE` after
   registration and after re-registration, and `DRAINING` on `drain()`. It
   does so through `ActiveStore.set_status`, best effort.
6. **Lifecycle closure (SES-06).** NEW→CLOSED is a legal transition. So is
   DRAINING from REGISTERING, RESYNCHRONIZING and RE_REGISTERING. `close()`
   reaches CLOSED from every state without swallowing
   `LifecycleTransitionError`.
7. **Supervision (SES-07, SES-11).**
   - An untyped heartbeat failure degrades the session and restarts the
     heartbeat after `resync_backoff_seconds * attempt`.
   - After `heartbeat_failure_threshold` consecutive failures the session is
     FAILED. `background_exception()` is then `ActiveSessionFailedError`, a
     subclass of `ActiveMemoryUnavailableError`.
   - Signals are observable through `signals()` and
     `add_signal_listener()` as `ActiveSessionSignal`:
     `HEARTBEAT_RESTARTED`, `FAILED` and `CONTEXT_LOST`.
8. **Re-registration (SES-08).** The session publishes `AGENT_UNREGISTERED`
   for the old instance. It raises `CONTEXT_LOST` with the last context
   written for that instance, whose `expected_version` no longer applies.
9. **Full drafts (SES-10).** `replace_context` accepts `observations` and
   `graph_references`, both empty by default.
10. **Hardening (SES-11).**
    - `ActiveAgentClient.close` closes the bus even when the store close
      raises.
    - `ActiveMemoryBinding.health` folds every ordinary probe failure into
      its result.
    - State guards are explicit checks rather than `assert` statements.

### Compatibility

All public changes add to the API; no existing argument or return type
changes.
- New symbols: `ActivePeers`, `ActiveSessionSignal`,
  `ActiveSessionSignalKind`, `ActiveSessionFailedError` and
  `SessionSubscription`.
- New session methods: `signals`, `add_signal_listener`,
  `open_subscription` and the `authorized_group_ids` property.
- `replace_context` gains two keyword-only parameters with empty defaults.
  This is the only change to an existing signature.
- `list_active` still returns a tuple.

Two behaviour changes follow from D1′:
- A session opened without groups sees only deployment-public agents.
- A group-scoped session's events no longer appear on the deployment-wide
  leg.

### Validation

`tests/regression/test_l3_ses_01.py` to `test_l3_ses_11.py` (one per WI;
SES-06 to SES-08 and SES-11 in their own files). Each is red on 16491ab and
green with this amendment, on the in-memory and Redis legs.
`tests/external_runtime/test_concurrent_heartbeat.py` counts
`register_lease`, because D2 made the old `register` count obsolete.

### Rollback condition

Items 1 and 2 revert only together with the port amendments they consume (D2
and D1′). The others are additive and revert with their tests. Revert item 7
only if a consumer depends on a heartbeat that stops on the first untyped
failure.

## Amendment — presence is bounded by its lease (2026-11-24)

**Decision date:** 2026-11-24 (campaign layer3-memory-agent-interaction-repair-v1,
lane L3-ADP, WI ADP-27; replaces the remedy proposed in #166).

### The gap

Presence expiry was set from the presence TTL alone, independent of the lease.
When the presence TTL exceeded the lease TTL, a lapsed incarnation stayed in
`list_active` until its presence TTL ran out. Nothing could clear it sooner:
`unregister` removes state only when the stored lease matches (ADP-05, earlier
amendment), and once the lease lapsed there was no lease to match. Reproduced
on main e84e825 with live Redis (presence TTL 5 s, lease TTL 2 s).

### Decision

1. A presence record never outlives its lease. On `register`,
   `register_lease` and `renew`, in both adapters, the presence expiry is
   `min(now + presence_ttl, lease expiry)`. In Redis that bound applies to the
   presence key's EX and to its expiry-index score as well.
2. ADP-05 stands unchanged: nothing is deleted without a matching stored lease.
   Deleting presence without proof of ownership would reopen A-10. Bounding
   presence by the lease reaches the same end state without that risk, and it
   also covers agents that crash without unregistering.
3. With the default TTLs (presence 30 s, lease 30 s), or any lease at least as
   long as the presence TTL, behaviour is unchanged.

### Validation

`tests/conformance/active/test_l3_adp_27.py` covers register, register_lease and
renew on both adapters. It is red on e84e825 and green with this amendment. A
guard case keeps the presence TTL when the lease is longer.

### Rollback condition

Revert only together with another mechanism that removes a lapsed incarnation's
presence without deleting state unproven by a lease.
