# MEM-269-APPLY — evidence

Issue: Quantum-L9/l9-graphiti-memory#269. Spec: [`../lanes/MEM-269-APPLY.md`](../lanes/MEM-269-APPLY.md).
Script: Cursor-Governance `ops/secrets/provision_memory_operator_grants.py` (governance clone @013fbf6 for the first dry run, @6fc2c59 for apply and second dry run; the script and its helper module are byte-identical between the two).
Authority checkout: Quantum-L9/.github @d5e38fdcffb1 (non-shallow, HEAD == origin/main).
Only the script's summary lines are quoted. No secret value, token or credential appears here; the subject is
shown as the script prints it (last six characters).

## Operator approval

Typed by the operator as a human user turn in the builder session, event time `2026-12-09T22:41:23Z` (UTC; session
event `56389e69-4b3c-493f-8885-527f754dd688`, client_platform `web_claude_ai`), before `--apply` ran:

```text
APPROVED: provision_memory_operator_grants.py --apply --drop-extra (#269)
```

## 1. Dry run (before)

```text
derive operator grants: DRY RUN (no change; --apply to write)
org registry namespaces (incl. legacy): 62
…239454 read_namespaces: 9 typed -> ['@l9-repositories']
…239454 write_namespaces: 9 typed -> ['@l9-repositories']
done: would change …239454 read_namespaces, …239454 write_namespaces
```

No `extra (not an org registry namespace)` line: every one of the 9 typed names is covered.

## 2. Apply (`--apply --drop-extra`, run exactly once)

```text
derive operator grants: APPLY
org registry namespaces (incl. legacy): 62
…239454 read_namespaces: 9 typed -> ['@l9-repositories']
…239454 write_namespaces: 9 typed -> ['@l9-repositories']
live service package_version 3.4.5: carries @l9-repositories
infisical l9-graphite-memory/prod/ L9_MEMORY_OAUTH_GRANTS_JSON: updated HTTP 200
done: applied — a redeploy of the memory service loads it
```

## 3. Dry run (after) — no change, so the write landed

```text
derive operator grants: DRY RUN (no change; --apply to write)
org registry namespaces (incl. legacy): 62
…239454 read_namespaces: already ['@l9-repositories']
…239454 write_namespaces: already ['@l9-repositories']
done: nothing to change (already derived)
```

The service loads the new grant on its next redeploy (script output above). Until then the running service keeps the
9-name grant.

## GRANT-DIFF #269

Names only, extracted through the script's own reader; no value printed.

### (a) REMOVED — the 9 typed names (identical for read_namespaces and write_namespaces)

constellation-gate, cursor-governance, l9-ci-core, l9-constellation-topology, l9-deploy, l9-graphiti-memory,
l9-meta-injector, l9-semantic-compiler-engine, quantum-l9-github

### (b) RESOLVED — what `@l9-repositories` expands to in the service

Resolved with l9-graphiti-memory `src/l9_graphite_memory/authz/derived_grants.py` `expand_grant_field` and its
packaged `resources/repository_corpus.yaml`, at origin/main `e86307a1` and at the 3.4.7 candidate (#306 head
`74e4d81c`). The two refs give **identical** lists (read 62 = 62, write 60 = 60).

read (62): clawdbot, cognitive-engine-graphs, constellation-gate, cursor-governance, deckhouse, deckhouseodoo,
dot-github, emma-v1-0, enrichment-inference-engine, gate-sdk, golden-repo, governance-active, ib-founderos-runtime,
ib-identityos, ideaos, igorbot, infisical-config, l9-assurance, l9-ci-core, l9-ci-debt-intelligence, l9-ci-debt-lsp,
l9-ci-debt-resolver, l9-ci-sdk, l9-codegen, l9-cognitive-runtime, l9-conformance, l9-constellation-ingest,
l9-constellation-topology, l9-cto, l9-dependency-template, l9-deploy, l9-devpack-compiler, l9-goose,
l9-graphiti-memory, l9-harness, l9-meta-injector, l9-node-chain-of-search, l9-node-template, l9-observability-core,
l9-ops-mcp, l9-original-repo, l9-prompt-generator, l9-repo-template, l9-semantic-compiler-engine, l9-state, l9-wip,
llm-router, mack-5-0, odoo-enterprise, openclaw, platform-state-service, pr-repair, quantum-dashboard,
quantum-l9-github, quantum-website-cursor, safehavenrr-site, seo-bot, sm-microbidlocal, splitwisely-ai,
sustainabilitysolutions1, venture-forge-toolbox, website-bot

write (60): the read list minus `golden-repo` (lifecycle `retired`) and `quantum-l9-github` (legacy namespace of
`dot-github`; `RepositoryCorpus.namespaces(current_only=True)` never grants a write on a legacy namespace).

Cross-check with the provisioner's `registry_namespaces` (62): same count, but the sets differ by one name. The
provisioner holds the registry id `l9-pr-repair`; the service resolves that member's namespace `pr-repair`. This
affects only the provisioner's extra detection (none of the 9 is either name); it does not change what is written.

### (c) ADDED and DROPPED

ADDED, read (53): the read list above minus the 9.
ADDED, write (52): the same minus `golden-repo`.
DROPPED, read: none.
DROPPED, write: `quantum-l9-github` — by design: writes for that repository go to `dot-github`, which is added;
records already under `quantum-l9-github` stay readable.
