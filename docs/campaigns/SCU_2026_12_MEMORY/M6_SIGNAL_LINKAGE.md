<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/SCU_2026_12_MEMORY/M6_SIGNAL_LINKAGE.md
layer: documentation
owner: memory-control-plane
status: active
version: 1.0.0
updated: 2026-12-06
/L9_META -->

# M6 — Reuse-signal linkage (SCU_2026_12_MEMORY)

Status: evidence mapped, baseline first, no double counting. This milestone
records **where the generated-data reuse signal is and is not linked to
observable benefit**. It does not create or mutate canonical records, and it
claims no net benefit for which there is no evidence: where a linkage has no
existing evidence, that is reported as an honest result, not a defect to paper
over.

The one code correction this milestone makes is in
`record_reuse` (`src/l9_graphite_memory/services/generated_data.py`): a write
receipt of `quarantined` was previously reported as `recorded`. It is now
reported as `quarantined`, because a write held for review is not yet an
admitted reuse record (ADR-080). The change is test-driven
(`tests/unit/test_reuse_status_mapping.py` failed first, then passed).

## Baseline (established before any claimed benefit)

Before the reuse signal can be credited with a behavior change, its current
state is fixed:

1. A reuse event **is produced and persisted** — `GeneratedDataService.record_reuse`
   validates `MemoryReuseEvent`, re-reads the referenced record, and writes a
   `meta`-class record through the canonical `MemoryService.write`
   (`src/l9_graphite_memory/services/generated_data.py:242`). It is exposed as
   CLI `record-reuse` (`src/l9_graphite_memory/cli.py:1195`) and MCP
   `memory.record_reuse` (`src/l9_graphite_memory/mcp_tools.py:1478`).
2. Nothing in `src/` **consumes** the persisted reuse signal: there is no
   reuse-aware ranking, boost, or penalty implementation, and no
   `reuse_*` metric in `src/l9_graphite_memory/observability/`. The ranking
   described in `docs/generated-data-waves/handoff.md` §8 is a specification,
   not implemented code.

The baseline therefore is: **produced and retained, but not consumed**, so any
claim of changed behavior or net benefit must begin from zero observed effect.

## Dimension → evidence map

Each dimension is mapped to exactly one evidence source (no double counting).
`proven` means an executable artifact exists in this repository; `declared`
means a contract or policy asserts it but no enforcement artifact is evidenced;
`insufficient` means no existing evidence was found.

| Dimension | Claimed linkage | Existing evidence | Verdict |
|---|---|---|---|
| Production | A reuse event becomes a durable memory record | `src/l9_graphite_memory/services/generated_data.py:242` (`record_reuse` → `MemoryService.write`) | proven |
| Retention | Reuse events are kept long-term and immutable | `deployment/generated-data/retention-policy.yaml:18` (`reuse_events: long_term, minimum_days: 730, immutable: true`) | declared |
| Graph availability | A reuse event is readable from the graph projection | `deployment/generated-data/capability-manifest.yaml:110` (`projection_required: false`); no reuse-node projection evidence in `src/` | insufficient |
| Delivery | The reuse write leaves the service boundary | `src/l9_graphite_memory/contracts/receipts.py:85` (`WriteReceipt.outbox_event_ids`) | declared |
| Consumption | A downstream component reads and acts on the reuse signal | no reuse ranking or metric in `src/` | insufficient |
| Changed behavior | Consumption alters retrieval or ranking behavior | `docs/generated-data-waves/handoff.md` §8 describes it; no implementation in `src/` | insufficient |
| Observed net benefit | Behavior change measurably reduces effort or errors | no measurement artifact exists | insufficient |

The two `insufficient` rows for graph availability and delivery are not
contradictory with production being `proven`: production proves the record is
written; it does not prove a projection consumed it or an outbox subscriber
delivered it onward.

## No double counting

- `retention-policy.yaml` is cited only for retention, never again for
  production (production is cited at its write path).
- `capability-manifest.yaml` is cited only for graph availability, never for
  consumption.
- The baseline in the first section is the only place the write path is
  enumerated; the table above references it rather than re-counting it as a
  second benefit.

## Conclusion

The reuse signal's linkage is complete only up to the first link: it is
produced through the canonical write path and its retention is declared. The
downstream links — graph availability, delivery to a consumer, consumption,
changed behavior, and observed net benefit — all have insufficient evidence in
this repository today. That is a valid result for this milestone; no net
benefit is claimed.

## Validation

```text
python -m pytest -q -p no:cacheprovider tests/unit/test_reuse_status_mapping.py
```

`tests/unit/test_reuse_status_mapping.py` pins the `record_reuse` status map
across every terminal `WriteStatus` (`admitted`, `duplicate`, `quarantined`,
`rejected`, `superseded`) and the missing-record refusal; 6 tests pass after the
code change.
