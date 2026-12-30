# P35-OFFLINE — P3-5 publication plan and offline qualification

Campaign meta-topo-mem-act, master directive MC-A317 item 1 (DISC-4). CTO
session_013kCcgNL9XYYGMqHLiZe3DR, builder 3. Lane spec:
[`lanes/P35-OFFLINE.md`](lanes/P35-OFFLINE.md).

> **2026-12-30: the hosted apply this lane prepared will not happen.** CEG owns current-state facts and their lifecycle (Founder decision, CEG-DN-D1 Option C),
> so no Topology publication is applied to hosted Memory. See ADR-078 and ADR-095, amendments of that date.
> Open items O-1, O-2 and O-3 are closed without one. The offline qualification stays valid evidence. The text below is kept as written.

**Status: the procedure is the deliverable (CTO assignment MC-A473).** This
document fixes three things:

- the plan procedure;
- the offline qualification method, tooled and rehearsed;
- the governed-runner requirements.

Running it on T2's packet and plan has not been done. It is follow-up evidence,
tracked as open item O-1. Four units of production packets passed on 2026-12-25
(Step 2). The T2 digests are pending T2 (MC-A429).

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
   - The digest of a bundle here is the sha256 of its `manifest.json`. That file
     lists the sha256 and size of every other file in the bundle, and Memory
     checks them again on load (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:50-52`).
     If the CTO relays a digest of another form, such as an archive's, confirm
     that one first and record the manifest's as well.
   - Confirm the digests equal the two digests in the input table.
   - Any mismatch stops the lane as a CTO-QUESTION. Nothing is run against an
     unmatched bundle.
2. Record the plan's `plan_id`, `plan_version` and `semantic_hash`, the sha256
   of its `publication-plan.json` and `manifest.json`
   (`T:…/lanes/TOPO-FMT.md:77-79`), and the sha256 of the topology bundle's
   `manifest.json`. The Step 2 script prints all of them.
   - The version must be `1.0.0` or `1.1.0`, with empty `scope_observations`
     for `1.1.0` (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:63-80`).
   - The plan's `source_topology_packet` must name the T2 Topology Packet
     (`:58-61`). Memory checks this binding again in Step 2.
3. Policy-held and rejected candidates are part of the plan and stay in it.
   Memory never ingests them (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:25-27`).
   They are reported as `held_count` and `rejected_count` in every receipt.
4. Apply the offline gate from `T:…/lanes/TOPO-FMT.md:80-84`. Every eligible
   intent's `request.provenance.repository` must be `owner/name` or absent, and
   none may start with `repo:`. The Step 2 script checks this and refuses the
   plan otherwise. Memory's preflight does not: 3.4.10 admits a `repo:` value,
   but its `repository` selector takes `owner/name` only and compares it exactly
   (`M:src/l9_graphite_memory/contracts/requests.py:40-57`,
   `M:src/l9_graphite_memory/retrieval/planner.py:70`), so such a record could
   never be found by repository.
5. Take the exact `l9.constellation/…` namespaces named by the eligible intents
   from the plan. They become the local namespaces in Step 2 and the runner's
   grant (AUTH-DELTA row 7).

## Step 2 — validate against Memory 3.4.10 and dry-run twice

[`p35/offline_qualify.sh`](p35/offline_qualify.sh) runs on the plan. Each bundle
is given as its directory:

```bash
bash p35/offline_qualify.sh <mem-venv> <t2-plan-bundle> <t2-topology-packet-bundle> <out> "<exact l9.constellation/... namespaces of the plan>"
```

- **Verdict.** The script fails closed. Exit 0 comes only after the line
  `QUALIFICATION: PASS`; a run without that line did not qualify the plan. A
  refusal prints `QUALIFICATION: FAIL (<reason>)` and exits 1 when a check failed
  on the plan, or 2 when the run could not be carried out. `<out>/summary.txt`
  holds the same lines.
- **Install.** `l9-graphite-memory==3.4.10` from PyPI, in its own venv. The
  script asks that install for its version and stops on any other version.
- **Prerequisites.** `jq`, `sha256sum`, `cmp` and `diff` on `PATH`. A missing
  tool stops the run. `<out>` must not exist: the script creates it, so the
  store is always fresh and an old summary cannot be read as the new one.
- **Eligible intents.** A plan with no eligible intent is refused, because it
  would qualify nothing.
- **Provenance (Step 1.4).** The script applies the rule to every eligible intent
  with Memory's own `owner/name` validator.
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
  preflights. Both calls must succeed, the store must hold 0 records and 0
  receipts, and the two outputs must be identical.
- **Admission gate.** The command exits 0 whenever it emits a receipt, so
  matching receipts alone prove nothing. A plan whose intents are all refused
  also yields two identical receipts. Each receipt must therefore show:
  - `admitted_count == eligible_count`;
  - `failed_count`, `memory_rejected_count` and `quarantined_count` all 0.

  The plan's own held, rejected and skipped candidates are allowed.
- **Namespaces.** The local namespaces are the plan's exact `l9.constellation/…`
  list (AUTH-DELTA row 7), never a glob.

### Rehearsal (tooling check, not the P3-5 plan)

The rehearsal was run on 2026-12-23 with Memory 3.4.10 from PyPI.
[`p35/rehearsal-fixture-summary.txt`](p35/rehearsal-fixture-summary.txt) is the
script's own output for six cases:

| Case | Plan | Result |
|---|---|---|
| 1 | Synthetic plan that satisfies Step 1.4: 2 eligible, 1 held | `QUALIFICATION: PASS`, exit 0 |
| 2 | The same plan with local namespaces it does not name | FAIL: `memory_rejected` 2 of 2, exit 1 |
| 3 | Synthetic plan with no eligible intent | FAIL: nothing to qualify, exit 1 |
| 4 | `M:tests/fixtures/topology_publication_v41/release-path` | FAIL: 6 of 6 eligible intents carry `repo:…`, exit 1 |
| 5 | `M:tests/fixtures/topology_publication` | FAIL: 67 of 73 eligible intents carry `repo:…`, exit 1 |
| 6 | The plan of case 1 with Memory 3.4.9 | FAIL: wrong version, exit 2 |

**This replaces an earlier rehearsal that was recorded as a pass.** That one used
the plan of case 5, which breaks Step 1.4, and the script did not check for it.
The plan is now refused. Its preflight receipts have not changed: the normalized
sha256 is still `b63fa1ab…7d07333`.

No Topology plan has passed this script yet. Every eligible intent in
`M:tests/fixtures/topology_publication*` that names a repository uses the `repo:`
form. Case 1 therefore uses a synthetic plan made by this repository's own test
builders, with one intent that names `owner/name` and one that names no
repository. It shows that the script can pass a conforming plan. It says nothing
about Topology's output. To rebuild it, from the repository root with the
development environment installed:

```bash
PYTHONPATH=src:tests/unit/topology_publication .venv/bin/python - <new-dir> <<'PY'
import pathlib, sys
import conftest as build
root = pathlib.Path(sys.argv[1])
eligible = [build.make_candidate(candidate_id=name, status="eligible") for name in ("a", "b")]
eligible[0]["memory_intent"]["request"]["provenance"]["repository"] = "Quantum-L9/synthetic-example"
held = [build.make_candidate(candidate_id="c", status="held")]
build.make_topology_bundle(root / "topology")
build.make_plan_bundle(root / "conforming", eligible + held, skipped=1)
build.make_plan_bundle(root / "none-eligible", held, skipped=1)
PY
```

Its namespace is `l9.constellation/repo-a`.

### The P3-5 plan

**Not run.** Pending T2 (MC-A429); open item O-1 below. The rows are filled from
the script's `summary.txt` for the T2 bundles.

| Field | Value |
|---|---|
| Memory version | pending T2 |
| Plan bundle: location, and `manifest.json` sha256 | pending T2 |
| Plan `publication-plan.json` sha256 | pending T2 |
| Topology bundle: location, and `manifest.json` sha256 | pending T2 |
| `plan_id`, `plan_version`, `semantic_hash` | pending T2 |
| Eligible intents (`ELIGIBLE`) | pending T2 |
| Step 1.4 result (`PROVENANCE`) | pending T2 |
| Normalized receipt sha256, runs 1 and 2 (`IDENTICAL`) | pending T2 |
| Store before and after (`STORE`) | pending T2 |
| Admission counts, runs 1 and 2 (`ADMISSION-1`, `ADMISSION-2`) | pending T2 |
| Verdict and exit code | pending T2 |

### Four production units (2026-12-25)

The first plans of real Topology output to pass this script. Inputs: the Repository
Model packets of Meta's hosted observation run 51734619608, compiled locally with
Topology 5.0.0 (`T:d90682d1`), one unit per repository. They are not the packets
published in GHCR, whose runs kept no plan. Script output:
[`p35/units-2026-12-25-summary.txt`](p35/units-2026-12-25-summary.txt).

| Unit | Eligible | Held | Script, Memory 3.4.10 | Apply, then replay, Memory 3.4.13 | Read back by a new process |
|---|---|---|---|---|---|
| `l9-assurance` | 57 | 108 | PASS | 57 admitted, 57 duplicates | 57, none missing or extra |
| `l9-conformance` | 92 | 50 | PASS | 92 admitted, 92 duplicates | 92, none missing or extra |
| `l9-ci-core` | 61 | 551 | PASS | 61 admitted, 61 duplicates | 61, none missing or extra |
| `l9-graphiti-memory` | 284 | 530 | PASS | 284 admitted, 284 duplicates | 284, none missing or extra |

Apply, replay and read-back used a scratch SQLite store. No hosted write was made.
Read-back is `l9-memory export --namespace`, compared with the plan by namespace and
content.

**What the admitted facts are worth is not settled.** Decide it before a hosted apply:

- 140 of the 494 eligible facts are open tasks (`work.task.open`). Many are lines of a
  pull request template, such as "This is a breaking change".
- 125 of the 284 facts of `l9-graphiti-memory` are the `work.status` of 125 documents, and
  124 of those say only `active`.
- Both name their subject as `artifact:<hash>`, not as a path, so a reader cannot tell
  what the fact is about.
- Searching a fact by its own text, limit 5, found it 6 times of 6 in the first three
  units and 2 times of 6 in `l9-graphiti-memory`, where many facts differ only in the hash.

Which facts are eligible is Topology's publication policy
(`foundational-topology-publication/2.0.0`), not Memory's.

## Step 3 — the governed runner (stop here)

This lane stops before execution. P3-5 is defined to run "on the runtime host,
through the deploy runner": preflight, then `--apply`, then an `--apply`
replay (`T:…/lanes/TOPO-FMT.md:72-75`, `:85-88`).

### What exists

**No runner exists for this command.** At `D@5735362b`, no workflow, job, request
type or CLI subcommand in l9-deploy runs `l9-memory ingest-topology-plan` or any
arbitrary operation. The workflows are fixed-purpose. The CLI subcommands, listed
in `D:src/l9_deploy/cli.py:917-1089`, cover approval, contract, request, plan,
deploy, promote, rollback, status, receipt, host, infra, config, backup,
restore, recovery and adoption.

Two existing workflows are the candidate shapes. `deploy-dispatch.yml` is
l9-deploy's deployment job. `nightly-maintenance.yml` is this repository's own
job, and it already runs `l9-memory` against the hosted store (ADR-075, amendment
2026-12-02: `M:docs/adr/ADR-075-scheduled-canonical-memory-maintenance.md:296-323`).

| Element | `D:.github/workflows/deploy-dispatch.yml` | `M:.github/workflows/nightly-maintenance.yml` |
|---|---|---|
| Runs | Only `l9-deploy deploy` (`:352-363`) | `l9-memory maintain`, with `docker exec` inside `l9-graphiti-memory-app-1` (`:118`, `:140-149`) |
| Trigger | `repository_dispatch` `l9.release.requested.v2` (`:11-12`). Its front end `deploy-manual.yml` takes one `request-path` that must be `requests/*.json`. | Schedule, or `workflow_dispatch` with inputs (`:29-58`) |
| Executor | `[self-hosted, l9-deployment, hetzner-private]` (`:289`) | `[self-hosted, l9-memory]`, the repository's own runner on C1 (`:21-28`, `:71`) |
| Hosted store | Not used | Backend, tenant and namespaces set per run (`:141-147`). The DSN is already in the container. |
| Principal | Not applicable | Local principal `nightly-maintenance`, with read and maintain only and no write grant (`:98-100`, `:143-146`) |
| GitHub environment | `${{ needs.validate.outputs.environment }}` (`:27`, `:240`) | `memory-maintenance` (`:72`) |
| Secrets | Infisical OIDC: variable `INFISICAL_IDENTITY_ID`, `INFISICAL_PROJECT_SLUG`, audience `https://github.com/Quantum-L9` (`:317-319`) | None in the workflow |
| Guard on a real write | `--expected-plan-digest` (`:356`) | `--apply` only on a manual run that names a verified backup id (`:125-135`) |
| Artifact | `validated-deployment-${{ github.run_id }}` (`:144-146`, `:297-299`) | `maintenance-receipt-${{ github.run_id }}`, kept 90 days (`:151-158`) |
| Missing for P3-5 | Any step that runs `l9-memory`, and all that such a step needs (below) | A write grant, a way to deliver the two bundles, a digest check and the ingest step |

- Required reviewers come from each GitHub environment's settings, not from the
  repository. They are UNKNOWN here for both.
- The maintenance step ran on runner `c1` and ended `success` in runs 50748096987
  (2026-12-21) and 50996286742 (2026-12-22). That is the job status GitHub
  reports. The receipts were not read for this lane.
- `nightly-maintenance.yml` is the closer shape for reaching the store, and
  `deploy-dispatch.yml` is the closer shape for approving a payload by digest.
  Which one to extend is the owner's decision (O-2).

### What the P3-5 runner needs

Whichever runner the Founder or the CTO designates needs:

1. **Place and commands.** It runs on C1, on the Docker network `l9-runtime`. The
   store publishes no host port, and its host name resolves only on that network
   (`M:.l9/deployment.yaml:109-119`, `M:RUNBOOK.md:292-298`), so neither a
   GitHub-hosted runner nor a Memory installed on the host can reach it. It uses
   the running release's own `l9-memory`, in this order:
   - `l9-memory ingest-topology-plan --plan <t2-plan-bundle> --topology-bundle <t2-topology-packet-bundle>`
     (preflight);
   - the same command with `--apply`;
   - the same `--apply` again (replay; expect duplicates equal to admitted,
     with identical record ids).

   No such job exists (above).
2. **Inputs.**
   - The plan bundle and the topology bundle. The plan bundle is
     `publication-plan.json`, `manifest.json` and `intents/memory-ingest.json`
     (`T:src/l9_constellation_topology/publication/bundle.py:29-30`, `:151`).
   - Their sha256 digests, confirmed in Step 1.1 and checked before the run, as
     `--expected-plan-digest` does for deploys.
   - A way for both directories to reach the process. The release container's root
     filesystem is read-only and the profile declares no volume
     (`M:.l9/deployment.yaml:34-36`, `:107`), and the maintenance job passes in no
     file. There are two shapes:
     - **Inside the release container**, with `docker exec`. The command inherits
       the release's environment, including the DSN, but a bundle needs a
       readable path in the container and none is declared. `docker cp` is not one:
       Docker refuses it on a read-only container (checked on a local Docker
       29.10.1). Whether the Compose file l9-deploy renders adds a writable mount
       was not checked here.
     - **A one-off container beside it**, from the same image digest, with
       `--network l9-runtime`, both bundle directories mounted read-only and
       `l9-memory` as the entrypoint. It inherits nothing, so it must be given the
       rendered `runtime.env` and every value of the profile's
       `runtime.environment` (`M:.l9/deployment.yaml:52-69`). A replaced entrypoint
       also skips the image's own check of the store backend
       (`M:Dockerfile:86-94`), so items 3 and 6 have to do that work.
3. **Principal and settings.** The runtime's local principal, never an OAuth
   subject or an agent (`M:src/l9_graphite_memory/cli.py:1232-1249`). Names only;
   no value is recorded here. Every setting below is required for that run:

   | Setting | Value | If it is missing |
   |---|---|---|
   | `L9_MEMORY_STORE_BACKEND` | `postgres`, set on the command itself as the maintenance job does (`M:.github/workflows/nightly-maintenance.yml:141`). It is in the deployment profile, not in `runtime.env` (`M:.l9/deployment.yaml:53`). | The default is `sqlite` (`M:src/l9_graphite_memory/config/models.py:85`): the DSN is ignored, and the whole publication goes to a new local file while every command exits 0. |
   | `L9_MEMORY_POSTGRES_DSN` | The production DSN from the rendered `runtime.env` (`M:RUNBOOK.md:328`), never on a command line | The command fails |
   | `L9_MEMORY_LOCAL_TENANT_ID` | The tenant the hosted service uses, from `runtime.env` (`M:RUNBOOK.md:332`). The live value is not recorded here. The maintenance job takes an input or the repository variable `L9_MEMORY_TENANT_ID`, else `l9` (`:97`). | The default is `local` (`M:src/l9_graphite_memory/config/models.py:205`): hosted readers in another tenant are refused the records |
   | `L9_MEMORY_LOCAL_WRITE_NAMESPACES`, `L9_MEMORY_LOCAL_READ_NAMESPACES` | The plan's exact namespaces (AUTH-DELTA row 7) | Every intent comes back `memory_rejected` |
   | `L9_MEMORY_LOCAL_PRINCIPAL_ID` | A name for this runner, as the maintenance job sets one (`:143`) | Write receipts name the default `local-operator` (`M:src/l9_graphite_memory/config/models.py:204`) |
   | `L9_MEMORY_PROJECTION_RUNTIME`, `L9_MEMORY_PROJECTION_MANIFEST`, `GRAPHITI_MCP_URL` | The release's own values (`M:.l9/deployment.yaml:60-67`) | The records are stored, but nothing is queued for the graph projection |
4. **Environment and approvals.**
   - A protected GitHub environment for production, with the Founder's
     approval: FD-1 and FD-2 authorize no hosted write yet.
   - The Infisical OIDC identity that renders `runtime.env` on the host.
5. **Artifacts.** T2's two bundles, unchanged. This lane produces neither.
   - Location: the one the CTO relays (Step 1.1), then uploaded as a workflow
     artifact.
   - Digests, for the plan bundle: the sha256 of its `manifest.json` and of its
     `publication-plan.json`.
   - Digest, for the topology bundle: the sha256 of its `manifest.json`.
   - All three are pending T2 (MC-A429); open item O-1.
6. **Proof that the run used the hosted store.** A batch receipt names no store, and
   a run into a local SQLite file gives the same counts and the same replay. The
   apply and replay receipts therefore count as a publication only when all of
   these hold:
   - Before the preflight, `l9-memory health` in the exact environment of the run
     shows `package_version` `3.4.10`, `store.name` `postgres` and `store.healthy`
     `true`. Anything else stops the run. Read these fields, not the exit code:
     `health` also exits 1 when only the optional graph projection is down.
   - After the apply, one `memory_record_id` from the receipt for each namespace is
     read back from inside the release container with that container's own backend,
     DSN and tenant:
     `docker exec -e L9_MEMORY_LOCAL_READ_NAMESPACES=<namespaces> l9-graphiti-memory-app-1 l9-memory get <memory_record_id>`
     exits 0. It exits 2 when the record is not in the hosted store, and 1 when it
     was written under another tenant.
   - The run left no `memory.sqlite3` file in its home or data directory.

**What was checked.** These settings were tried on 2026-12-23 with Memory 3.4.10
from PyPI and the `release-path` fixture. Nothing connected to C1.

| Environment | Result |
|---|---|
| No `L9_MEMORY_STORE_BACKEND`, unreachable DSN | Preflight, apply and replay all exit 0 (6 admitted, then 6 duplicates). Every record is in a new `~/.local/share/l9-memory/memory.sqlite3`. |
| Every setting of item 3, unreachable DSN | `--apply` exits 1 with `StoreConnectionError`. No SQLite file is created. |
| Every setting of item 3, throwaway local PostgreSQL 16 | `store.name` is `postgres`; 6 admitted, then 6 duplicates with identical record ids. `get` exits 0 with the right store and tenant, 2 against another database and 1 under another tenant. |
| The same without the projection settings | The same 6 records, but 0 projection events queued instead of 6 |

Not checked from here: the live container's environment, mounts and tenant, and
the settings of either GitHub environment.

## Open items

| Id | Item | Waiting on | Done when |
|---|---|---|---|
| O-1 | Run Steps 1-2 on the T2 Topology Packet and publication plan, then fill in the input digests, the "P3-5 plan" receipt table and the Step 3 item 5 digests | Four production units passed on 2026-12-25 (Step 2). Still open for the plan that will be applied: it must be run on that exact bundle, whose digests the CTO relays (MC-A429) | `p35/offline_qualify.sh` prints `QUALIFICATION: PASS` and exits 0 on the bundles to apply, and the receipts are recorded in a follow-up docs PR |
| O-2 | A governed runner for `l9-memory ingest-topology-plan` | Since 2026-12-23 l9-deploy can run operations a product declares in `.l9/deployment.yaml`, inside its running release (l9-deploy ADR-0023, `release-operation.yml`), and `nightly-maintenance.yml` is out of service. That meets the place, store, principal and approval requirements of Step 3. Two parts are missing: a declared `ingest-topology-plan` operation, and a way to bring the two bundles, by digest, into the read-only container. Both owners (Memory, l9-deploy) must agree the second. A hosted write still needs the Founder (FD-1, FD-2) | A designated runner meets all six requirements in Step 3, including the store proof in item 6 |
| O-3 | Decide which facts are worth a hosted apply | Topology's publication policy owner, on the counts in Step 2 | The policy, or a narrower first scope, is recorded before the first hosted apply |
