#!/usr/bin/env bash
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: scripts/validate_release.sh
#   layer: operations
#   owner: memory-control-plane
#   status: active
#   version: 2.6.0
#   updated: 2026-12-22

# Release validation is OBSERVATIONAL. It reads, hashes, builds into an
# untracked workspace, runs tests, installs temporary artifacts, emits
# temporary evidence, compares, and fails. It never rewrites tracked
# validation evidence or source, and never repairs candidate drift.
# Repository-wide file inventories and per-file metadata headers are retired
# (ADR-099): nothing here generates or checks them. A pull request's changed
# files are listed in its body, not in a tracked inventory.
#
#   L9_RELEASE_EVIDENCE_DIR   evidence workspace (default build/release-validation;
#                             never the tracked validation/ tree)
#   L9_RELEASE_ARTIFACT_DIR   publication mode: validate the wheel/sdist already
#                             present there and build nothing. Unset: build the
#                             artifact set once into the evidence workspace.
#   L9_RELEASE_COVERAGE       1: the suite run also measures branch coverage into
#                             the evidence workspace (ci.yml's nightly lane).
#                             Unset for a release. The tests run are the same.
set -euo pipefail
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
# Prefer the uv-managed venv when present (ADR-069). Wheel-smoke below still
# uses an isolated pip --target install and must not rely on this PATH.
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  export PATH="$ROOT/.venv/bin:$PATH"
fi

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# GNU realpath -m is not on Darwin (BSD realpath rejects -m). Same semantics:
# absolute form, collapse . and .., resolve symlinks on the longest existing
# prefix, and keep a not-yet-existing suffix. A string prefix of the raw path
# is not the guard.
canon_path() {
  python3 - "$1" <<'PY'
import os
import sys

path = os.path.abspath(sys.argv[1])
rest = path
missing = []
while rest and rest != os.sep and not os.path.lexists(rest):
    rest, tail = os.path.split(rest)
    missing.append(tail)
if rest and os.path.lexists(rest):
    resolved = os.path.realpath(rest)
else:
    resolved = rest or os.sep
for tail in reversed(missing):
    resolved = os.path.join(resolved, tail)
print(os.path.normpath(resolved))
PY
}

# --- Evidence workspace -------------------------------------------------------
OUT="${L9_RELEASE_EVIDENCE_DIR:-$ROOT/build/release-validation}"
case "$OUT" in
  /*) ;;
  *) OUT="$ROOT/$OUT" ;;
esac
# Canonicalize lexically even when components do not exist yet, so a path such
# as "$ROOT/missing/../validation" is recognized as the tracked tree before
# anything is created or deleted.
OUT="$(canon_path "$OUT")"
ROOT_REAL="$(canon_path "$ROOT")"
case "$OUT" in
  "$ROOT_REAL"/validation|"$ROOT_REAL"/validation/*)
    fail "tracked validation/ is candidate content, not an evidence workspace (set L9_RELEASE_EVIDENCE_DIR elsewhere)" ;;
  "$ROOT_REAL") fail "evidence workspace must not be the repository root" ;;
  *) ;;
esac
if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  case "$OUT" in
    "$ROOT_REAL"/*)
      OUT_REL="${OUT#"$ROOT_REAL"/}"
      if [[ -n "$(git -C "$ROOT" ls-files -- "$OUT_REL" | head -n 1)" ]]; then
        fail "evidence workspace $OUT_REL overlaps tracked content"
      fi ;;
    *) ;;
  esac
fi

# --- Release artifact input ---------------------------------------------------
if [[ -n "${L9_RELEASE_ARTIFACT_DIR:-}" ]]; then
  [[ -d "$L9_RELEASE_ARTIFACT_DIR" ]] || fail "L9_RELEASE_ARTIFACT_DIR is not a directory: $L9_RELEASE_ARTIFACT_DIR"
  ART="$(cd -- "$L9_RELEASE_ARTIFACT_DIR" && pwd)"
  ARTIFACT_MODE="publication"
  WHEEL_COUNT="$(find "$ART" -maxdepth 1 -name 'l9_graphite_memory-*.whl' | wc -l | tr -d ' ')"
  [[ "$WHEEL_COUNT" == "1" ]] || fail "publication mode needs exactly one release wheel in $ART (found $WHEEL_COUNT)"
else
  ART="$OUT/dist"
  ARTIFACT_MODE="self-contained"
fi

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "$TMP_ROOT"' EXIT
rm -rf "$OUT" "$ROOT/.pytest_cache"
find "$ROOT/src" -maxdepth 1 -type d -name "*.egg-info" -exec rm -rf {} +
find "$ROOT" -path "$ROOT/.venv" -prune -o -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$ROOT" -path "$ROOT/.venv" -prune -o -type f -name '*.pyc' -exec rm -f {} +
mkdir -p "$OUT/logs"
[[ "$ARTIFACT_MODE" == "self-contained" ]] && mkdir -p "$ART"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1784592000}"

# A failing step must still print its log: under `set -e` the step's own
# failure used to end the script before `cat`, so CI showed the step name and
# nothing else. The exit status is preserved, so a failure still fails.
run() {
  name="$1"; shift
  printf '== %s ==\n' "$name"
  local status=0
  "$@" >"$OUT/logs/$name.txt" 2>&1 || status=$?
  cat "$OUT/logs/$name.txt"
  return "$status"
}

# Digest of every tracked byte: proves the candidate is identical before and
# after validation. Only possible where git can enumerate the candidate.
candidate_digest() {
  if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$ROOT" ls-files -z | LC_ALL=C sort -z \
      | while IFS= read -r -d '' entry; do
          [[ -f "$ROOT/$entry" ]] && sha256sum -- "$ROOT/$entry"
        done | sha256sum | cut -d' ' -f1
  else
    printf 'unavailable\n'
  fi
}

# Read-only candidate check: the tracked bytes after substantive validation
# equal the bytes before it. A difference is drift the candidate owner must
# repair through explicit preparation, never here.
candidate_integrity() {
  label="$1"
  log="$OUT/logs/candidate_integrity_$label.txt"
  printf '== candidate_integrity_%s ==\n' "$label"
  digest="$(candidate_digest)"
  {
    printf 'candidate digest before: %s\n' "$DIGEST_BEFORE"
    printf 'candidate digest %s: %s\n' "$label" "$digest"
  } >"$log"
  if [[ "$digest" != "$DIGEST_BEFORE" ]]; then
    cat "$log"
    fail "candidate integrity ($label): tracked candidate bytes changed; prepare and refreeze the candidate"
  fi
  # Without git the candidate cannot be enumerated: say so instead of passing,
  # so the evidence check for this log fails closed rather than claiming it.
  if [[ "$digest" == "unavailable" ]]; then
    printf 'UNVERIFIED: candidate integrity (%s): no git work tree to enumerate\n' "$label" >>"$log"
  else
    printf 'PASS: candidate integrity (%s)\n' "$label" >>"$log"
  fi
  cat "$log"
}

DIGEST_BEFORE="$(candidate_digest)"
printf 'candidate digest before: %s\n' "$DIGEST_BEFORE" | tee "$OUT/logs/candidate_digest.txt"

# V-001 inputs (ADR-101). The suite is judged, not counted: the run's JUnit
# report, the node ids collected here, and the node ids collected at the
# merge-base with L9_SUITE_BASE_REF (default origin/main). The base tree is
# exported read-only with git archive into the temporary root and collected in
# this same environment. A base that cannot be determined (no git, unknown
# ref, no merge-base, failed export) is recorded as UNRESOLVED rather than
# skipped, so the evidence check fails closed instead of passing.
suite_base_collection() {
  local log="$OUT/logs/suite_base.txt" ref="${L9_SUITE_BASE_REF:-origin/main}"
  local base="" status=0 tree="$TMP_ROOT/suite-base"
  printf '== suite_base ==\n'
  printf 'base ref: %s\n' "$ref" >"$log"
  if ! command -v git >/dev/null 2>&1 || ! git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    printf 'UNRESOLVED: no git work tree; the merge-base with %s cannot be determined\n' "$ref" >>"$log"
  elif ! git -C "$ROOT" rev-parse --verify --quiet "$ref^{commit}" >/dev/null; then
    printf 'UNRESOLVED: base ref %s is not a commit here (fetch it, or set L9_SUITE_BASE_REF)\n' "$ref" >>"$log"
  elif ! base="$(git -C "$ROOT" merge-base HEAD "$ref")"; then
    printf 'UNRESOLVED: HEAD and %s have no merge-base in this history (shallow: %s)\n' \
      "$ref" "$(git -C "$ROOT" rev-parse --is-shallow-repository)" >>"$log"
  else
    printf 'head sha: %s\nbase sha: %s\nshallow: %s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$base" \
      "$(git -C "$ROOT" rev-parse --is-shallow-repository)" >>"$log"
    mkdir -p "$tree"
    if git -C "$ROOT" archive --format=tar "$base" | tar -x -C "$tree"; then
      (cd "$tree" && PYTHONPATH="$tree/src" pytest --collect-only -q) \
        >"$OUT/logs/pytest_collect_base.txt" 2>&1 || status=$?
      printf 'base collection exit status: %s\n' "$status" >>"$log"
    else
      printf 'UNRESOLVED: git archive of %s failed\n' "$base" >>"$log"
    fi
  fi
  cat "$log"
}

SUITE_COVERAGE=()
if [[ "${L9_RELEASE_COVERAGE:-}" == "1" ]]; then
  export COVERAGE_FILE="$OUT/.coverage"
  SUITE_COVERAGE=(--cov=l9_graphite_memory --cov-branch
    --cov-report="xml:$OUT/coverage.xml" --cov-report=term:skip-covered)
fi
# The ${a[@]+...} form: bash 3.2 (Darwin) rejects an empty array under set -u.
run pytest pytest -q --junitxml="$OUT/logs/pytest_junit.xml" ${SUITE_COVERAGE[@]+"${SUITE_COVERAGE[@]}"}
run pytest_collect pytest --collect-only -q
suite_base_collection
run compileall python3 -m compileall -q src tests tools scripts
find "$ROOT" -path "$ROOT/.venv" -prune -o -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$ROOT" -path "$ROOT/.venv" -prune -o -type f -name '*.pyc' -exec rm -f {} +
run adr_validation python3 tools/assurance/validate_adrs.py
run projection_manifests python3 tools/assurance/validate_projection_manifests.py config/projections/facts-v8.yaml
run harvest_coverage python3 tools/assurance/validate_harvest_coverage.py
# Product contract (ADR-094): the topology and its derived ProductManifest are
# checked against the bound Quantum-L9/.github semantics when a checkout of it
# is supplied (CI pins one). Global law is read from that checkout, never
# copied into this repository; the manifest check renders, compares, writes nothing.
# The topology check also names this release, so a release below a claimed
# kind exception's floor (l9.contract/product-release@1) fails here. Publication
# mode never skips the product contract: an unbound authority fails closed.
if [[ -n "${L9_SEMANTIC_AUTHORITY_ROOT:-}" ]]; then
  RELEASE_VERSION="$(python3 -c 'from l9_graphite_memory.version import PACKAGE_VERSION; print(PACKAGE_VERSION)')"
  run product_topology python3 tools/assurance/validate_product_topology.py --authority-root "$L9_SEMANTIC_AUTHORITY_ROOT" --release-version "$RELEASE_VERSION"
  run product_manifest python3 tools/assurance/generate_product_manifest.py --authority-root "$L9_SEMANTIC_AUTHORITY_ROOT" --check
elif [[ "$ARTIFACT_MODE" == "publication" ]]; then
  fail "publication mode requires L9_SEMANTIC_AUTHORITY_ROOT: the product contract is never skipped for a published release"
else
  printf '== product_contract ==\nSKIP: L9_SEMANTIC_AUTHORITY_ROOT not set; topology and ProductManifest not checked against global law\n'
fi
run layer_boundaries python3 tools/assurance/check_layer_boundaries.py
run recursive_alignment python3 tools/assurance/check_recursive_alignment.py
run bypass_check python3 tools/assurance/check_memory_write_bypass.py
run config_drift python3 tools/assurance/check_config_drift.py
run wiring_audit python3 tools/assurance/audit_package_wiring.py
run source_quality python3 tools/assurance/check_source_quality.py
run committed_secrets python3 tools/assurance/check_secrets.py
run local_benchmark python3 tools/assurance/benchmark_local.py --iterations 40
run preflight bash scripts/preflight.sh
for hook in hooks/*.sh scripts/*.sh; do bash -n "$hook"; done
printf 'All shell files parse.\n' > "$OUT/logs/shell_syntax.txt"

# --- Release artifact set ------------------------------------------------------
if [[ "$ARTIFACT_MODE" == "self-contained" ]]; then
  # Build the wheel and sdist once, through the repository's single release
  # build recipe (the one publish.yml and release-container.yml use), with the
  # locked `build` package (dev extra) into the untracked evidence workspace.
  # uv-managed environments do not ship pip by default (ADR-069).
  run wheel_build env PYTHON=python3 bash scripts/build_release_artifacts.sh "$ART"
  rm -rf "$ROOT/build/lib" "$ROOT/build/bdist".*
  find "$ROOT/src" -maxdepth 1 -type d -name "*.egg-info" -exec rm -rf {} +
fi
WHEEL="$(find "$ART" -maxdepth 1 -name 'l9_graphite_memory-*.whl' -print -quit)"
[[ -n "$WHEEL" ]] || fail "no release wheel in $ART"
(cd "$ART" && LC_ALL=C sha256sum -- *) > "$OUT/SHA256SUMS"
{
  printf 'artifact mode: %s\n' "$ARTIFACT_MODE"
  printf 'artifact directory: %s\n' "$ART"
  cat "$OUT/SHA256SUMS"
} > "$OUT/logs/release_artifacts.txt"
printf '== release_artifacts ==\n'; cat "$OUT/logs/release_artifacts.txt"

# The wheel installed for smoke and consumer proof is the exact file from the
# selected artifact set; record its digest and prove it is in the set.
SITE="$TMP_ROOT/wheel-site"
RUN_DIR="$TMP_ROOT/installed-run"
mkdir -p "$SITE" "$RUN_DIR"
install_wheel() {
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python python3 --target "$SITE" --reinstall --no-deps "$WHEEL"
  else
    python3 -m pip install --target "$SITE" --force-reinstall --no-deps "$WHEEL"
  fi
}
install_wheel >"$OUT/logs/wheel_install.txt" 2>&1
WHEEL_DIGEST="$(sha256sum -- "$WHEEL" | cut -d' ' -f1)"
if grep -q "^$WHEEL_DIGEST  $(basename -- "$WHEEL")\$" "$OUT/SHA256SUMS"; then
  printf 'installed wheel: %s\ninstalled wheel sha256: %s\ninstalled wheel digest matches validated artifact set\n' \
    "$(basename -- "$WHEEL")" "$WHEEL_DIGEST" > "$OUT/logs/installed_wheel_digest.txt"
else
  fail "installed wheel digest is not in the validated artifact set"
fi
printf '== installed_wheel_digest ==\n'; cat "$OUT/logs/installed_wheel_digest.txt"
TMP_DATA="$TMP_ROOT/installed-smoke"
(
  cd "$RUN_DIR"
  PYTHONPATH="$SITE" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" \
    python3 -m l9_graphite_memory resolve --group-id l9-graphiti-memory >"$OUT/logs/installed_resolve.txt"
  PYTHONPATH="$SITE" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" \
    python3 -m l9_graphite_memory health >"$OUT/logs/installed_health.txt"
  PYTHONPATH="$SITE" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" \
    python3 - <<'PYSMOKE' >"$OUT/logs/installed_mcp.txt"
import sys
from importlib.metadata import distribution
from importlib.resources import files
from l9_graphite_memory.integrations import GateMemoryBridge
from l9_graphite_memory.mcp_tools import tool_definitions
names={item['name'] for item in tool_definitions()}
assert {'memory.ingest','memory.delete','memory.distill','memory.synthesize_procedures','write'} <= names
assert files('l9_graphite_memory').joinpath('resources/group_registry.yaml').is_file()
assert files('l9_graphite_memory').joinpath('resources/projections/schema.json').is_file()
assert GateMemoryBridge.__name__ == 'GateMemoryBridge'
eps={ep.name for ep in distribution('l9-graphite-memory').entry_points}
assert {'l9-memory','l9-memory-server','l9-memory-worker'} <= eps
sys.stdout.write(f'{len(names)} tools loaded; entrypoints, constellation bridge, and resources present\n')
PYSMOKE
  PYTHONPATH="$SITE" HOME="$TMP_DATA/home" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" \
    python3 -m l9_graphite_memory.cli client cursor install --dry-run >"$OUT/logs/installed_cursor_client.txt"
  PYTHONPATH="$SITE" HOME="$TMP_DATA/home" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" \
    python3 -m l9_graphite_memory.cli client cursor install --transport stdio --path "$TMP_DATA/home/.cursor/mcp.json" >>"$OUT/logs/installed_cursor_client.txt"
  PYTHONPATH="$SITE" HOME="$TMP_DATA/home" L9_MEMORY_DATA_DIR="$TMP_DATA/data" L9_MEMORY_STATE_DIR="$TMP_DATA/state" L9_MEMORY_PROJECTION_BACKEND=none \
    python3 -m l9_graphite_memory.cli client cursor verify --transport stdio --timeout 60 >"$OUT/logs/installed_cursor_probe.txt"
)

# --- Candidate integrity after substantive validation -------------------------
find "$ROOT" -path "$ROOT/.venv" -prune -o -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$ROOT" -path "$ROOT/.venv" -prune -o -type f -name '*.pyc' -exec rm -f {} +
rm -rf "$ROOT/.pytest_cache"
candidate_integrity post
run validation_evidence python3 tools/assurance/generate_validation_evidence.py --evidence-dir "$OUT"
DIGEST_AFTER="$(candidate_digest)"
printf 'candidate digest after:  %s\n' "$DIGEST_AFTER" | tee -a "$OUT/logs/candidate_digest.txt"
if [[ "$DIGEST_BEFORE" != "$DIGEST_AFTER" ]]; then
  fail "tracked candidate bytes changed during validation ($DIGEST_BEFORE -> $DIGEST_AFTER)"
fi
printf 'Release validation complete (%s artifacts). Evidence: %s\n' "$ARTIFACT_MODE" "$OUT"
