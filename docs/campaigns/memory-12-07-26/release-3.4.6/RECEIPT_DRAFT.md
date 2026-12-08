# Draft — l9-graphite-memory 3.4.6 release admission

> **Draft, not a receipt.** At the cut, this text is copied to
> `docs/receipts/l9-memory-release-3.4.6.md` with every `<to fill at cut>`
> marker replaced by an observed value and this banner removed. It is modelled
> on `docs/receipts/l9-memory-release-3.4.5.md`. No value below is a digest,
> sha or run id that was observed for 3.4.6. Campaign memory-12-07-26, lane
> MEM-REL-PREP.

---

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/l9-memory-release-3.4.6.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.6
updated: <to fill at cut>
/L9_META -->

# l9-graphite-memory 3.4.6 release admission

Admits package `3.4.6` for publication. The release coordinator prepares this
record. It is not a decision until the decision owner merges it on the default
branch (ADR-094). It does not move or recreate any earlier tag.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.6` |
| Admitted source | `<to fill at cut: 40-hex commit of the carrier commit>` |
| Admitted source tree | `<to fill at cut: git rev-parse <admitted source>^{tree}>` |
| Merged pull requests | #274, #282 and #286 (corrections); #276, #277, #278, #279, #280, #281, #283, #284, #285, #287 and #288; dependency updates #270, #271, #272 and #273; and the pull request carrying this receipt (3.4.6 version carriers). Add any pull request merged after `ce23acc6` before the cut |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` (to confirm at cut; see Compatibility) |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.6-py3-none-any.whl` |
| Wheel sha256 | `<to fill at cut>` |
| Sdist | `l9_graphite_memory-3.4.6.tar.gz` |
| Sdist sha256 | `<to fill at cut>` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=<to fill at cut>` |
| Release tag | `v3.4.6`, annotated, not yet created; to be created on the admitted source |
| Source CI | the pull request carrying this receipt |

## Why 3.4.6

3.4.5 (`e2784039`) is deployed (l9-deploy run 47231333997, 2026-12-04, CI
evidence). 3.4.6 carries three corrections merged since then:

- **#282:** the Graphiti projection forwards a record's `temporal.valid_from`
  to `add_memory` as a timezone-aware `reference_time`. Graph episodes are dated
  by event time. A naive time is refused, and no default time is synthesized.
- **#274:** `memory.record_reuse` reports a reuse that admission quarantined as
  `quarantined`, not `recorded`.
- **#286:** `memory.record_reuse` maps write statuses by allowlist (an unknown
  status is `rejected`, not `recorded`). Its `tools/call` result carries
  `isError: true` when the status is `quarantined` or `rejected`.

Everything else in the range is docs, tests, formatting, CI dependencies or
corpus re-projection (`docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`).
The admitted source's `.github/workflows` files equal the default branch's:
`<to fill at cut: result of VERIFICATION_PLAN.md step 5>`.

## How the digests were obtained

`<to fill at cut>`: the repository's single build recipe
(`scripts/build_release_artifacts.sh`) run twice with
`SOURCE_DATE_EPOCH=<to fill at cut>`, Python `<to fill at cut>`, zlib
`<to fill at cut>` and `build` `<to fill at cut>`, each run in its own clean
clone of `<admitted source>` (tree `<admitted source tree>`). Record whether both
runs produced the two digests above, whether the canonical-set check reported
`PASS` each time, and whether `cmp` reported the two wheels identical and the
two sdists identical. Neither run is a CI run.

## Integration evidence

`<to fill at cut>`: targeted local runs at the admitted source (version,
carrier, release-workflow, graph-on carrier, release-evidence and
record_reuse / reference_time tests), with pass and skip counts. The full suite
runs in CI on the pull request. GRAPH-ON live qualification for 3.4.6 is not
claimed (operator decision MEM11 pending).

## Compatibility

`MemoryReuseStatus` gains the value `quarantined` (#274). The
`memory.record_reuse` tool result carries `isError: true` for a quarantined or
rejected reuse (#286). No response model gains a field. The release cut must
confirm against `tests/regression/test_l1_sto_f03_schema_version.py` that
`MEMORY_SCHEMA_VERSION` stays `2.2.0`, and record the result here:
`<to fill at cut>`. The control plane stays `memory-control-plane/v1`.
`ADMISSION_POLICY_VERSION` stays `memory-admission/v4`.

## What this record does not claim

- No `v3.4.6` tag exists at the time of writing. The tag names the admitted
  source above, not this receipt's commit.
- Nothing is published yet. `release.yml` uploads only after this receipt is on
  the default branch, the tag names the admitted source, and the protected
  `release` environment approves the run.
- The hosted service runs 3.4.5 (`/healthz` `package_version` `3.4.5`, observed
  2026-12-08T00:47:02Z). The C1 deploy is a separate run through
  `release-dispatch.yml` and l9-deploy's `production` approval.
- This receipt does not claim the production-composition proof, which needs the
  deployed carrier.
- It does not claim GRAPH-ON qualification (MEM11 pending) or the hosted grant
  derivation (an operator action).
- M-H3 remains a pending disposition (as stated for 3.4.5; confirm at cut).
