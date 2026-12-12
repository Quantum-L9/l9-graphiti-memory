# Lane MEM-ORG-NS-FIXES — three Codex P2 findings on the ADR-111 code

Brief-SHA256: 09cf0bb3f9599de738b0166f77d887fc1759c37b85dbbd9f55895d1ee6daee31 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-ORG-NS-FIXES. Three Codex P2 findings on code #332 put on main, surfaced in #339's threads (comments 4896316571, 4896316575, 4896316578; read them via REST). All three are real on main and are yours to fix.
1. Remote selectors: `RemoteMemoryClient.search()`/`hydrate()` serialize through `_read_selector_arguments()`, which drops `repository` and `prefer_repository`. Search then raises CONTRACT_MISMATCH (v4 expected), and hydrate silently ignores the filter. Forward both fields. Test: remote search and hydrate with repository and prefer_repository reach the server.
2. tools/migrate_org_namespace.py (~:130): copying a `corrects:<id>` tag while dropping references makes `validate_correction()` raise AdmissionError mid-`--apply`, which aborts the run. Handle it consistently with the deliberate cross-namespace reference omission: drop the corrects tag, or skip the record and report it, then record which you chose in ADR-111's migration note. Test: dry-run and apply over a correction record complete with a report.
3. cli.py (~:1663): local `cmd_write()` and `cmd_close()` ignore `--repository`, so Provenance and CloseRequest are built without it. Pass it through; omission stays allowed for the operator path. Test: a local write and a local close with `--repository` stamp it.
Work in a fresh worktree off origin/main and publish with `PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS-FIXES.md. No version change.
If the overlap gate names #338 (yours) on ADR-111, commit the note into #338 instead.
Report `ready-to-merge #<n> <head>`. The auditor will audit it after the transfer.
<!-- brief:end -->

## Lane decisions (builder)

- **Finding 1:** `_read_selector_arguments` forwards `repository` and
  `prefer_repository` when they are set. When they are unset, they are not
  sent, so older requests keep their canonicalization.
- **Finding 2:** the copy drops `corrects:` tags, consistent with dropping
  `references`. It records the corrected ids in
  `metadata.migrated_from.corrects` and reports `corrections_unlinked` in both
  dry run and apply. Any `L9MemoryError` on one record's admission is counted
  (`errors`, `first_error`) and the run continues, so `--apply` always reports.
  The choice is recorded in ADR-111's migration note.
- **Finding 3:** local `write` and `close` pass `--repository` through
  `_local_repository`. Omitting it stays allowed (`None`); a malformed value
  is refused with the same owner/name message as the remote path.
- Tests: `tests/unit/test_org_namespace_fixes.py`. Each fails on `main` @
  `28e89954`.

## MEM-CONV-341 (CTO ASSIGN, operator directive MEM-PR-CONVERGENCE-2026-12-11)

Supersedes the Finding 2 decision above.

- **F03 (High), functional correction semantics:** the migration copies in
  dependency order and rebinds each correction in `quantum-l9` to its
  original's destination copy (`corrects:<copy id>` plus that copy in
  `references`), through `MemoryService.maintain_write`, reusing
  `services/corrections.py`. No cross-namespace reference, no store bypass, no
  re-key. Source provenance and `metadata.migrated_from` are kept. A
  correction whose original has no copy is `unresolved_dependency`. ADR-111
  allows same-namespace references (it forbids only cross-namespace
  supersession); ADR-006 does not constrain references.
- **F04 (Medium), exit code:** every record is classified (`migrated`,
  `already_migrated`, `excluded`, `refused`, `rejected`, `quarantined`,
  `unresolved_dependency`). Exit 0 only when complete, 2 when incomplete, 1 on
  a setup error. JSON, text and exit code agree; error details are
  type-plus-bounded-message.
- The defect-encoding test (both copies active, relationship removed) is
  removed with the old migration section of `test_org_namespace_fixes.py`.
  Closing tests: the MEM-CONV-341 section of
  `tests/unit/test_org_namespace_fixes.py` (kept in the PR footprint, ADR-0052);
  12 of its 15
  fail on the previous tool. The report keeps `to_copy`, `copied`, `skipped`
  and `totals["copied"]` as summaries derived from the dispositions, so
  `tests/unit/test_org_namespace.py` is unchanged.
