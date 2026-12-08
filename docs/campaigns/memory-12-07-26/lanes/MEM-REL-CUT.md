# MEM-REL-CUT — lane spec (campaign memory-12-07-26)

Recorded verbatim from the CTO ASSIGN to pool slot P2, received 2026-12-08.

CTO ASSIGN MEM-REL-CUT

Brief-Kind: builder

# CTO ASSIGN MEM-REL-CUT to pool slot P2 (MEM-CAMPAIGN) — l9-graphite-memory 3.4.6 version carriers

Authority:
- MEM17 (release prep, relayed by the master).
- MEM18 / MEM22: the operator's own line, typed in THIS session at 2026-12-08T03:51:46Z: "APPROVED: 3.4.6 version carriers in l9-graphiti-memory Dockerfile and .l9/deployment.yaml, exactly the four lines named". It covers exactly four protected lines (P1–P4 below) and nothing else in those two files. The GRAPH-off pin (MEM11) is NOT included.

Source of truth: `docs/campaigns/memory-12-07-26/release-3.4.6/CARRIER_EDITS.md` on main (from your #289). Re-grep `3.4.5` at the fresh main head; if anything new has appeared since #289, list it in the PR before changing it.

## WORK
1. Fetch main fresh. Apply exactly the edits in CARRIER_EDITS.md:
   - Protected (approved): P1 `Dockerfile:9`, P2 `Dockerfile:62`, P3 `.l9/deployment.yaml:8`, P4 `.l9/deployment.yaml:258` (`refs/tags/v3.4.5` → `refs/tags/v3.4.6`). No other line in either file.
   - Unprotected: U1–U18 as listed. That includes `uv.lock`'s own package entry (edit only that version line, do not re-lock), `tests/regression/test_remaining_proof_classification.py:67` (the section key only), and a new `3.4.6` paragraph in `CHANGE_SUMMARY.md` above the 3.4.5 one, summarizing `release-3.4.6/RELEASE_NOTES.md`.
   - Refresh RELEASE_NOTES.md from a fresh `git log v3.4.5..origin/main`, so it includes #290 (ADR-110) and anything else merged.
2. Do NOT create the admission receipt in this PR. The receipt names the admitted commit, which is this PR's merge commit, so it follows in lane MEM-REL-RECEIPT after this merges (the e278403 → 12725fe pattern).
3. Verify locally:
   - the carrier tests (`tests/deployment/carrier/test_deployment_profile.py` and anything that pins PACKAGE_VERSION);
   - `tests/regression/test_remaining_proof_classification.py`;
   - `scripts/preflight.sh` if it runs offline;
   - `scripts/build_release_artifacts.sh` twice, recording whether the two builds are byte-identical.
   Report the results in the PR body. These digests are NOT the admitted ones.
4. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-REL-CUT.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-CUT.md`
- `Dockerfile` (lines P1, P2 only)
- `.l9/deployment.yaml` (lines P3, P4 only)
- `pyproject.toml`
- `src/l9_graphite_memory/version.py`
- `uv.lock` (the l9-graphite-memory version line only)
- `scripts/preflight.sh`
- `tools/assurance/generate_validation_evidence.py`
- `tools/assurance/memory_five_actor_proof.py`
- `release-work/remaining-proof-classification.json`
- `docs/REMAINING_PRODUCTION_PROOF.md`
- `tests/regression/test_remaining_proof_classification.py` (section key only)
- `CHANGE_SUMMARY.md`
- `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md`

## NON-GOALS
- No tag, no Release or Release-dispatch run, no deploy, no C1 action. No GRAPH_BACKEND change. No receipt. Never a secret value. Never an invented digest.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-REL-CUT.md`
- The diff to Dockerfile and .l9/deployment.yaml is exactly the four approved lines, and every other changed line matches an entry in CARRIER_EDITS.md or a newly found carrier listed in the PR body.
- PACKAGE_VERSION, pyproject and allowed_source_refs all read 3.4.6, and the carrier and regression tests pass, shown in the PR body.
- RELEASE_NOTES.md covers every PR in v3.4.5..main at the cut, including #290.
- The double build is reported as byte-identical or not, with no digest presented as admitted. The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus MEM11–MEM22. MEM18/MEM22 is quoted above.
