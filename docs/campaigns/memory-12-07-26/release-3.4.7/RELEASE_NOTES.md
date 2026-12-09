# l9-graphite-memory 3.4.7 — release notes (candidate)

Campaign memory-12-07-26, lane MEM-REL-347 (cut stage; `../lanes/MEM-REL-347.md`),
the same cut-then-receipt flow as 3.4.6 (operator decision MEM17). This is not
admission: the receipt follows as lane MEM-REL-347-RECEIPT at this PR's merge
commit, and nothing is tagged, published or deployed here.

**Range.** The 3.4.6 admitted commit `69862f2c` (#292, the 3.4.6 version
carriers) to `origin/main` `eeec36cb` as of 2026-12-09, from
`git log --first-parent 69862f2c..origin/main` fetched fresh: 11 commits. The
cut was taken at `b3d8e1cb` (6 commits); `origin/main` was merged into this
branch on 2026-12-09, adding #301, #303 and #304 below, and again later the same day, adding #309, and then #312. Anything merged after
`eeec36cb` must be added here before the receipt is filled.

## Corrections (change package behavior; all on the read path)

| PR | Commit | Effect for users |
|---|---|---|
| #291 | `3680ff81` | **Legacy upcasters are deterministic** (ADR-029 amendment 2026-12-08, Proposed; operator decision MEM15). No upcaster reads the clock or a random source (`src/l9_graphite_memory/schema/upcasters.py`). A legacy row with no event time takes `valid_from` from its persisted `created_at`/`recorded_at`, with `source_observed_at` null. A row with neither is refused on read with `UnsupportedSchemaVersion`. A missing `record_id` is a uuid5 over a fixed, documented namespace and `group_id` plus the original digest. A legacy row now reads back identically every time. |
| #294 | `0188a10a` | **Flat v1 rows read** (MEM-I8 part 1). `v1_to_v2` consumes the 14 flat keys it maps and keeps them in `metadata.legacy_payload`, instead of leaving them in place and having the row refused as carrying extra fields. #291's guarantees hold; `reference_time` and `timestamp` are not v1 fields and are still refused. One test case was removed and declared in `tools/assurance/suite_declared_removals.json`. |
| #296 | `c0e1b9a1` | **A refused legacy row no longer fails its namespace read** (MEM-I8b). Stores decode `list_records`, `list_record_page`, `search_record_window` and the phase-lock snapshot row by row. A row the schema registry refuses is carried internally (record id and the sha256 of its stored JSON) instead of failing the read. `memory.list` reports `PARTIAL`. Search reports the unreadable rows in `stores_failed["canonical"]` (`PARTIAL`); hydrate adds a warning. `snapshot_digest` includes refused rows and is byte-identical when there are none. No response schema changes. |
| #298 | `b3d8e1cb` | **A truncated candidate window is never reported as proven-empty** (MEM-I9; ADR-039 amendment 2026-12-08, Proposed). A search whose window was truncated and that found no match is `PARTIAL` with `stores_failed["candidate-window"]`, not an empty `COMPLETE`; hydrate carries that status with a warning. A truncated window that served hits keeps its status. |
| #304 | `e547b1c1` | **`memory.list` cursors advance past refused rows** (MEM-I8c; `docs/campaigns/ci-core-pec-2026-12/MEM-I8c/REPORT.md`). `next_cursor` is minted from the last *scanned* row of a page, decoded or refused, not the last decoded record. A page whose rows are all refused now returns a cursor instead of ending the listing, and a trailing refused row is not re-scanned on the next page. Internally `RecordPage` gains `scanned_position` and `ListPosition.from_row`; SQLite and PostgreSQL `list_record_page` select `recorded_at`. No response schema changes. |
| #309 | `e86307a` | **An unread candidate window stamps no truncation claim** (MEM-I9b; `docs/campaigns/memory-fr01/MEM-I9b/REPORT.md`; supersedes #305). Amends #298: when the store's window read raises (a store error or a deadline interrupt), `candidate_window_truncated` is `None`, not `False`; an answered read still carries the store's explicit bool. Status, hits, `stores_failed` and `result_digest` are unchanged. One test was renamed and its three backend node ids declared in `tools/assurance/suite_declared_removals.json`. |

### Interface change for `SearchReceipt` readers (#298, amended by #309)

`SearchReceipt.candidate_window_truncated` changes from `bool` (default `False`)
to `bool | None` (default `None`, meaning "not reported"). As amended by #309
(MEM-I9b, MEM-Q32), the planner stamps the store's explicit `True` or `False` on
every receipt for a read the store answered (`COMPLETE` or `PARTIAL`), and `None`
only when the store read FAILED (a store error or a deadline interrupt), because
nothing was then observed about the window. A 3.4.7 service can therefore send
`null` on a `FAILED` receipt; a client built against `bool` must accept `null`
there. A reader of a stored or hand-built receipt that lacks the field now
sees `None` instead of `False`. A consumer that read `False` as "nothing was
missed" should treat `None` as unknown; the Cursor-Governance consumer already
does (MEM-G1). A search that found nothing in a truncated window also changes
from `COMPLETE` to `PARTIAL`. `MEMORY_SCHEMA_VERSION` stays `2.2.0`: no response
model gains a field. **UNKNOWN:** whether the schema-version policy counts a
widened field type; the receipt must confirm it against
`tests/regression/test_l1_sto_f03_schema_version.py` (it passes at the cut).

## Version carriers

Every version carrier reads 3.4.7 (`CARRIER_EDITS.md`). U1–U18 were applied in
the cut commit `1cd94396`. The protected carriers P1–P4 (`Dockerfile:9`,
`Dockerfile:62`, `.l9/deployment.yaml:8`, `.l9/deployment.yaml:258`) were
applied by #313 (commit `e54d5728`, merged into this branch at `733f1b08` on
2026-12-09T22:51:04Z) under the operator's line, typed in the cut session
(event `114f9693`, L-1):

> APPROVED: P1-P4 version carriers 3.4.6->3.4.7 on memory#306

## Tooling (not in the wheel)

| PR | Commit | Effect |
|---|---|---|
| #297 | `abcccc35` | **Offline reuse-value report** (MEM-I7; ADR-110 note, Proposed). `tools/assurance/reuse_value_report.py` reads saved `l9-memory list` results or fixtures and reports V-1 to V-9 and V-6u over reuse records. It makes no live call and writes nothing to memory. Nothing changes in `src/`, the CLI, MCP, hooks, grants or admission. |

## Release records (no package behavior change)

| PR | Commit | Effect |
|---|---|---|
| #293 | `c312d7dc` | The 3.4.6 admission receipt (`docs/receipts/l9-memory-release-3.4.6.md`, MEM-REL-RECEIPT). |
| #301 | `412762b0` | Campaign record: registers the memory-12-07-26 auditor in `docs/campaigns/memory-12-07-26/cto-grants.json` (MEM-AUDREG-M). |
| #312 | `eeec36cb` | **Product declaration** (MEM-SECOND-PRODUCT, supersedes #311): declares l9-graphiti-memory as an SCE v0.20.0 compiler product (`authority/**`, `contracts/compiler-core.yaml`, `repository-spec.yaml`, `semantics.lock.yaml`, `workflow-spec.yaml`, campaign docs) and a 5-line addition to `tools/assurance/check_recursive_alignment.py`. Nothing in `src/` changes; none of these files is in the wheel. |

## Tests (not in the wheel)

| PR | Commit | Effect |
|---|---|---|
| #303 | `d8cc8d84` | **GRAPH-ON qualification phase 1** (MEM-GQ1): offline isolation, provider-failure and evidence-binding proofs (`tests/integration/test_neo4j_graph_on_isolation.py`, `tests/qualification/graph_on_receipt.py` and its tests) plus docs. Nothing in `src/` changes; the graph-enabled carrier is still not qualified (below). |

## Not in this release

- **GRAPH-ON qualification.** The graph-enabled carrier is not qualified here;
  P-1 and P-2 belong to lane MEM-GQ. No `GRAPH_BACKEND` change is part of this
  cut.
- **The Cursor-Governance consumer change for #298.** It belongs to the CG CTO.
