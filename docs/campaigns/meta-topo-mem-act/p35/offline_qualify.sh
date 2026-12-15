#!/usr/bin/env bash
# Offline qualification of a Topology publication plan against local Memory 3.4.10.
# Two preflight (dry-run) passes on a fresh scratch SQLite store. No remote URL,
# no hosted credential, no --apply: nothing is written to hosted Memory.
# Usage: offline_qualify.sh <mem-venv> <plan-bundle> <topology-bundle> <out-dir> <namespaces-csv>
set -euo pipefail
mem="$1"; plan="$2"; topo="$3"; out="$4"; ns="$5"
mkdir -p "$out/data" "$out/state"
mem_env() {
  env -i PATH=/usr/bin:/bin HOME="$out" \
    L9_MEMORY_STORE_BACKEND=sqlite L9_MEMORY_DATA_DIR="$out/data" L9_MEMORY_STATE_DIR="$out/state" \
    L9_MEMORY_PROJECTION_BACKEND=none L9_MEMORY_GRAPH_BACKEND=none L9_MEMORY_ACTIVE_BACKEND=none \
    L9_MEMORY_LOCAL_WRITE_NAMESPACES="$ns" L9_MEMORY_LOCAL_READ_NAMESPACES="$ns" \
    "$mem/bin/l9-memory" "$@"
}
# Per-call values that are random or wall-clock by design and carry no result.
normalize() { grep -vE '"(memory_receipt_id|created_at)":' "$1"; }
mem_env stats >"$out/stats-before.json" 2>&1 || true
mem_env ingest-topology-plan --plan "$plan" --topology-bundle "$topo" >"$out/preflight-1.json"
mem_env ingest-topology-plan --plan "$plan" --topology-bundle "$topo" >"$out/preflight-2.json"
mem_env stats >"$out/stats-after.json" 2>&1 || true
normalize "$out/preflight-1.json" >"$out/preflight-1.normalized.json"
normalize "$out/preflight-2.json" >"$out/preflight-2.normalized.json"
{
  echo "l9-graphite-memory $(uv pip show --python "$mem/bin/python" l9-graphite-memory 2>/dev/null | sed -n 's/^Version: //p')"
  echo "plan sha256: $(sha256sum "$plan/publication-plan.json" | cut -d' ' -f1)"
  echo "plan manifest sha256: $(sha256sum "$plan/manifest.json" | cut -d' ' -f1)"
  sha256sum "$out"/preflight-*.json
  if cmp -s "$out/preflight-1.normalized.json" "$out/preflight-2.normalized.json"; then
    echo "RESULT: IDENTICAL (excluding memory_receipt_id, created_at)"
  else
    echo "RESULT: DIFFERENT"; diff "$out/preflight-1.normalized.json" "$out/preflight-2.normalized.json" | head -20
  fi
  if cmp -s "$out/stats-before.json" "$out/stats-after.json"; then echo "STORE: unchanged by preflight (stats identical)"; else echo "STORE: stats differ"; diff "$out/stats-before.json" "$out/stats-after.json" | head; fi
} | tee "$out/summary.txt"
# Admission gate: the command exits 0 whenever it emits a receipt, so equal receipts
# alone do not prove qualification. Every eligible intent must be admitted in preflight;
# failed, memory-rejected or quarantined intents fail the run. Policy-held, rejected and
# skipped candidates are the plan's own and are allowed.
status=0
for n in 1 2; do
  counts=$(jq -c '{eligible_count, admitted_count, failed_count, memory_rejected_count, quarantined_count, held_count, rejected_count, skipped_count}' "$out/preflight-$n.json")
  if jq -e '.eligible_count == .admitted_count and .failed_count == 0 and .memory_rejected_count == 0 and .quarantined_count == 0' "$out/preflight-$n.json" >/dev/null; then
    echo "ADMISSION run $n: PASS $counts"
  else
    echo "ADMISSION run $n: FAIL $counts"; status=1
  fi
done | tee -a "$out/summary.txt"
grep -q 'ADMISSION run [12]: FAIL' "$out/summary.txt" && status=1
grep -q '^RESULT: IDENTICAL' "$out/summary.txt" || status=1
grep -q '^STORE: unchanged' "$out/summary.txt" || status=1
exit "$status"
