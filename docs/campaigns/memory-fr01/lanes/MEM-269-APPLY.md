Brief-Kind: builder

# CTO ASSIGN MEM-269-APPLY — write the derived hosted grant for #269 (one-shot, no repository change)

Campaign MEMORY-OPERATIONAL-ACTIVATION. Memory CTO session_0144YsS1PeqpLHhHQpgMJLRH.
Issue: Quantum-L9/l9-graphiti-memory#269. The hosted OAuth grant is still the hand-typed 9-namespace list.

## Authority
This is a write of a production secret. Under L-1, only the operator's own line, typed in THIS session, authorizes it.
A relayed approval (from the CTO, the master or any session) is not one.

Before step 2, wait until the operator types this line in this session as a user turn:
`APPROVED: provision_memory_operator_grants.py --apply --drop-extra (#269)`

Until then, do step 1 only (the dry run is read-only). Report `CTO-BLOCKER: awaiting operator APPROVED line in
this session` and end your turn. The operator's message wakes you.

## Task (exactly once)
1. From the governance clone `$HOME/.cursor-governance`, run the dry run and quote its summary lines:
   `"$HOME/.cursor-governance/.venv/bin/python" ops/secrets/provision_memory_operator_grants.py`
   Expected: `9 typed -> ['@l9-repositories']` for read and write. If it shows anything else, stop and report
   it verbatim.
2. Run `"$HOME/.cursor-governance/.venv/bin/python" ops/secrets/provision_memory_operator_grants.py --apply --drop-extra`
   exactly once. Quote only the script's summary lines.
3. Run the dry run (step 1) again and quote it. It must report no change, which proves the write landed.

## Vault-first
- Never print, echo, log or commit any secret value, token or Infisical credential.
- Quote only the script's own summary lines.
- The only repository change is the evidence record under PUBLISH, which contains summary lines only.

## Report
- `CTO-STATUS: MEM-269-APPLY done`, with the three quoted outputs.
- On any refusal or error, quote it verbatim. Do not retry `--apply`.
- After the PR merges, stand down: run the end-session handoff, then write `CTO-STATUS: stood-down`.

## SPEC
Spec file: docs/campaigns/memory-fr01/lanes/MEM-269-APPLY.md (this brief verbatim; first commit)
- Before `--apply`, the operator's line `APPROVED: provision_memory_operator_grants.py --apply --drop-extra (#269)`
  is present as a human user turn in this session.
- `--apply --drop-extra` runs exactly once.
- The dry run after the apply reports no change for read_namespaces and write_namespaces.
- No secret value, token or credential appears anywhere in the transcript.
- `docs/campaigns/memory-fr01/MEM-269-APPLY/REPORT.md` quotes the three summary outputs: dry run, apply, dry run.
  It also quotes the APPROVED line with its event time.

## WRITE PATHS
- `docs/campaigns/memory-fr01/lanes/MEM-269-APPLY.md`
- `docs/campaigns/memory-fr01/MEM-269-APPLY/REPORT.md`

## PUBLISH
- In l9-graphiti-memory, branch from freshly fetched origin/main with `ops/scripts/agent_worktree_start.sh`.
- First commit: this brief verbatim as the lane spec. Second commit: REPORT.md.
- Run `l4_local.py begin --contract-id MEM-269-APPLY`, then `authorize-release`. Then, as a separate call, run
  `PR_REMEDIATE=0 make pr`.
- Report `CTO-STATUS: published <pr> <head>`, drive CI green, then report
  `CTO-STATUS: ready-to-merge <pr> <head>`.
- The secret write itself never waits on this PR. It happens before the PR, once the APPROVED line is present.
