Brief-Kind: builder

# CTO ASSIGN MEM-I6 to pool slot P1 (MEM-ISSUES) — #269: authorization witnesses at the Memory service's realization

This lane comes from the master's directive, relaying operator input: "l9-graphiti-memory#269: fix at the Memory service authorization realization. Witnesses: legitimate operations succeed; cross-principal and cross-namespace operations DENIED. No principal switching, no direct Graphiti/Postgres access, no local store."

Context. Re-verify it.
- #269: the hosted service is 3.4.5. The `claude-code` OAuth subject's grant is a hand-typed list of 9 namespaces, so a write to `cognitive-engine-graphs` is refused with "namespace did not match any write grant".
- ADR-107 introduced the derived token `@l9-repositories` (`src/l9_graphite_memory/authz/derived_grants.py`). The registry projection the package carries comes from the `Quantum-L9/.github` repository registry; see `src/l9_graphite_memory/resources/`, refreshed by corpus-projection PRs such as #275.
- Changing the LIVE grant (`L9_MEMORY_OAUTH_GRANTS_JSON` via Cursor-Governance `ops/secrets/provision_memory_operator_grants.py --apply`, then a redeploy) is an operator action. It is on the operator checklist and is NOT part of this lane.
- Existing suites to read first: `tests/unit/test_authz.py`, `test_derived_grants.py`, `test_namespace_derivation.py`, `test_oauth_actor_path.py`, `test_oauth_resource_server.py`, and `tests/integration/test_remote_mcp_oauth.py`.

## WORK
1. Witness suite `tests/unit/test_authz_witnesses_269.py`. It runs offline, through the real authorization path (authenticator → policy → MemoryService admission) with the in-process store the existing tests use. It never touches Graphiti or PostgreSQL directly and never switches principals mid-request. It proves:
   - (a) Legitimate operations succeed. A subject granted `@l9-repositories` can write_agent, search and hydrate in `cognitive-engine-graphs`, provided `cognitive-engine-graphs` is a repository id in the packaged registry projection. Assert that membership explicitly. If it is absent, that is a finding: report it as a CTO-QUESTION, do not add it.
   - (b) The #269 failure, reproduced. The same subject with the hand-typed 9-namespace grant is refused with "namespace did not match any write grant", while one of its 9 namespaces is admitted.
   - (c) Cross-namespace denial. With a grant covering namespace X only: a write to Y, a search or hydrate naming Y, a fan-in list including Y, and a dry_run write to Y are each denied. A dry run must not report admitted for an ungranted namespace.
   - (d) Cross-principal denial. Principal A cannot act as principal B: no caller-supplied actor or principal fields are honoured over the authenticated identity, A cannot supersede, delete or record_reuse against B's records where policy reserves that to B or to MAINTAIN, and a hook principal cannot perform agent-only operations (e.g. record_reuse).
2. If any witness fails, that is a product defect. Fix it at the narrowest point in `src/l9_graphite_memory/authz/*.py` or the admission path, keep the witness, and show the failing run before the fix and the passing run after it in the PR body.
3. Receipt `docs/receipts/issue-269-authz-witnesses-2026-12-08.md`, which states:
   - the result of each witness;
   - whether `cognitive-engine-graphs` is in the packaged registry;
   - that the live fix is the operator's grant derivation plus redeploy, naming the exact checklist steps without values;
   - the follow-up re-probe the agent will run after the operator acts: `memory_write_agent {namespace: "cognitive-engine-graphs", dry_run: true}` from a claude-code session.
4. Commit this lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I6.md`.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I6.md`
- `tests/unit/test_authz_witnesses_269.py`
- `docs/receipts/issue-269-authz-witnesses-2026-12-08.md`
- `src/l9_graphite_memory/authz/derived_grants.py`, `authz/policy.py`, `authz/oauth.py`, `authz/authenticator.py` (only on a failing witness)

## NON-GOALS
- No grant JSON, Infisical, deployment-profile, release or C1 change. No new grant token, role or semantic primitive. Never a secret value.
- No edit to existing test files.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I6.md`
- tests/unit/test_authz_witnesses_269.py proves witnesses (a) legitimate success, (b) the #269 refusal reproduced, (c) cross-namespace denial including dry_run, and (d) cross-principal denial, all through the real authorization path.
- Membership of cognitive-engine-graphs in the packaged registry projection is asserted by a test and stated in the receipt.
- Any src change is shown failing before and passing after in the PR body, and lies only in the listed authz files.
- The receipt names the operator steps that fix the live grant without any secret value, and the PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
Your launch brief's decision block still binds, plus everything since: MEM7, MEM8, MEM9, MEM11 (profile unchanged), MEM12–MEM15. MEM4 is explicit here: no secret values anywhere.
