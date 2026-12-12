# MEM-HOOK-QUAL-348

Campaign: mem-conv-12-10. Builder: claude-code. Base: origin/main @ `13973625`.

<!-- brief:start -->
CTO ASSIGN MEM-HOOK-QUAL-348 (master M-ASN-MEM-263 (2)). Evidence only, against hosted 3.4.8: no code, release or
deploy. Source plan: Quantum-L9/Cursor-Governance docs/campaigns/memory-12-07-26/memory-hook-write-qualification-plan.md.
Read-only add_repo is pre-authorized. For each row S1–S8 and P1–P7, collect whatever evidence 3.4.8 can already
give, using:
- your own connector tools (agent lane);
- the hosted health/readyz;
- REST reads of the CG and Memory code and CI;
- the relay queue on disk in your worktrees (`.l9/memory/relay/`, as in the lifecycle witness #342).
Mark each row PASS, GAP or UNKNOWN, with the exact evidence (receipt ids, file:line, run ids). Do NOT call
hook-principal tools you don't hold, and never paste credentials. A row needing the hook principal or C1 access is
UNKNOWN with that reason; a row the code shows will fail on 3.4.8 is GAP with file:line. Publish
docs/campaigns/mem-conv-12-10/evidence/HOOK-QUAL-348-<UTC>.md (docs-only) from a fresh worktree off origin/main with
`PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-HOOK-QUAL-348.md. Report
`ready-to-merge #<n> <head>`. If your CHANGELOG lane is still open, finish or report it first.
<!-- brief:end -->

## Lane decisions (builder)

- Bound revisions: hosted 3.4.8 (`/healthz`, `/readyz`), Memory tag `v3.4.8` = `493cd290`, Cursor-Governance
  `origin/main` = `b993c97e`. The CG tests ran in the SSOT clone at `b0e57840` after proving the evidence paths
  byte-identical to `b993c97e`; the clone was not switched.
- A row whose plan wording the law has since replaced (S4, P4 by CANONICAL_LAW §8.22 item 3) is GAP against the
  plan as written, with the replacement recorded; this lane does not amend the plan.
- S5 and P5 split into a code half (PASS) and a live half (UNKNOWN, hook principal not held); the row verdict is
  UNKNOWN.
- Two read-only helper subagents gathered first-pass evidence (audit-helpers ruling); every decisive citation was
  re-read in this session, and the evidence file says which.
- Output: `docs/campaigns/mem-conv-12-10/evidence/HOOK-QUAL-348-20261212T0550Z.md`. No other file changes.
