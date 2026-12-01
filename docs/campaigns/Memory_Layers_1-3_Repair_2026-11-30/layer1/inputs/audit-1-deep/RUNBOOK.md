# Audit execution and verification handoff

This archive contains source-level audit work and unexecuted proposed regression probes, not an implemented fix.

## Prerequisites
Use a separate disposable checkout at `16491abad7e52f7d84f5a97c56101c314750d7cc` and a disposable PostgreSQL database. Never point tests at production. The database test helper creates persistent test schemas. Use a libpq keyword/value DSN matching the inspected helper's concatenation convention; URI DSNs need separate helper validation. Do not copy secrets into reports.

## Commands (not executed by this audit)

```bash
git clone https://github.com/Quantum-L9/l9-graphiti-memory.git
cd l9-graphiti-memory
git checkout --detach 16491abad7e52f7d84f5a97c56101c314750d7cc
uv sync --frozen --extra dev --extra server --extra postgres
# Set AUDIT_BUNDLE to the extracted archive directory.
uv run python "$AUDIT_BUNDLE/tools/resolve_evidence.py" . > "$AUDIT_BUNDLE/evidence/resolved_lines.json"
# Set L9_MEMORY_TEST_POSTGRES_DSN securely to the disposable DB.
# Confirm PostgreSQL cases do not skip; capture stdout/stderr and exit status.
uv run pytest -q tests/conformance tests/integration/test_idempotency_race_and_drift.py tests/integration/test_immediate_canonical_ingestion.py
PYTHONPATH="src:.:${PYTHONPATH:-}" uv run pytest -q "$AUDIT_BUNDLE/tests/test_layer1_audit_regressions.py" --import-mode=importlib
```

The five audit regressions assert intended corrected behavior. They are expected to expose current defects; do not relabel expected failures as a passing qualification. Preserve the original failing run before modifying source under separate authority.

## Proof still required

- Read complete MemoryService and PostgreSQL implementations; inventory all applicable nested instructions and accepted privacy/authorization/storage ADRs.
- Trace get/search plus every canonical lifecycle and maintenance mutation; establish trust boundary before alleging direct-store bypass.
- Build PostgreSQL-only runtime with optional dependencies physically absent. Prove write -> separate connection read -> service restart -> read.
- Demonstrate unauthorized reads/writes and cross-tenant/cross-namespace attempts fail, while authorized ones succeed.
- Inject commit failure, rollback, timeout after commit, concurrent same-key calls, and schema upgrades from supported historical versions.
- Execute eight isolation scenarios from foundation_isolation.yaml, distinguishing startup, canonical operations and aggregate readiness.
- Record actual server/runtime versions, immutable source, commands, timestamps, exit codes, logs, SQL counts and persistence receipts; redact credentials.

## Archive integrity

SHA256SUMS covers all archive payload files other than itself. It does not authenticate the author. JSON-formatted source index entries include pinned Git blob hashes where available; resolver verifies them before computing line ranges.
