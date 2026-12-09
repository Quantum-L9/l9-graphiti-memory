# MEM-AUDREG-M: register the campaign auditor in l9-graphiti-memory's cto-grants.json

Why: the AUD-PATCH-ROUTE gate (CG#1647, merged) reads `docs/campaigns/<campaign>/cto-grants.json` at the workspace repo's origin/main. Our auditor's commits on memory#300 can't be merged by the builder until that file exists in **l9-graphiti-memory**. The CG-side file, CG#1649, covers Cursor-Governance only.

## WORK
1. In a fresh worktree of Quantum-L9/l9-graphiti-memory from origin/main, create `docs/campaigns/memory-12-07-26/cto-grants.json` with exactly this content (2-space indent, trailing newline):
   ```json
   {
     "schema": "l9.cto-grants/v1",
     "campaign": "memory-12-07-26",
     "grants": [],
     "auditors": [
       {
         "session": "session_01X2K62LFid7HrJuGSVuE9FQ",
         "cto_session": "session_01X2K62JwcApdtpWG9MUL29H",
         "author": "Claude <noreply@anthropic.com>",
         "brief_sha256": "cc81ac2755012434c1b391fffc956b31753aa0d126c056718359cbc85ece809c"
       }
     ]
   }
   ```
2. Check the author with `git log -1 --format='%an <%ae>' aec9d1b680be38cbd40d3a6f307869f9b82c108b`. That is the auditor's commit on memory#300, so fetch pull/300/head first. If the observed author differs, use the observed value and say so in the PR body.
3. Validate the file with `$HOME/.cursor-governance/ops/scripts/validate_cto_grants.py`, running it against this file, and show the output in the PR body.
4. Commit this lane text as `docs/campaigns/memory-12-07-26/lanes/MEM-AUDREG-M.md`.

## WRITE PATHS
- the two files above, and nothing else

## PUBLISH
1. Make a scoped commit.
2. Run begin, then authorize-release (separate calls).
3. Run `PR_REMEDIATE=0 make pr` (or `make -C "$GOV" pr WS="$PWD"`). Base: main.
4. Repair CI at the root.
5. Write `CTO-STATUS: ready-to-merge <pr> <head>`. Never merge.
