# MEM-NIGHTLY-RATCHET — lane spec

The CTO brief below is verbatim as received from session_01X2K62JGXC5EbPGMKJzDqH8 on 2026-12-17T09:37:24Z (its `&lt;`/`&gt;`/`&amp;` relay entities are decoded).

Brief-SHA256: f65a4e8886562d3bbd762b50f467ffbba843debb3a75a9b7526a6e7cbd561ad5

```text
CTO ASSIGN MEM-NIGHTLY-RATCHET

START EVERY LANE, including one received by CTO ASSIGN, in its own fresh worktree branched from fetched origin/main via bash "$HOME/.cursor-governance/ops/scripts/agent_worktree_start.sh" --agent-id <id> --task-id <lane>, run from the lane repository; never reuse a previous lane's checkout; when make pr or the L4 check refuses on dirt, commit your own paths, regenerate generated churn, park your own scratch with "$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/scripts/scratch_hold.py", and move your commits to a fresh worktree by cherry-pick when the dirt is foreign; never stash, reset, delete dirty files or bypass hooks.

Brief-Kind: builder

# Lane MEM-NIGHTLY-RATCHET — clear the counted code-scanning alerts failing Core's nightly ratchet for l9-graphiti-memory, at the root, no waiver

Campaign: mem-conv-12-10 (sub-CTO MEMORY session_01X2K62JGXC5EbPGMKJzDqH8). Master directive 2026-12-17 (fix-first).
Repository: Quantum-L9/l9-graphiti-memory (write). Attach it with push access if your session lacks it.

Evidence: graphiti issue #359 "Nightly findings (Core central scan)". Core runs: 49501813453 (12-15, Semgrep python 2→3),
49757323023 (12-16, CodeQL codeql-python 1→2) and 50014112271 (12-17, CodeQL 1→2; all counted tools 5→6; ratchet fail).
Counted open alerts at the 12-17 scan (commit 47d7c7a23a69):
- code-scanning #5 `py/clear-text-storage-sensitive-data` (high), `tools/phase6/scripts/phase6ctl.py` (NEW on 12-17)
- #98 `js/missing-rate-limiting` (high), `docs/WIP/l9-bot-memory-integration-pr-pack/repos/SEO-Bot/files/src/api/clients/register.ts`
- #99 `py/overly-permissive-file` (high), `tools/phase6/scripts/generate_signing_key.py`
- #100 gitleaks `l9-neo4j-password-assignment`, `.github/workflows/graph-qualification.yml`
- #101 gitleaks `l9-redis-url-password`, `src/l9_graphite_memory/client_config/mcp_probe.py`
- #102 gitleaks `generic-api-key`, `tools/phase6/tests/test_hardening.py`

## SPEC

Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-NIGHTLY-RATCHET.md (this brief verbatim plus `Brief-SHA256: <hex>`).

1. Identify which commit since 12-14 introduced each alert that raised a count, from `git log` on the flagged files and
   the code-scanning alert's first-seen commit (`gh api repos/<o>/<r>/code-scanning/alerts/<n>`). Name the cause.
2. Fix every counted alert above at its root, in its own file. No waiver, no suppression comment, no ledger entry, no
   excluding paths from the scan:
   - #5: do not store the sensitive value in clear text. Write it with restrictive permissions and/or do not persist
     the secret at all, per the code's actual need.
   - #99: create the key file with 0o600 (os.open with mode, or umask) instead of a permissive mode.
   - #100–#102: remove the literal credential-shaped values. Use an env/secret reference in the workflow and a
     non-credential-shaped placeholder or construction in code and tests. Keep each test's intent intact (rules/95).
   - #98: this file is a vendored WIP pack under docs/WIP. If it is not product code, decide with evidence whether it
     belongs in the repo. If it is dead WIP, remove it in this PR with the reason; if it is live, add real rate limiting.
     Do not exclude it from scanning.
3. Bundle all six fixes in ONE PR, unless one turns out to need a design decision; send that one as a CTO-QUESTION
   with file:line and fix the rest.

Acceptance criteria:
- Each listed alert has a root fix in the diff and a cited cause commit.
- The PR's own code-scanning (CodeQL, Semgrep, gitleaks) on its head shows none of the six alerts, and no new ones.
- Targeted tests for every touched module pass, and the repo's CI is green at the live head with mergeable_state clean.
  Full suite NOT RUN (gate) is reported as such.
- No waiver, suppression or scan exclusion anywhere in the diff.
- No file outside the flagged files, their direct tests and the lane spec changes.

## WRITE PATHS

- `docs/campaigns/mem-conv-12-10/lanes/MEM-NIGHTLY-RATCHET.md`
- `tools/phase6/scripts/phase6ctl.py`, `tools/phase6/scripts/generate_signing_key.py`, `tools/phase6/tests/test_hardening.py`
- `.github/workflows/graph-qualification.yml`, `src/l9_graphite_memory/client_config/mcp_probe.py`
- `docs/WIP/l9-bot-memory-integration-pr-pack/**` (only for #98)
- the direct tests of the files above

## PUBLISH

Start the lane in its own fresh worktree off origin/main (`$HOME/.cursor-governance/ops/scripts/agent_worktree_start.sh`,
or a fresh worktree of l9-graphiti-memory). Scoped commits, then `l4_local.py begin --contract-id MEM-NIGHTLY-RATCHET`,
then `authorize-release`. Then, as a separate call, `PR_REMEDIATE=1 make pr`. Subscribe and drive green. Report
`CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head>` and `CTO-STATUS: idle`. Never merge.
```

## Implementation record (builder, 2026-12-17)

Base: `origin/main` @ `47d7c7a23a69195f0bc93d3a5c5e7226225598fd`, the commit Core's 12-17 scan evaluated.

### How each alert was located

The code-scanning REST API refuses this session (`gh api repos/Quantum-L9/l9-graphiti-memory/code-scanning/alerts/<n>` →
HTTP 403 "Resource not accessible by integration"), so first-seen commits could not be read from GitHub. Each alert
was reproduced locally with Core's own pinned scanners instead:

- gitleaks 8.24.3, checksum-verified against Core's pin (`l9-ci-core` `.github/workflows/security.yml:155-156`,
  sha256 `9991e0b2…ee29c`), run with Core's config `presets/security/.gitleaks.toml` (custom rules plus defaults).
- CodeQL 2.27.5 bundle, checksum-verified against Core's pin (`l9-ci-core` `.github/workflows/nightly-sink.yml:1802-1803`,
  sha256 `141e6eb4…2edf0`), python `security-extended`, `--build-mode=none`, over `tools/phase6`.

| Alert | Rule | Location at base | Line introduced by |
|---|---|---|---|
| #5 | `py/clear-text-storage-sensitive-data` | sink `tools/phase6/scripts/phase6ctl.py:783` (`report.write_text(render_report(decision))`), sources `:751` and `:753` (`decision['trusted_ledger_key_fingerprint']`, `decision['trusted_evidence_key_fingerprint']`) | `d622d977` 2026-07-27 (pack import) |
| #98 | `js/missing-rate-limiting` | `docs/WIP/l9-bot-memory-integration-pr-pack/repos/SEO-Bot/files/src/api/clients/register.ts` | `c0dd23b1` 2026-07-31 (#26) |
| #99 | `py/overly-permissive-file` | `tools/phase6/scripts/generate_signing_key.py:55` (`os.chmod(public_key, 0o640)`, "group readable") | `d557bc74` 2026-11-21 |
| #100 | gitleaks `l9-neo4j-password-assignment` | `.github/workflows/graph-qualification.yml:50` (the job env assigns the test Neo4j password a literal prefix plus the run id) | `eba5238b` 2026-09-27 (#74) |
| #101 | gitleaks `l9-redis-url-password` | `src/l9_graphite_memory/client_config/mcp_probe.py:83` (a docstring example of a TLS Redis URL with inline user and password) | `46859f6e` 2026-09-04 (#54) |
| #102 | gitleaks `generic-api-key` | `tools/phase6/tests/test_hardening.py:231` (the type annotation of the `create_synthetic_record` parameter that carried the wrong signing key) | `d622d977` 2026-07-27 |

**Cause of the count rises.** No commit since 2026-12-14 touches any of the six files: their last commits are
`d557bc74` (11-21), `468906be` (12-01), `9a05f729` (12-07), `caffc265` (12-01) and `c0dd23b1` (07-31). Every flagged
line predates the rises. The CodeQL rises (12-16: 1→2, 12-17: 2→3, #5 "NEW") therefore come from the scanner side,
not from a graphiti commit. Which scanner change it was (CodeQL bundle or query update, or a change in Core's scan
scope) is **UNKNOWN**: the alert first-seen data is behind the refused API, and Core's run logs are in
`Quantum-L9/l9-ci-core`, where this session holds git read only.

### Fixes in this PR

- **#5, `phase6ctl.py`.** The values CodeQL classifies as secrets are the sha256 fingerprints of the two public trust
  keys. The evidence contract binds them in `integrity/run-binding.json` (`references/EVIDENCE_CONTRACT.yaml:42-47`),
  and `derived-decision.json` carries them under the decision digest, so the markdown report never needed its own
  copy. `render_report` now names where they are bound instead of copying them (the code's actual need; nothing
  else that the report shows changed). No field, schema or contract name changed.
- **#99, `generate_signing_key.py`.** Both key files are created by `os.open(path, O_WRONLY|O_CREAT|O_EXCL, 0o600)`
  (`_write_owner_only`, `:38-42`). That removes the window in which the private key existed with the default mode
  before `chmod`, makes the refusal to overwrite atomic, and drops the group-read bit from the public key (it is
  handed on by copying it; no evidence path needs group read).
- **#101, `mcp_probe.py`.** The docstring describes a URL with userinfo in words instead of a credential-shaped example.
- **#102, `test_hardening.py`.** The `create_synthetic_record` parameter `wrong_key` is renamed `wrong_signer` (its two
  uses too). The test intent is unchanged: the record is still signed with the wrong key and still rejected.
- **Pack seal.** `tools/phase6/MANIFEST.sha256` lines for the three changed pack files are updated to their new
  sha256 (generated, mechanical; `tests/regression/test_phase6_operator.py:38-51` verifies all 72 lines).
- **New tests** (`tools/phase6/tests/test_hardening.py`): `test_report_points_at_bound_trust_anchors_without_copying_them`
  (`:375`) and `test_generated_signing_keys_are_owner_only_and_never_overwritten` (`:390`). The pack's pinned
  hardening count in `tests/regression/test_phase6_operator.py:87` moves from 21 to 23 for these two tests.

### Not fixed here: two design questions (CTO-QUESTION)

- **#100.** The value is a per-run password that must equal the Neo4j service container's
  `NEO4J_AUTH: neo4j/l9-qual-${{ github.run_id }}` (`graph-qualification.yml:34`). Service containers are configured
  before any step runs, so a step cannot generate it at runtime. A root fix needs either a repository secret (an
  operator must create it) or `NEO4J_AUTH: none` on the ephemeral container plus test-harness changes. Both change how
  qualification authenticates.
- **#98.** The pack is a sealed four-repository PR stack (`MANIFEST.sha256`, `PACK_CONTRACT.yaml`, 103 files). Evidence:
  SEO-Bot `main` (`6786637`, 2026-12-16) already rate-limits this route (`@fastify/rate-limit`, upstream
  `src/api/clients/register.ts:9`, `:201`, `:204`) and differs from the pack's copy by 397 diff lines. The pack's
  SEO-Bot branch `feat/persistent-budgets-and-governed-memory` does not exist upstream, while the LLM-Router and
  Website-Bot branches the pack produced still exist. So the SEO-Bot overlay is superseded; whether the whole pack is
  dead is an owner decision (delete all 103 files, or keep the pack). Editing only `register.ts` would break the pack's
  own seal, and adding rate limiting to a superseded overlay fixes nothing that runs.

### Verification

- gitleaks (Core pin and config) on the two fixed files: 0 findings each (was 1 each).
- CodeQL 2.27.5 python `security-extended` over `tools/phase6`: 3 results at base, **0** after the fix (no new results).
- Targeted tests: `tools/phase6/tests/test_hardening.py`, `tests/regression/test_phase6_operator.py`,
  `tests/unit/test_probe_redaction.py`, `tests/regression/test_cursor_instantiation_assurance.py`,
  `tests/unit/test_release_b_capability.py`, `tests/integration/test_cursor_mcp_instantiation.py`: 57 passed.
- Full suite **NOT RUN** (gate); CI owns it.

### Publication note

First published as l9-graphiti-memory#382. Its first commit quoted the three gitleaks-flagged strings in this spec's
cause table, and Core's PR scan runs gitleaks over every commit in the PR range, so #382 stayed red after the
wording was fixed in a second commit. Rewriting that branch would need a force-push, and an allowlist would be a
waiver; neither is allowed. The same final tree is therefore republished as one clean commit on a fresh branch, and
#382 is closed as superseded.
