# MEM-C2 — lane spec (campaign memory-12-07-26)

Recorded verbatim from the CTO ASSIGN to pool slot P2, received 2026-12-08.

Brief-Kind: builder

# CTO ASSIGN MEM-C2 to pool slot P2 (MEM-CAMPAIGN) — ADR: who supersedes a hook-written continuation

The source is campaign corpus memory-creation.md W4.3, verified by the CTO at memory main 655e54c. Re-verify every citation.
- Supersession requires MAINTAIN on the namespace (`src/l9_graphite_memory/services/memory_service.py:159`, `:253-254`, `:484-510`).
- `HookPrincipalBinding` carries no `maintain_namespaces` (`src/l9_graphite_memory/authz/hook_principal.py:113-124`). So a hosted-hook `close` that names a predecessor capsule is refused, while the relay carrier (agent principal) may succeed.
- That is two divergent outcomes for one continuation chain. Cursor-Governance CANONICAL_LAW §8.12 item 6 requires one supersession chain. Read it at Quantum-L9/Cursor-Governance main and cite its lines.

Write an ADR with status **Proposed** (not Accepted; acceptance is the Memory owner's merge decision). It decides between:
- (A) Hooks append continuations without superseding, and consolidation (supersession) stays with the maintenance principal under ADR-075 (the nightly `maintain` run).
- (B) A non-MAINTAIN "supersession request" that admission resolves.

It must not propose widening any hook grant (MEM3/MEM9 boundary). For each option, state its effect on the §8.12 item 6 single-chain invariant, on the hosted and relay carriers, and on hydrate's choice of the newest capsule (cite the reader). Recommend one option, and list the code change it would need as follow-up work (not in this lane).

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-C2.md`
- `docs/adr/ADR-109-hook-continuation-supersession.md` (if ADR-109 is taken, use the next free number and say so in the PR)

## NON-GOALS
- No code, test, grant, envelope, profile or workflow change. Nothing in Cursor-Governance. No C1 action. Never a secret value.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-C2.md`
- The ADR has status Proposed and cites memory_service.py, hook_principal.py and CG CANONICAL_LAW §8.12 item 6 by file and line.
- The ADR evaluates options A and B against the single-chain invariant, both carriers, and newest-capsule selection by hydrate.
- The ADR recommends exactly one option and proposes no hook grant widening.
- The PR diff touches only the two WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
The operator-decision block in your launch brief still binds. New since launch: MEM7 A (hold all Neo4j credential movement), MEM8 (automatic Memory reads default-off; hook-lane writes unchanged), MEM9 A and MEM10 B.
