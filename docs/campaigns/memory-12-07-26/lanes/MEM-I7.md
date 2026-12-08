Brief-Kind: builder

# MEM-I7 to pool slot P1 (MEM-CAMPAIGN): retrieval value measurement

Assigned by CTO ASSIGN MEM-I7, design phase only: no code until the CTO
approves.

Authority:
- the master's upstream-first obligation "measure retrieval value";
- MEM3: Memory reuse attribution must distinguish retrieval, delivery,
  cognitive influence, resulting action and independently established benefit;
- the builder's MEM-I5 reuse-attribution fields and ADR (ADR-110);
- MEM5: no new semantic primitives, no duplicate control planes.

Hard constraints (MEM3, MEM16):
- No automatic Memory I/O.
- No hook retrieval.
- No new retrieval framework.
- No change to grants, namespaces or admission.
- Measurement uses only data that already exists or is written by explicit,
  authorized operations.

## PHASE 1 (now): a design note, no code
Write `docs/campaigns/memory-12-07-26/lanes/MEM-I7.md` covering:
1. **What exists today.** Which MEM-I5 attribution fields and record_reuse outcomes are actually persisted, with file:line, and what a namespace's records can already answer.
2. **Metric definitions.** Each metric reads only those fields and keeps the five stages separate. Retrieval and delivery are counts. Influence, action and benefit count only with the existing attribution evidence; benefit needs independent evidence, never self-report.
3. **The smallest realization.** Most likely an offline, read-only report, either an operator CLI subcommand or a tools/assurance script. It runs over an exported namespace or a fixture and never makes a live call. Name its exact paths, and say whether any existing surface already does part of it.
4. **What it cannot measure yet.** List these as UNKNOWN; don't invent them.

Then STOP and send a CTO-QUESTION with:
- the proposed write paths;
- one line per metric;
- whether an ADR note is needed.

## PUBLISH
Not in phase 1. Commit the design note locally only.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11 through MEM23.

---

# Design note (builder, 2026-12-08, main `c0e1b9a1`)

## 1. What exists today

### What a reuse event persists

`memory.record_reuse` writes one canonical record per event through
`MemoryService.write` (`services/generated_data.py:278-340`):

| Persisted where | What | Cite |
| --- | --- | --- |
| `memory_class` | `META` | `services/generated_data.py:292` |
| `content` | `reuse:<outcome>:<referenced record id>` | `:293` |
| `tags` | `("generated-data", "reuse", <outcome>)` | `:308` |
| `references` | `(<referenced record id>,)` | `:317` |
| `metadata.reuse_event_id` | the caller's `event_id` | `:310` |
| `metadata.referenced_record_id` | the referenced record | `:311` |
| `metadata.outcome` | free-text outcome; CG's vocabulary is in `ReuseRecorder.VALID_OUTCOMES` | `:312` |
| `metadata.body` | untyped caller body | `:313` |
| `metadata.attribution` | ADR-110: present fields only, verbatim. `benefit_ref` is stored as `benefit_ref_unverified` | `:66-80`, `:314` |
| `provenance.source_agent_id` | the authenticated principal's agent id | `:297` |
| `state` | ACTIVE for an admitted write, QUARANTINED for a held one | ADR-080; `MemoryService.write` |

- **Rejected writes.** A rejected reuse write persists no record. Only its
  write receipt is committed (`services/memory_service.py:601-622`).
- **The attribution fields** are `REUSE_ATTRIBUTION_FIELDS`
  (`contracts/generated_data.py:294-300`): `retrieval_ref`, `delivery_ref`,
  `influence_ref`, `action_ref` and `benefit_ref`. An absent field means "not
  established" (ADR-110).
- **What Cursor-Governance actually sends.** CG's `ReuseRecorder.finalize_outcome`
  sends `outcome`, `evidence`, `consumer` and `use`, and none of the five
  fields. The service does not persist those other top-level keys (ADR-110,
  Context). **Every reuse record written by CG to date therefore has no
  `attribution` key.** That follows from the code. The live data was not read
  (MEM16: no live call).

### What a namespace's records can already answer

Without any change:
- how many reuse events exist per namespace, per referenced record and per
  outcome;
- which agent recorded each one;
- which reuse events carry each attribution reference.

### How records can be read offline

- **The export bundle cannot.** `l9-memory export` (`cli.py:400`,
  `export_bundle.py:232`) is the sealed as-of export, but `ExportRecord`
  (`export_bundle.py:120-142`) carries no `metadata`. An export bundle has no
  `outcome`, `reuse_event_id` or `attribution`, so it cannot feed this report.
- **The list command can.** `l9-memory list --tag reuse`
  (`cli.py:376-389`, `cli.py:1652-1660`) prints a `MemoryListReceipt` whose
  `records` are full `MemoryRecord`s, `metadata` included. It is an explicit,
  authorized read: READ grant, paged by `--cursor`.
  - Quarantined reuse records appear only with `--include-quarantined`, and
    only for an administrator (`contracts/listing.py:121`, `:152`;
    `MemoryService.list_page`).

### Retrieval itself is not persisted

- Search and hydrate write no record. Each read emits one access-log line,
  `log_read` (`observability/logging.py:131-160`), with operation, outcome,
  namespaces and at most 200 record ids (`MAX_LOGGED_RECORD_IDS`,
  `logging.py:108`), plus the receipt id.
- That log is server operator data. It is neither in the store nor in this
  repository.

### Existing surfaces that do part of this

- `l9-memory list --tag reuse` selects the reuse records.
- `l9-memory stats` (`cli.py:467`) gives store-wide counts only, with nothing
  per stage.
- No surface computes stage metrics today.

## 2. Metric definitions

### Rules

- **Input.** Each metric reads only persisted reuse records: the fields in §1,
  from saved `list` receipts or a fixture.
- **Stages stay separate.** No metric infers one stage from another. An event
  counts toward a stage only if it carries that stage's own reference.
- **Ratios.** Every ratio is "events with field X ÷ reuse events in scope",
  never a chain ("action ÷ influence").
- **Benefit** is never counted as established from a self-report.

| ID | Metric | Reads | Definition |
| --- | --- | --- | --- |
| V-1 | reuse events | `tags ∋ "reuse"`, `metadata.reuse_event_id` | Count of distinct `reuse_event_id`, per namespace, per referenced record and per `metadata.outcome`. ACTIVE and QUARANTINED are reported separately. |
| V-2 | retrieval-attributed reuse | `metadata.attribution.retrieval_ref` | Count of V-1 events carrying a `retrieval_ref`. **Not** a count of retrievals; see §4. |
| V-3 | delivery-attributed reuse | `metadata.attribution.delivery_ref` | Count of V-1 events carrying a `delivery_ref`. |
| V-4 | influence-attributed reuse | `metadata.attribution.influence_ref` | Count of V-1 events carrying an `influence_ref`. |
| V-5 | action-attributed reuse | `metadata.attribution.action_ref` | Count of V-1 events carrying an `action_ref`. |
| V-6 | established benefit | `metadata.attribution.benefit_ref` | Count of V-1 events carrying an **established** `benefit_ref`. It is always 0 until a benefit verifier exists, because ADR-110 never stores one as established. |
| V-6u | asserted, unverified benefit | `metadata.attribution.benefit_ref_unverified` | Count of V-1 events carrying one. Reported separately and labelled "not established". It never adds to V-6. |
| V-7 | outcome distribution | `metadata.outcome` | Count per outcome value, as recorded. There is no successful-or-negative mapping in this report; CG owns that vocabulary. |
| V-8 | stage coverage | the five fields | For each stage, the share of V-1 events carrying that stage's reference. This shows how much attribution exists, not the value of memory. |
| V-9 | referenced-record reach | `metadata.referenced_record_id` | Distinct referenced records with at least one reuse event, and the top N by event count. |

## 3. Smallest realization

### What it is

An offline, read-only report script, `tools/assurance/reuse_value_report.py`.

- **Input:** one or more saved `MemoryListReceipt` JSON files, the output of
  `l9-memory list --tag reuse [--include-quarantined] --cursor …` run by an
  authorized operator, or a fixture.
- **Output:** one JSON document containing V-1 to V-9, the input files'
  digests, and the record count read.
- **Behaviour:** no network, no store connection, no live call, no write. It
  validates each record with `MemoryRecord.model_validate` and counts only
  records tagged `reuse` with a `reuse_event_id`.
- **Why a `tools/assurance` script and not a CLI subcommand:** it adds no CLI
  surface, so there is nothing new for an MCP or CLI client to depend on. It
  sits beside the existing offline evidence tools, such as
  `generate_validation_evidence.py`.

### Proposed write paths

- `docs/campaigns/memory-12-07-26/lanes/MEM-I7.md` (this note)
- `tools/assurance/reuse_value_report.py`
- `tests/unit/test_reuse_value_report.py`
- `tests/fixtures/reuse_value/` (synthetic list receipts, with no real data)
- optional: an appended ADR-110 note (see §5)

The report needs no change to `src/`, an MCP tool, the CLI, the store,
retrieval, hooks, grants, namespaces or admission.

## 4. What it cannot measure yet

- **UNKNOWN: total retrievals.** How many searches or hydrates returned a given
  record. Retrieval is not persisted (§1). The access log is server-side
  operator data, capped at 200 ids per read and outside this report's input.
  V-2 counts only reuse events that cite a retrieval.
- **UNKNOWN: delivery, influence or action for reuse events without the
  reference.** That covers every CG event to date, because CG sends none of
  the five fields. Those events count in V-1 and in no stage.
- **UNKNOWN: established benefit.** There is no verifier (ADR-110, decision
  3), so V-6 is 0 by construction.
- **UNKNOWN: rejected reuse attempts.** A rejected write persists no record
  (§1), and its write receipt is not readable through `list`.
- **UNKNOWN: non-use.** A record retrieved but never reused leaves no record.
- **UNKNOWN: quarantined reuse for a non-administrator.** Listing quarantined
  records needs administrator authority.
- **UNKNOWN: whether any live namespace has reuse records at all.** Not read,
  under MEM16.

## 5. ADR note

**Recommended:** a short appended note to ADR-110, status Proposed.

- ADR-110 decision 5 says the attribution fields are "stored, not read".
- The note would say that an offline report may read them, and that ranking
  and retrieval still never consult them.
- It would also pin V-6 = 0 until a benefit verifier exists.

The alternative is no ADR note, if the CTO reads decision 5 as being about the
retrieval paths only.

## 6. Future lane: the Cursor-Governance producer gap

Cursor-Governance sends none of the five attribution fields today, so
attribution coverage is 0% in practice: every CG reuse event counts in V-1 and
in no stage (§4). This is a gap on the CG producer side. The CTO has recorded
it as a future lane. It is not in this lane's scope, and nothing here changes
a producer.

---

# PHASE 2: realization (approved by CTO ANSWER MEM-Q24)

The CTO approved §3 as proposed, with these conditions:

- **Write paths.** Exactly the five in §3:
  - this note;
  - `tools/assurance/reuse_value_report.py`;
  - `tests/unit/test_reuse_value_report.py`;
  - `tests/fixtures/reuse_value/` (synthetic only);
  - an appended ADR-110 note.
- **ADR-110 note.** Status Proposed. It says three things:
  - an offline report may read the attribution fields;
  - ranking and retrieval never do;
  - V-6 stays 0 until an independent verifier exists.
- **Metrics.** V-1 to V-9, plus V-6u.
  - Ratios are taken over V-1 and never chained.
  - V-6u is labelled "asserted, not established" and never added to V-6.
  - V-7 records outcomes as they are, with no value judgement.
- **Inputs.** Only saved `l9-memory list` results or synthetic fixtures.
  - No live call, and no writes.
  - No change to `src/`, the CLI, MCP, hooks, grants or admission.
- **Cannot measure.** The §4 list stays here verbatim. The report prints each
  item as UNKNOWN, never as zero.
- **Tests.**
  - A synthetic fixture for each metric.
  - One test proves the script makes no network or service call.
  - One test proves V-6u never enters V-6.

## What was built

- **`tools/assurance/reuse_value_report.py`.** Reads one or more saved list
  results and validates every record with `MemoryRecord.model_validate`.
  - It counts records tagged `reuse` that carry a `reuse_event_id`, one per
    `(namespace, reuse_event_id)`. That pair is the writer's idempotency
    scope, so an event read from two saved pages is counted once.
  - V-1 breaks the count down by state (ACTIVE and QUARANTINED apart),
    namespace, referenced record and outcome.
  - With no events, every share is `null`, not 0.
  - Output: JSON with the metrics, each input's SHA-256 and record count, and
    the `unknown` list. Each `unknown` entry carries the §4 item and its text
    verbatim, with value `"UNKNOWN"`.
- **`tests/fixtures/reuse_value/`.** Two synthetic `MemoryListReceipt` files
  in the shape `record_reuse` writes:
  - `list_active.json`: one event with no attribution (the CG shape), the
    same event repeated, events with partial and full attribution plus an
    asserted benefit, a second namespace, and one non-reuse record.
  - `list_quarantined.json`: one quarantined event with an asserted benefit.
- **`tests/unit/test_reuse_value_report.py`.**
  - Per-metric tests for V-1 to V-9 and V-6u.
  - A test that ties the printed UNKNOWN items to §4 of this file word for
    word.
  - A subprocess test that runs the script with sockets refused, the client,
    transport, server, store and driver modules unavailable, and
    `MemoryService` construction refused.

Not changed: `src/`, the CLI, MCP tools, hooks, grants, namespaces, admission,
retrieval and ranking.

