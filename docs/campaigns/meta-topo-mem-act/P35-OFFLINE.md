# P35-OFFLINE — P3-5 publication plan and offline qualification

Campaign meta-topo-mem-act, master directive MC-A317 item 1 (DISC-4). CTO
session_013kCcgNL9XYYGMqHLiZe3DR, builder 3. Lane spec:
[`lanes/P35-OFFLINE.md`](lanes/P35-OFFLINE.md).

**Status: the procedure is the deliverable (CTO assignment MC-A473).** This
document fixes three things:

- the plan procedure;
- the offline qualification method, tooled and rehearsed;
- the governed-runner requirements.

Running it on T2's packet and plan is follow-up evidence, tracked as open item
O-1. The T2 digests are pending T2 (MC-A429).

**Input (CTO directive MC-A429): the T2 Topology Packet and publication plan,
taken by digest.** The Founder's plan session runs the Meta→Topology feed. Its
step T2 compiles the fed Meta packets into a Topology Packet and emits the
publication plan of `memory.ingest` intents. This lane consumes those two
bundles exactly as T2 emits them, resolved by the digests the CTO relays and
never by tag or branch:

| Input | Digest |
|---|---|
| T2 Topology Packet bundle | `pending T2 (MC-A429)` |
| T2 publication plan bundle | `pending T2 (MC-A429)` |

The digests are not guessed. DISC is evidence only and is not an input to this
lane. The 146-record local witness is never used.

Nothing here writes to hosted Memory. The only Memory used is a local 3.4.10
install on a fresh scratch SQLite store, with no remote URL and no credential.

## Pinned sources

| Short | Repository | Commit |
|---|---|---|
| M | `Quantum-L9/l9-graphiti-memory` | `cdcd735e48e38646232d62beb25e8224fd4afe7a` (3.4.10) |
| T | `Quantum-L9/l9-constellation-topology` | `1f3837780cdbffacb46dab2092cb2db2d0c54801` |
| D | `Quantum-L9/l9-deploy` | `5735362b63ed761b06a3f2a3a9cc2c8a4682f823` |

## Step 1 — take the T2 plan by digest

This lane does not generate or regenerate the plan. T2 produced it with the
existing Topology tooling:

- `l9-topology compile-packet` compiles the Topology Packet.
- `l9-topology plan-publication` writes the plan
  (`T:src/l9_constellation_topology/cli.py:664-700`, `:869-878`).

Regenerating it here would give different bytes, because `plan-publication`
stamps a wall-clock instant into every time field
(`T:docs/campaigns/meta-topo-mem-act/P3-2/run.sh:125-127`). The plan qualified
is therefore T2's own bundle.

1. Fetch both bundles from the location the CTO relays.
   - Confirm their digests equal the two digests in the input table.
   - Any mismatch stops the lane as a CTO-QUESTION. Nothing is run against an
     unmatched bundle.
2. Record the plan's `plan_id`, `plan_version` and `semantic_hash`, and the
   sha256 of `publication-plan.json` and `manifest.json`
   (`T:…/lanes/TOPO-FMT.md:77-79`).
   - The version must be `1.0.0` or `1.1.0`, with empty `scope_observations`
     for `1.1.0` (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:63-80`).
   - The plan's `source_topology_packet` must name the T2 Topology Packet
     (`:58-61`). Memory checks this binding again in Step 2.
3. Policy-held and rejected candidates are part of the plan and stay in it.
   Memory never ingests them (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:25-27`).
   They are reported as `held_count` and `rejected_count` in every receipt.
4. Apply the offline gate from `T:…/lanes/TOPO-FMT.md:80-84`. Every eligible
   intent's `request.provenance.repository` must be `owner/name` or absent, and
   none may start with `repo:`.
5. Take the exact `l9.constellation/…` namespaces named by the eligible intents
   from the plan. They become the local namespaces in Step 2 and the runner's
   grant (AUTH-DELTA row 7).

## Step 2 — validate against Memory 3.4.10 and dry-run twice

[`p35/offline_qualify.sh`](p35/offline_qualify.sh) runs on the plan:

```bash
bash p35/offline_qualify.sh <mem-venv> <t2-plan-bundle> <t2-topology-packet-bundle> <out> "<exact l9.constellation/... namespaces of the plan>"
```

- **Install.** `l9-graphite-memory==3.4.10` from PyPI, in its own venv.
- **Validation.** `l9-memory ingest-topology-plan` in its default preflight
  mode is Memory's validation of the plan against its 3.4.10 ingest contract.
  It covers the plan version, the bundle integrity, the binding to the
  topology bundle, and each eligible intent through `MemoryService` with
  `dry_run=True`. It makes zero canonical mutations
  (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:48-90`). A malformed plan, a
  failed binding or a structural intent failure exits non-zero
  (`:117-120`).
- **Isolation.** The script runs under `env -i`. It passes only a scratch
  SQLite store, `none` projection, graph and active backends, and the local
  namespaces. It sets no remote URL and no OAuth or hosted credential, and it
  never passes `--apply`.
- **Idempotency.** It runs two preflights on the same store. Both receipts must
  be identical once two per-call fields are removed: `memory_receipt_id` (a
  fresh UUID per call) and `created_at` (wall clock). The normalized sha256
  values must match.
- **No write.** `l9-memory stats` is taken before and after the two
  preflights, and the two outputs must be identical.
- **Admission gate.** The command exits 0 whenever it emits a receipt, so
  matching receipts alone prove nothing. A plan whose intents are all refused
  also yields two identical receipts. Each receipt must therefore show:
  - `admitted_count == eligible_count`;
  - `failed_count`, `memory_rejected_count` and `quarantined_count` all 0.

  The plan's own held, rejected and skipped candidates are allowed. The script
  exits non-zero unless the admission gate, the identity check and the
  store check all pass.
- **Namespaces.** The local namespaces are the plan's exact `l9.constellation/…`
  list (AUTH-DELTA row 7), never a glob.

### Rehearsal on Memory's own fixture (tooling check, not the P3-5 plan)

The procedure was run once on `M:tests/fixtures/topology_publication` to prove
the tooling works. The receipt is
[`p35/rehearsal-fixture-summary.txt`](p35/rehearsal-fixture-summary.txt).

| Field | Value |
|---|---|
| Memory | `l9-graphite-memory 3.4.10` (PyPI) |
| Plan `publication-plan.json` sha256 | `30f8949d81bf67cafd60e3736fc485a53038119a1bd9c29c7a2c5c3f6e321066` |
| Mode | `preflight` |
| Counts, run 1 | eligible 73, admitted 73, held 3, rejected 0 |
| Normalized receipt sha256, runs 1 and 2 | `b63fa1ab3235027ba9906c1af45480ba075df90dbe5f914edb74ef9357d07333` (identical) |
| Store | `records 0`, `receipts 0` before and after (stats identical) |
| Admission gate, both runs | PASS: failed 0, memory_rejected 0, quarantined 0, skipped 40; script exit 0 |
| Negative control | Local namespaces `l9.constellation/not-in-plan`. Receipts are still identical and the store unchanged, but memory_rejected is 73 of 73, so the gate FAILs and the script exits 1 (second block of [`p35/rehearsal-fixture-summary.txt`](p35/rehearsal-fixture-summary.txt)) |

### The P3-5 plan

Pending T2 (MC-A429); open item O-1 below. The same table is filled from the real plan, together with the
plan id, version, `semantic_hash`, and the bundle's location and digest.

## Step 3 — the governed runner (stop here)

This lane stops before execution. P3-5 is defined to run "on the runtime host,
through the deploy runner": preflight, then `--apply`, then an `--apply`
replay (`T:…/lanes/TOPO-FMT.md:72-75`, `:85-88`).

### What exists at `D@5735362b`

**No runner exists for this command.** No workflow, job, request type or CLI
subcommand in l9-deploy runs `l9-memory ingest-topology-plan` or any arbitrary
operation. The workflows are fixed-purpose. The CLI subcommands, listed in
`D:src/l9_deploy/cli.py:917-1089`, cover approval, contract, request, plan,
deploy, promote, rollback, status, receipt, host, infra, config, backup,
restore, recovery and adoption.

The closest shape is `D:.github/workflows/deploy-dispatch.yml`, which runs only
`l9-deploy deploy` (`:352-363`):

| Element | Value |
|---|---|
| Trigger | `repository_dispatch` `l9.release.requested.v2` (`:11-12`) |
| Front end | `deploy-manual.yml`, a `workflow_dispatch` taking one `request-path` that must be `requests/*.json` |
| Environment | `${{ needs.validate.outputs.environment }}` (`:27`, `:240`) |
| Executor | Self-hosted runner `[self-hosted, l9-deployment, hetzner-private]` (`:289`) |
| Secrets | Infisical OIDC: variable `INFISICAL_IDENTITY_ID`, `INFISICAL_PROJECT_SLUG`, audience `https://github.com/Quantum-L9` (`:317-319`) |
| Artifact | `validated-deployment-${{ github.run_id }}` (`:144-146`, `:297-299`) |
| Digest check | `--expected-plan-digest` (`:356`) |
| Approval | Required reviewers come from the GitHub environment settings, not the repository (UNKNOWN here) |

### What the P3-5 runner needs

Whichever runner the Founder or the CTO designates needs:

1. **Workflow or job.** One that runs, on the Memory runtime host, inside or
   beside `l9-graphiti-memory-app-1` (the container `M:.l9/deployment.yaml:128`
   names), in order:
   - `l9-memory ingest-topology-plan --plan <t2-plan-bundle> --topology-bundle <t2-topology-packet-bundle>`
     (preflight);
   - the same command with `--apply`;
   - the same `--apply` again (replay; expect duplicates equal to admitted,
     with identical record ids).

   It does not exist at `D@5735362b`.
2. **Inputs.**
   - The plan bundle and the topology bundle. The plan bundle is
     `publication-plan.json`, `manifest.json` and `intents/memory-ingest.json`
     (`T:src/l9_constellation_topology/publication/bundle.py:29-30`, `:151`).
   - Their sha256 digests, confirmed in Step 1.1 and checked before the run, as
     `--expected-plan-digest` does for deploys.
3. **Principal.** The runtime's local principal, never an OAuth subject or an
   agent (`M:src/l9_graphite_memory/cli.py:1232-1249`). It needs
   `L9_MEMORY_LOCAL_WRITE_NAMESPACES` and `L9_MEMORY_LOCAL_READ_NAMESPACES` set
   for that invocation to the plan's exact namespaces (AUTH-DELTA row 7). The
   store is the production `L9_MEMORY_POSTGRES_DSN`, from the rendered
   `runtime.env` (`M:RUNBOOK.md:326-334`). Names only.
4. **Environment and approvals.**
   - A protected GitHub environment for production, with the Founder's
     approval: FD-1 and FD-2 authorize no hosted write yet.
   - The Infisical OIDC identity that renders `runtime.env` on the host.
5. **Plan artifact.**
   - Location: the bundle produced in Step 1, uploaded as a workflow
     artifact.
   - Digest: the `publication-plan.json` and `manifest.json` sha256 values
     recorded above (pending T2 (MC-A429); open item O-1).

## Open items

| Id | Item | Waiting on | Done when |
|---|---|---|---|
| O-1 | Run Steps 1-2 on the T2 Topology Packet and publication plan, then fill in the input digests, the "P3-5 plan" receipt table and the Step 3 artifact digest | T2's first plan; the CTO relays the two digests (MC-A429) | `p35/offline_qualify.sh` exits 0 on the T2 bundles, and the receipts are recorded in a follow-up docs PR |
| O-2 | A governed runner for `l9-memory ingest-topology-plan` | An owner decision. l9-deploy has no such job at `5735362b` (Step 3). | A designated runner meets the five requirements in Step 3 |
