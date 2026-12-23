#!/usr/bin/env bash
# Offline qualification of a Topology publication plan against local Memory 3.4.10.
# Two preflight (dry-run) passes on a fresh scratch SQLite store. No remote URL,
# no hosted credential, no --apply: nothing is written to hosted Memory.
#
# Usage: offline_qualify.sh <mem-venv> <plan-bundle-dir> <topology-bundle-dir> <out-dir> <namespaces-csv>
# <out-dir> must not exist. The script creates it, so the store is always fresh and
# an earlier run's summary.txt can never be read as this run's.
#
# It fails closed. Exit 0 happens only after the line "QUALIFICATION: PASS"; a run without
# that line did not qualify the plan. A refusal prints "QUALIFICATION: FAIL (<reason>)" and
# exits 1 when a check failed on the plan, or 2 when the run could not be carried out.
set -euo pipefail

required_version=3.4.10
summary=""
verdict=""
failed=()

say() {
  printf '%s\n' "$*"
  if [ -n "$summary" ]; then printf '%s\n' "$*" >>"$summary"; fi
}
stop() {
  verdict=FAIL
  say "QUALIFICATION: FAIL ($*)"
  exit 2
}
gate() { # <name> PASS|FAIL <detail>
  local name=$1 result=$2
  shift 2
  say "$name: $result $*"
  if [ "$result" != PASS ]; then failed+=("$name"); fi
}
# An end without a verdict is a failure, whatever its exit code was.
trap 'code=$?; if [ -z "$verdict" ]; then say "QUALIFICATION: FAIL (stopped before every check finished)"; [ "$code" -ne 0 ] || exit 2; fi' EXIT

[ "$#" -eq 5 ] || stop "usage: offline_qualify.sh <mem-venv> <plan-bundle-dir> <topology-bundle-dir> <out-dir> <namespaces-csv>"
mem="$1"; plan="$2"; topo="$3"; out="$4"; ns="$5"
for tool in jq sha256sum cmp diff; do
  command -v "$tool" >/dev/null || stop "required tool is not on PATH: $tool"
done
for program in python l9-memory; do
  [ -x "$mem/bin/$program" ] || stop "the Memory venv has no $program: $mem/bin/$program"
done
for bundle in "$plan" "$topo"; do
  [ -d "$bundle" ] || stop "a bundle must be given as its directory: $bundle"
  [ -f "$bundle/manifest.json" ] || stop "the bundle has no manifest.json: $bundle"
done
[ -f "$plan/publication-plan.json" ] || stop "the plan bundle has no publication-plan.json: $plan"
[ -n "$ns" ] || stop "no namespaces given"
[ ! -e "$out" ] || stop "the output directory already exists, use a new one: $out"
mkdir -- "$out" || stop "cannot create the output directory: $out"
out=$(cd -- "$out" && pwd -P)
mkdir "$out/data" "$out/state"
summary="$out/summary.txt"

mem_env() {
  env -i PATH=/usr/bin:/bin HOME="$out" \
    L9_MEMORY_STORE_BACKEND=sqlite L9_MEMORY_DATA_DIR="$out/data" L9_MEMORY_STATE_DIR="$out/state" \
    L9_MEMORY_PROJECTION_BACKEND=none L9_MEMORY_GRAPH_BACKEND=none L9_MEMORY_ACTIVE_BACKEND=none \
    L9_MEMORY_LOCAL_WRITE_NAMESPACES="$ns" L9_MEMORY_LOCAL_READ_NAMESPACES="$ns" \
    "$mem/bin/l9-memory" "$@"
}
memory() { # <output name> <l9-memory arguments>: a call that fails or prints no JSON stops the run
  local name=$1 code=0
  shift
  mem_env "$@" >"$out/$name.json" 2>"$out/$name.log" || code=$?
  [ "$code" -eq 0 ] || stop "l9-memory $1 ($name) exited $code: $(cat "$out/$name.json" "$out/$name.log" | tr -s '\n ' ' ' | tail -c 600)"
  jq -e type "$out/$name.json" >/dev/null 2>&1 || stop "l9-memory $1 ($name) printed no JSON"
}
digest() { # <label> <file>
  local sum
  sum=$(sha256sum <"$2") || stop "no sha256 for $2"
  sum=${sum%% *}
  [[ $sum =~ ^[0-9a-f]{64}$ ]] || stop "no sha256 for $2"
  say "sha256 $sum  $1"
}
# Per-call values that are random or wall-clock by design and carry no result.
normalize() { grep -vE '"(memory_receipt_id|created_at)":' "$1"; }

# The Memory under test states its own version. Another version proves nothing about 3.4.10.
memory health health
version=$(jq -r '.package_version // "unknown"' "$out/health.json")
[ "$version" = "$required_version" ] || stop "l9-graphite-memory is $version, required $required_version"
say "MEMORY: PASS l9-graphite-memory $version"

identity=$(jq -er '"\(.plan_id // error) version \(.plan_version // error) semantic_hash \(.semantic_hash // error)"' \
  "$plan/publication-plan.json" 2>/dev/null) || stop "publication-plan.json does not state plan_id, plan_version and semantic_hash"
say "PLAN: $identity"
digest "plan publication-plan.json" "$plan/publication-plan.json"
digest "plan manifest.json" "$plan/manifest.json"
digest "topology manifest.json" "$topo/manifest.json"

# Step 1.4. Memory 3.4.10 admits any provenance.repository string, but its repository
# selector takes owner/name only and compares it exactly. A record stored under another
# spelling can never be found by repository, so this asks the selector's own validator.
"$mem/bin/python" -I - "$plan/publication-plan.json" >"$out/provenance.json" 2>"$out/provenance.log" <<'PY' ||
import collections
import json
import sys

from l9_graphite_memory.contracts.requests import require_repository


def findable(value):
    if value is None:
        return True
    try:
        return isinstance(value, str) and require_repository(value) == value
    except ValueError:
        return False


with open(sys.argv[1], encoding="utf-8") as handle:
    candidates = json.load(handle)["candidates"]
repositories = [
    item["memory_intent"]["request"]["provenance"].get("repository")
    for item in candidates
    if item["eligibility"]["status"] == "eligible"
]
refused = collections.Counter(str(value) for value in repositories if not findable(value))
json.dump(
    {"eligible": len(repositories), "refused": sum(refused.values()), "values": refused},
    sys.stdout,
    sort_keys=True,
)
PY
  stop "the provenance check did not run: $(tail -n 1 "$out/provenance.log")"
eligible=$(jq -er '.eligible' "$out/provenance.json") || stop "the provenance check gave no eligible count"
refused=$(jq -er '.refused' "$out/provenance.json") || stop "the provenance check gave no refused count"
if [ "$eligible" -gt 0 ]; then
  gate ELIGIBLE PASS "$eligible eligible intents"
else
  gate ELIGIBLE FAIL "0 eligible intents, so nothing would be qualified"
fi
if [ "$eligible" -eq 0 ]; then
  gate PROVENANCE FAIL "no eligible intent to check"
elif [ "$refused" -eq 0 ]; then
  gate PROVENANCE PASS "every eligible provenance.repository is owner/name or absent"
else
  gate PROVENANCE FAIL "$refused of $eligible eligible intents carry a provenance.repository that is not owner/name: $(jq -c '.values' "$out/provenance.json")"
fi

memory stats-before stats
memory preflight-1 ingest-topology-plan --plan "$plan" --topology-bundle "$topo"
memory preflight-2 ingest-topology-plan --plan "$plan" --topology-bundle "$topo"
memory stats-after stats
for n in 1 2; do
  normalize "$out/preflight-$n.json" >"$out/preflight-$n.normalized.json" || stop "the preflight $n receipt could not be normalized"
  digest "preflight-$n.json" "$out/preflight-$n.json"
  digest "preflight-$n.normalized.json" "$out/preflight-$n.normalized.json"
done

if cmp -s "$out/preflight-1.normalized.json" "$out/preflight-2.normalized.json"; then
  gate IDENTICAL PASS "both preflight receipts match (excluding memory_receipt_id, created_at)"
else
  gate IDENTICAL FAIL "the preflight receipts differ"
  say "$(diff "$out/preflight-1.normalized.json" "$out/preflight-2.normalized.json" | head -20)"
fi
if jq -e '.records == 0 and .receipts == 0' "$out/stats-before.json" >/dev/null &&
  cmp -s "$out/stats-before.json" "$out/stats-after.json"; then
  gate STORE PASS "0 records and 0 receipts before and after both preflights"
else
  gate STORE FAIL "the store was not empty before the run, or a preflight changed it"
  say "$(diff "$out/stats-before.json" "$out/stats-after.json" | head -20)"
fi
# The command exits 0 whenever it emits a receipt, so equal receipts alone do not prove
# qualification. Every eligible intent must be admitted in preflight: a failed,
# memory-rejected or quarantined intent fails the run. Policy-held, rejected and skipped
# candidates are the plan's own and are allowed.
for n in 1 2; do
  counts=$(jq -c '{eligible_count, admitted_count, failed_count, memory_rejected_count, quarantined_count, held_count, rejected_count, skipped_count}' "$out/preflight-$n.json")
  if jq -e --argjson eligible "$eligible" '.mode == "preflight" and $eligible > 0 and .eligible_count == $eligible and .admitted_count == $eligible and .failed_count == 0 and .memory_rejected_count == 0 and .quarantined_count == 0' "$out/preflight-$n.json" >/dev/null; then
    gate "ADMISSION-$n" PASS "$counts"
  else
    gate "ADMISSION-$n" FAIL "$counts"
  fi
done

if [ "${#failed[@]}" -eq 0 ]; then
  say "QUALIFICATION: PASS"
  verdict=PASS
  exit 0
fi
verdict=FAIL
say "QUALIFICATION: FAIL (${failed[*]})"
exit 1
