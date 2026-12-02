<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/Memory_Last_Mile_2026-12-01/PROOF_KIT_3_2_0.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.2.0
updated: 2026-12-01
/L9_META -->

# 3.2.0 live proof kit

This kit is the live proof of the 3.2.0 exit criteria in
[`EXECUTABLE_SPEC.md` §8](../MEM_STATE_01_Memory_2026-12-01/EXECUTABLE_SPEC.md).

**When it runs (D29).** The operator runs it **once**, against **the deployed final release**, after the single C1
deploy of that release. This is the same occasion as the five-actor proof (`PROOF_KIT.md`), not one run per release.
The criteria were introduced in 3.2.0, and the final release must still meet them. Nothing in this kit runs
before that deploy.

Until then, every check is validatable offline: CI runs the helper's unit tests against fixture evidence.

Client login and the evidence envelope conventions are the same as the five-actor kit (`PROOF_KIT.md`, #209); this
kit adds only the 3.2.0 scenarios. The offline helper is
[`tools/assurance/memory_320_live_proof.py`](../../../tools/assurance/memory_320_live_proof.py). It writes the
plan, validates the evidence and prints PASS or FAIL per criterion. It makes no network call and reads no secret.

## Criteria

| # | Criterion (spec §8) | Evidence | Pass when |
|---|---|---|---|
| 1 | A `claude-code` write is found from `cursor` by `author` + `recorded_after`, and the reverse | `s1/<author>-write.json`; `s1/<reader>-search-<author>.json` | the author's record is among the hits; every hit has `provenance.source_agent_id == author` and `temporal.recorded_at` after `recorded_after`; the receipt echoes both selectors and reports `selector_canonicalization` `memory.search-selectors/v2` |
| 2 | A campaign fact written to two repository namespaces with one key is returned by one tagged cross-namespace search | `s2/write-l9-graphiti-memory.json`, `s2/write-cursor-governance.json`, `s2/search.json` | two distinct admitted records with the same `idempotency_key`; one `memory.search` over both namespaces with the campaign tag returns both, each in its own namespace and carrying the tag; a tags-only search stays `memory.search-selectors/v1` (D27) |
| 3 | The read receipt names the reader | the scenario 1 searches | the receipt's `reader_agent_id` equals the actor that ran the search, and the receipt carries `reader_surface_ref` |
| 4 | Trust above the cap is clamped with a warning | `s4/write.json`, `s4/get.json` | the write with `source_trust: 1.0` carries a `source_trust_clamped` warning, and the stored record has `provenance.source_trust == 0.8` (agent door cap, D14) |
| 5 | A mismatched `surface:` tag is stored as `claimed-surface:` (D25) | `s5/write.json`, `s5/get.json` | the write carries a `surface_tag_claimed` warning; the stored tags hold `claimed-surface:proof-forged-surface`, not `surface:proof-forged-surface`, and exactly one server `surface:` stamp |

Criteria 2, 4 and 5 are written by `claude-code`. Its agent registry grants write on both `l9-graphiti-memory` and
`cursor-governance`; a refused write in scenario 2 means a missing grant, and the proof fails.

## Run

```bash
RUN=proof320-$(date -u +%Y%m%dT%H%M%SZ)
RELEASE=<version of the deployed final release>
python tools/assurance/memory_320_live_proof.py plan --out-dir "$RUN" --run-id "${RUN#proof320-}" --release "$RELEASE"
curl -sS https://memory.quantumaipartners.com/healthz > "$RUN/healthz.json"
```

`plan.json` holds:

- `recorded_after`, the time the plan was made;
- `expected_package_version`, the `--release` given, which `/healthz` must report.

Make every write after generating the plan.

**Writing.** For each scenario, call `memory.write_agent` with the planned `write` arguments from `plan.json`. On a
host with a Cursor-Governance checkout, the arguments can be built with `python -m ops.memory.agent_write build ...
--idempotency-key <planned key>`. The builder has no `source_trust` flag, so scenario 4 is passed verbatim.

**Reading.** Each search passes the planned `search` arguments verbatim:

- scenario 1: `query`, `namespaces`, `author`, `recorded_after`;
- scenario 2: `query`, two `namespaces`, `tags`.

The `get` calls in scenarios 4 and 5 pass `{"record_id": <the write's record_id>}`. `claude-code` also calls
`memory.capabilities` once (no arguments), filed as `capabilities.json`.

**Filing evidence.** Save each result in the same envelopes as `PROOF_KIT.md`:

- writes: `{"schema": "l9.memory.320-live-proof-write/v1", "actor", "tool", "arguments", "result"}`;
- reads: `{"schema": "l9.memory.320-live-proof-read/v1", "reader", "tool", "arguments", "result"}`.

The file names are in `plan.json`.

```bash
python tools/assurance/memory_320_live_proof.py validate --plan "$RUN/plan.json" --evidence "$RUN"
```

There are ten checks:

- plan;
- healthz: `package_version` equal to the planned release, `status` `complete`;
- capabilities: `search_selector_canonicalization` is `memory.search-selectors/v2`;
- two author reads and two reader checks;
- campaign fact, trust clamp and surface claim.

A shared record id, idempotency key, or tag is not the planned fact. Each write check requires the envelope's
sent arguments to equal the planned write, and each returned record's `content` and `provenance.source_agent_id`
to equal that write and its actor. Offline validation still does not authenticate a capture; it only refuses
evidence that disagrees with the plan.

Exit 0 only when all pass.

## Names bound to #215 (main df0b1bb)

The names the checks read live in one block in the helper and are written into `plan.json` as `bound_names`. A plan
made with other names is refused, and `tests/unit/test_memory_320_live_proof.py` imports the merged contracts and
fails if any name drifts from them.

| Name | Source |
|---|---|
| search selectors `author`, `recorded_after` | `MemorySearchRequest` and the `memory.search` input schema (#215) |
| receipt echo `author`, `recorded_after` | `SearchReceipt` (#215) |
| reader `reader_agent_id`, `reader_surface_ref` | `SearchReceipt` and `HydrationResult` (#215, F3, from #204's reader-attribution helper) |
| `selector_canonicalization` `memory.search-selectors/v1` / `v2` | `SearchReceipt`; `SEARCH_SELECTOR_CANONICALIZATION_V1`/`_V2` in `contracts/requests.py` (D27) |
| capability `search_selector_canonicalization` | `ControlPlaneCapabilities` (`memory.capabilities`) |
| `source_trust_clamped`, `surface_tag_claimed`, `claimed-` | M-D (#210, merged) |

## Limits

- The scenario 1 searches prove that `author` filters (no hit by another actor) and that the record is reachable
  from the other host. Which host ran the search is shown twice: by the receipt's reader field (criterion 3) and by
  the envelope's `reader`. The envelope's `reader` is operator-attested.
- `recorded_after` is exclusive (spec §4 M-C1). The validator requires every hit to be strictly later than it.
- Search must report `status: complete`. A `partial` search fails the criterion rather than passing on a degraded
  read.
