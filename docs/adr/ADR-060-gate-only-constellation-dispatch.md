# ADR-060: Gate-Only Constellation Dispatch

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-060-gate-only-constellation-dispatch.md
layer: adr
owner: memory-control-plane
status: active
version: 2.2.0
updated: 2026-07-22
/L9_META -->


**Date:** 2026-07-22
**Decision owner:** Quantum-L9 architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.2+

## Status

Accepted

## Context

ADR-026 named the shared constellation transport boundary but v2.1 contained no executable adapter proving immutable derivation, trace preservation, lineage preservation, or Gate-only egress.

## Decision

Provide a generic constellation bridge that accepts the canonical packet model and Gate client through injected protocols. Root work is created by the owning packet factory. Follow-up work is produced only through `derive_or_with_hop`. The bridge sends packets only to Gate and exposes no destination, peer URL, node registry, or direct node dispatcher.

## Alternatives Considered

- Define a local copy of the shared transport model
- Let callers select a destination node
- Send memory requests directly to peer services

## Rejected Alternatives

All alternatives duplicate authority or bypass Gate routing and admission.

## Invariants

- Parent packets are never mutated in place
- Trace identifiers are preserved across follow-up hops
- Lineage grows for each follow-up
- Gate receipts match the dispatched packet
- Gate alone resolves destination

## Consequences

Positive: inter-node alignment is executable and provider-neutral. Negative: consumers must inject the canonical packet factory and Gate client.

Implementation binding (RP-002): inject `CanonicalGateClient` from
`constellation-node-sdk` `v1.0.1`. `HealthReport.gate` is additive so Gate
unavailable is `PARTIAL` + `gate is unavailable` and does not mark the
canonical store failed.

## Security Impact

The bridge removes caller-selected routing and makes trace and lineage drift fail closed.

## Migration Impact

Existing non-constellation consumers are unaffected. L9 node consumers replace direct peer calls with the bridge.

## Validation Requirements

- Root dispatch behavior test
- Follow-up trace and lineage tests
- In-place mutation rejection test
- Static scan for peer URLs and destination fields

## Rollback Conditions

Rollback requires disabling the L9 constellation integration, not restoring direct peer dispatch.

## Supersedes / Superseded By

Operationalizes ADR-026. No later ADR supersedes this decision.

## Amendment — Gate fails closed, and receipts are Gate's evidence (2026-11-22)

Campaign `layer3-memory-agent-interaction-repair-v1`, lane L3-GATE (GATE-01 to
GATE-05, GATE-07, GATE-08; operator decision D3). The invariant "Gate receipts
match the dispatched packet" is made non-tautological, and an undecidable Gate
answer is an error, never an acceptance.

**Receipt status (GATE-01).** `receipt_from_response` raises
`GateMalformedReceiptError` when the payload is missing, empty or not a
mapping; when neither `status` nor `decision` is present or both are blank;
when `status` and `decision` disagree; when the status is not one of the known
accepted, denied or rejected words; and when an `accepted` field is not a
boolean or contradicts the status. Denied and rejected statuses still raise
`GateDeniedError` and `GateRejectedError`.

**Not accepted (GATE-02).** `GateMemoryBridge` raises `GateNotAcceptedError`
(a `GateRejectedError`) for any receipt with `accepted=False`, whichever
`GateClientPort` produced it.

**Evidence (GATE-03).** The response's `correlation_id` must equal the
dispatched packet's, and a response `causation_id`, when present, must name the
dispatched packet. `GateDispatchReceipt.packet_id` is the response packet's own
id; the new optional `dispatched_packet_id` is the request packet Gate names as
its cause. The bridge no longer compares the request with a copy of itself: it
checks trace, then `dispatched_packet_id` and `correlation_id` whenever the
receipt carries them. `CanonicalGateClient` always carries the correlation.

**Lineage (GATE-04).** `CanonicalTransportPacket.lineage` is proved against the
SDK-native `TransportLineage` (length equals `generation`, starts at
`root_id`, ends at `parent_id`) when it is built, and `dispatch_follow_up`
checks that the child's native `parent_id` is the parent, `root_id` is kept and
`generation` advances by exactly one.

**Trace id (GATE-08).** `dispatch_root` strips the trace id once and rejects a
blank one before the factory runs; the factory, the root check and the receipt
check all see the same value.

**Failure taxonomy (GATE-05).** New types subclass the type the same path
raised before, so existing handlers still catch them:

| Outcome | Type | Base (unchanged catch) |
|---|---|---|
| refused by the SDK before send (`_validate_outbound`, `_maybe_sign`) | `GatePreSendPolicyError` | `GateMalformedReceiptError` |
| 404 | `GateNotFoundError` | `GateUnavailableError` |
| 429 | `GateRateLimitedError` | `GateUnavailableError` |
| read/write timeout, or bare `TimeoutError` | `GateTimeoutOutcomeUnknownError` | `GateTimeoutError` + `GateOutcomeUnknownError` |
| 5xx, mid-exchange transport error, stray `OSError` | `GateServerOutcomeUnknownError` | `GateUnavailableError` + `GateOutcomeUnknownError` |
| SDK `TransportError` / `GateClientError` after send | `GateMalformedReceiptError` | — |
| `GateDispatchReceipt` validation failure | `GateMalformedReceiptError` | — |

Connect and pool timeouts stay `GateTimeoutError`, and a connect error or
refused connection stays `GateUnavailableError`: nothing was delivered. An
outcome-unknown error means the operation may have run; a retry is
de-duplicated by the packet's `idempotency_key` (ADR-026 amendment, same date).

**Health (GATE-07).** Gate is healthy only when its body says so: `ok` is
`true` or `status` is a healthy word, and neither contradicts the other. A body
with no verdict, a non-boolean `ok`, or an unhealthy status reports
`healthy: false`.

Validation: `tests/regression/test_l3_gate_01.py` … `test_l3_gate_11.py`, red
on `16491ab` and green with this amendment. Rollback: revert the lane commit;
no stored data, schema or MCP surface changes.
