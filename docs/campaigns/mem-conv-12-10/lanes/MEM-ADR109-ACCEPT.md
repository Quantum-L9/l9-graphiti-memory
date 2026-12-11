# Lane MEM-ADR109-ACCEPT — record ADR-109 as Accepted (Option A)

Brief-SHA256: 8ef1e65298a835ecfe82414321b5ba5fdbd4b3571d1c02ade4c5d63e1caec2f1 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-ADR109-ACCEPT

Brief-Kind: builder

# Lane MEM-ADR109-ACCEPT — record ADR-109 as Accepted (Option A) in Quantum-L9/l9-graphiti-memory (docs only)

Campaign: mem-conv-12-10 (Memory CTO session_017xwbxyRm7uuFfw6QH4pHnW; master CTO session_017xwbxwDPvH4MJLZ28guzpY).
Authority: the Memory owner's acceptance (master CTO answer M-ANS-MEM-27, 2026-12-11), consistent with the operator ruling relayed there, verbatim: "change to law? the one that said memory is OFF? yeah that was temporary and needs to be updated now that it's ON - in every place where it says off, don't use it, disabled should be on use it enabled. you didn't instruct agents to enable memory components and use them at all - but you should - that's why we built it".

## SPEC
1. docs/adr/ADR-109-hook-continuation-supersession.md: L9_META `status: proposed` → `status: accepted`, bump `version` per the repo's convention and `updated: 2026-12-11`; the "## Status" section: "Accepted (2026-12-11) by the Memory owner: Option A — hook- and relay-written continuations append without `supersedes`; supersession stays with MAINTAIN; consumers select the newest continuation per repository and task signature." Keep all other text unchanged (accepted-ADR immutability applies from now on).
2. docs/adr/README.md: the index row at :135 status → "Accepted (2026-12-11)"; add a decision-log row dated 2026-12-11 for ADR-109 in the existing table style.
3. Note in the decision-log row (one clause): the number was also used by a store-repair ADR (a0806c1, 2026-11-22) that 29a6c86 folded into ADR-039/ADR-072 amendments and removed; ADR-109 is now unique on main. No file rename.
4. Lane spec file committed in the PR: docs/campaigns/mem-conv-12-10/lanes/MEM-ADR109-ACCEPT.md (this brief verbatim + Brief-SHA256). Name that path in your ready-to-merge line (M-NOT-ALL-VERDICT: the master's verdict cites the lane spec path).
Validate with the repo's ADR/doc validators and targeted tests that read docs/adr (grep tests for ADR-109 / README index checks); report each command.

## WRITE PATHS
docs/adr/ADR-109-hook-continuation-supersession.md, docs/adr/README.md, docs/campaigns/mem-conv-12-10/lanes/MEM-ADR109-ACCEPT.md.

## PUBLISH
Fresh worktree off origin/main (agent_worktree_start.sh). Scoped commits, `l4_local.py begin --contract-id MEM-ADR109-ACCEPT`, `authorize-release`, then as a separate call `PR_REMEDIATE=0 make pr`. Drive green. Report `CTO-STATUS: ready-to-merge Quantum-L9/l9-graphiti-memory#<n> <head> lane-spec docs/campaigns/mem-conv-12-10/lanes/MEM-ADR109-ACCEPT.md`, then `CTO-STATUS: idle`. Never merge.
<!-- brief:end -->
