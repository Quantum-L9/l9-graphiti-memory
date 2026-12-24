# ADR-075: Scheduled Canonical Memory Maintenance

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-075-scheduled-canonical-memory-maintenance.md
layer: adr
owner: memory-control-plane
status: active
version: 2.6.0
updated: 2026-12-24
/L9_META -->


**Date:** 2026-08-20
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `Quantum-L9/l9-graphiti-memory` v2.3+

## Status

Accepted

## Context

ADR-071 moved semantic deduplication off the write path. Admission answers
"is this a retry of a known operation?", which it can answer, and no longer
guesses at "does this mean the same thing as something we already know?",
which it cannot: that question needs temporal validity, contradiction, and
corroborating evidence that are not available while a single write is in
flight.

The consequence is that a namespace accumulates raw records — repeated
observations, differently worded agreement, facts the world has since changed.
Something has to resolve that later, with the whole namespace in view.

Doing it in a background thread inside the writing process was rejected early:
it would make consolidation depend on which agent happened to be running, and
give every writer's credentials the authority to rewrite shared memory.

## Decision

Maintenance is a scheduled pass over records that are already canonical,
performed under its own least-privilege authority.

**Authority.** `AuthorizationAction.MAINTAIN` with per-namespace grants. A
maintainer can consolidate, supersede, and archive. It cannot ingest, promote,
delete, or administer. `MemoryService.write` and the maintenance path share one
admission implementation behind an explicit authority gate, so derived records
pass the same normalization, consent, and admission law as any other write
while requiring a different grant.

**No ingestion surface.** `MaintenanceRequest` names a namespace, a bounded set
of operations, and limits. It forbids unknown fields and declares no field able
to carry content, a transcript, or a document, so a scheduled run cannot become
a back door for source ingestion.

**Planning is pure.** `MaintenancePlanner` takes records and returns actions.
It performs no I/O and mutates nothing, so a plan is reproducible and reviewable
before it is applied.

**Five bounded operations.**

- *dedupe* consolidates records whose normalized content is byte-identical, that
  share a memory class, and whose validity intervals overlap.
- *refine* consolidates differently worded records asserting the same subject,
  predicate, and object — corroboration that dedupe cannot see.
- *supersede* closes out a fact a later observation replaced: same subject and
  predicate, different object, strictly later validity.
- *archive* applies the existing retention policy to expired, unreferenced
  records.
- *reconcile* reports contradictions and changes nothing.

**Consolidation is additive.** A consolidation writes a new derived record that
cites its sources as both `references` and `supersedes`, carries the union of
their evidence plus an aggregation reference, and records the source ids in its
metadata. The sources become `SUPERSEDED`; their content, evidence, and history
are untouched. No canonical record is ever rewritten in place.

**Temporal safety.** Identical content over disjoint validity is not collapsed:
a fact that lapsed and returned keeps its gap. A changed fact is superseded, not
merged, so the history of what was true when survives. A genuine contradiction —
different objects over the same validity, where no ordering makes one the
successor — is reported for governance and left alone. Reconcile findings are
deliberately never marked applied, so they record no digest and resurface on
every run until someone resolves them.

**Idempotency and watermarks.** Each action carries an `action_digest` derived
from its operation and its exact source set. Applied digests are recorded in the
run ledger and skipped on later runs, and each derived record uses its action
digest as its idempotency key, so even a lost ledger makes a replay a duplicate
rather than a second record. A run considers only records with
`recorded_at <= watermark`, defaulting to the run's start, so writes landing
mid-run are out of scope rather than half-processed. Only applied runs advance
the watermark, so a dry run cannot cause the next real run to skip work.

Each record is consumed by at most one operation per run, so a single pass never
supersedes the same record twice.

## Alternatives Considered

- Keep semantic deduplication on the write path
- Run maintenance in a background thread inside each writing process
- Let maintenance rewrite records in place instead of deriving new ones
- Resolve contradictions automatically by preferring the newest or most
  confident record
- A scheduled pass under its own authority producing derived records

## Rejected Alternatives

- On-path deduplication is the defect ADR-071 removed: it discards corroborating
  observations and cannot see temporal evolution.
- An in-process background thread makes shared memory depend on which agent is
  running and hands every writer's credentials the authority to rewrite it.
- In-place rewriting destroys the bi-temporal history the store exists to keep,
  and would make lineage replay lie about what was known when.
- Automatic contradiction resolution guesses. "Newest wins" silently discards a
  correct record contradicted by a wrong newer one, and confidence scores are
  not comparable across sources.

## Invariants

- Maintenance requires MAINTAIN; it never requires or grants WRITE or ADMIN
- The request contract cannot carry raw source material
- Planning is pure and deterministic
- Consolidation derives a new record and supersedes its sources; nothing is
  rewritten in place
- Identical content over disjoint validity is never collapsed
- Contradictions are reported, never auto-resolved, and never suppressed
- A rerun over unchanged state performs no further actions
- Records recorded after the watermark are out of scope
- Only applied runs advance the watermark

## Consequences

Positive: Duplication is resolved with the whole namespace and its temporal
structure in view. The write path stays fast and honest. Every consolidation is
auditable: the derived record names its sources and the run ledger names the
action that produced it.

Negative: A namespace holds more raw records between runs. Consolidation
increases record count before it reduces retrievable duplication, since sources
are superseded rather than removed. Maintenance is another scheduled component
to operate and monitor.

## Security Impact

The nightly credential is least-privilege by construction: MAINTAIN over named
namespaces, with no ability to ingest, delete, or administer. Derived records
pass the same PII redaction, consent, and admission checks as any write, so
consolidation cannot launder content past admission policy.

## Migration Impact

No data migration. Existing namespaces are unchanged until a maintenance run is
invoked, and the first run is expected to consolidate a backlog. Operators
should run `l9-memory maintain` without `--apply` first and review the plan.

## Validation Requirements

- Tests prove consolidation produces a derived record citing its sources, with
  aggregated evidence, while sources remain intact as SUPERSEDED
- Tests prove maintenance succeeds under MAINTAIN with no WRITE grant, and is
  refused without MAINTAIN
- Tests prove disjoint validity is not collapsed
- Tests prove temporal evolution supersedes rather than merges
- Tests prove contradictions are reported, change nothing, and recur until
  resolved
- Tests prove a rerun is a no-op and that writes after the watermark are out of
  scope
- Tests prove a dry run changes nothing and does not advance the watermark
- All of the above run on the memory, sqlite, and postgres backends

## Rollback Conditions

Stop invoking maintenance. Records already consolidated stay consolidated;
their sources remain intact as `SUPERSEDED` and can be restored to `ACTIVE` by
an explicit governance action if a consolidation is judged wrong.

## Supersedes / Superseded By

Completes ADR-071 by giving the deferred semantic work a home. Extends ADR-008
supersession and the ADR-030 retention model.

No later ADR supersedes this decision as of 2026-08-20.

## Amendment 2026-11-22 — Supersede Needs a Stated Order; Consolidation Keeps Consent; Every Run Is Recorded

**Status:** Accepted (operator decision D2, 2026-11-22). Amends *supersede*,
*Consolidation is additive*, and the run ledger above; reads with ADR-071.

**Context.** ADR-071 left semantic work to maintenance, and the distiller
(`SourceDistiller` with `DeterministicAtomicExtractor`) turns every
"X is/uses/requires/prefers Y" sentence of a document into a structured
assertion whose `valid_from` is the write-time default. Supersede read that
default as "when the fact became true", so distilling
"The deployment is scheduled for Monday.\nThe deployment is complete." and then
running maintenance retired the Monday sentence (finding M-01). The order it
acted on was the order of writes, not of the world.

**Decision.**

1. *Automatic supersede never retires two records that came from the same
   source document* (they share a `provenance.source_digest`). Sentences of
   one document are parts of one account, not successive observations.
2. *Automatic supersede never acts on an assertion produced by the
   deterministic extractor* (`provenance.extraction_method` in the
   `deterministic-atomic/` family) — not as the record retired, and not as the
   successor that would retire another — because its `valid_from` is not a
   stated valid time. Neither the extractor nor the distiller can state one
   today, and `MemoryRecord` carries no field that distinguishes a stated
   `valid_from` from the default, so for these records the order is unknown
   and stays unknown.
3. Agent-written facts with explicit times keep automatic supersede exactly as
   before.
4. Genuinely conflicting distilled documents with overlapping validity are
   still reported by *reconcile*, which changes nothing.
5. Lineage survives consolidation. A record maintenance derives carries, in
   its metadata, `source_extraction_methods` and `source_document_digests` —
   the union over its sources — and rules 1–2 read those in place of the
   derived record's own `maintenance-*` provenance. A derived record written
   before this amendment has no `source_extraction_methods`; its lineage is
   unknown and it is treated as rule 2 treats a deterministic assertion.
6. *Consolidation never crosses consent grants* (finding M-03). Dedupe and
   refine partition each candidate set by the record's consent grant;
   records under the same grant — including the identical duplicates a
   re-distill produces (decision D1) — still merge. A set spanning more than
   one grant yields a reported action with outcome `consent_mismatch`, which
   supersedes nothing, is never marked applied (so it records no digest and
   resurfaces every run), and adds its records to the receipt's
   `escalated_record_ids` for a person. The service also refuses, as a
   per-action failure, any consolidation whose sources hold different grants.
7. *Every applied run writes its receipt* (finding M-02). Any exception raised
   while applying one action fails that action only and is recorded in
   `failures` with status `PARTIAL`; the remaining actions run, and the run
   receipt is saved in every outcome, so actions that committed are in the
   ledger and their digests are not replanned. Digest idempotency is
   unchanged.

**Consequences.** Some changes in the world that only a distilled document
reports are no longer closed out automatically; they remain active, and where
their validity overlaps they are reported by reconcile. A future extractor that
can state a source's own `valid_from` needs a record-level signal to qualify for
automatic supersede; adding that field is a contract change and needs its own
decision.

**Validation.** `tests/regression/test_l2_m_maintenance_safety.py` reproduces
M-01, M-02, and M-03 on the memory and sqlite backends (failing before this
amendment, passing after) and guards that explicitly timed agent facts still
supersede and identical-consent duplicates still merge.

**Contract, migration, and wiring impact.** No contract field, schema, or
migration changes: the decision reads existing `MemoryRecord` fields and writes
two new keys into a derived record's free-form `metadata`. No new wiring:
maintenance still applies every transition through `MemoryService`.

## Amendment 2026-12-01 — One nightly schedule; an override cannot widen grants

**Status:** Records the operator direction from the 2026-12-01 maintenance
audit. It supersedes using a sealed l9-deploy maintenance profile as a release
prerequisite. It does not erase decisions D15 or D26, and it does not close
l9-deploy #96.

**Context.** A maintenance command on the deployment profile would have made
l9-deploy's unmerged scheduled-maintenance workflow a second schedule, and it
copied `L9_MEMORY_MAINTENANCE_NAMESPACES` into the principal's read and
maintain grants, so the override was the grant. This repository still does not
open an SSH session to C1.

**Decision.**

1. `.github/workflows/nightly-maintenance.yml` is the only maintenance
   schedule. `.l9/deployment.yaml` declares no maintenance command, and this
   repository does not vendor a newer deployment-profile schema to admit one.
2. Concrete grants come from `L9_MEMORY_MAINTENANCE_GRANTS`, mapped to
   `L9_MEMORY_LOCAL_READ_NAMESPACES` and
   `L9_MEMORY_LOCAL_MAINTAIN_NAMESPACES`. `l9-memory maintain --all-granted`
   runs those grants. `L9_MEMORY_MAINTENANCE_NAMESPACES` may only narrow them.
   A name outside the grants, or zero concrete grants, refuses the run before
   any namespace is maintained. A failing receipt is still printed.
3. An unattended firing is a dry run. `--apply` is a manual dispatch that
   names a verified backup id. The database is not published to make the
   runner reach it. The workflow's concurrency group stays one group that
   does not cancel an in-progress run.

**Validation.** `tests/unit/test_maintain_all_granted.py` covers no override,
a subset, an attempted widening, and zero concrete grants.
`tests/unit/test_nightly_maintenance_schedule.py` covers the single schedule,
the separate grant and override, and backup-before-apply.
`tests/deployment/carrier/test_deployment_profile.py` covers the absent
profile command and the unchanged schema pin.

**Rollback.** Restore the previous per-namespace workflow loop. Do not put a
maintenance command back on the deployment profile unless one admitted
upstream contract is the only schedule.

## Amendment 2026-12-02 — The command runs on C1 through l9-deploy (D-MAINT)

**Status:** Records the master decision Q3 (D-MAINT) for the released
maintenance workflow. It completes decision 3 of the 2026-12-01 amendment:
the database stays unpublished, and the command now executes where it can
reach the store.

**Context.** The 3.2.0 and 3.3.0 workflows declared `runs-on: ubuntu-latest`
for the maintain job. The canonical store publishes no host port and its
container name resolves only on C1's `l9-runtime` network (decision 3 above,
EXECUTABLE_SPEC X2), so a GitHub-hosted runner could never reach it: the
schedule could not do the work it was released to do.

**Decision.**

1. `.github/workflows/nightly-maintenance.yml` remains the only schedule
   (MAINT-SCHED1) and the only gate (02:00 America/New_York). It no longer
   runs on `ubuntu-latest`. It runs on the repository's own C1 runner
   (labels `self-hosted, l9-memory`) and executes `l9-memory maintain` inside
   the release container `l9-graphiti-memory-app-1` (`docker exec`), which
   carries the store DSN on `l9-runtime`. The memory repository holds no
   database credential.
2. The C1 runner is repository-scoped to this repository and is provisioned
   once by `Quantum-L9/l9-deploy`'s `secondary-runner.yml`; the deployment
   runner at `/opt/actions-runner` is not shared or re-registered. The
   maintenance job runs no GitHub-hosted step.
3. DMAINT1: the first l9-deploy run is a dry run, sealed by this release; it
   needs no per-run approval and no two-review process. The master merges the
   l9-deploy change. The maintenance receipt is uploaded as an artifact with
   90-day retention.
4. A failing receipt still fails both runs: the l9-deploy job exits non-zero
   and the dispatching nightly run watches it with `--exit-status`.

**Validation.** `tests/unit/test_nightly_maintenance_schedule.py` covers the
dispatch step, the absent database credential, the absent upload in this
repository, the single schedule, the grants/override separation, and
backup-before-apply. l9-deploy's `tests/workflows/test_workflows.py` covers
its new workflow's runner labels, approval gate, and pinned actions.

**Rollback.** Remove the dispatch and watch steps and restore the previous
in-repo maintain command only on a runner that can reach the store. Do not
publish the database port to make a hosted runner work.

## Amendment 2026-12-21 — Curation stays inside one repository; a run that applied nothing is FAILED (SMI)

**Context.** ADR-111 moved every repository into one organization namespace
and put repository identity in `provenance.repository`. Maintenance still
grouped by namespace-level keys: dedupe by `(memory_class, normalized_digest)`,
refine by `(subject, predicate, object)`, supersede by `(subject, predicate)`.
Identical words about two repositories therefore merged into one derived record
whose provenance carried no repository, corroboration from two repositories
merged the same way, and a later fact about repository B retired a different
fact about repository A. Separately, a run whose every real action failed was
reported `APPLIED` whenever a consent refusal or a deferred or held review was
also reported, because those reported-only actions share the receipt's action
list. Found by the State–Memory Integration mandate's curation probes
(`tests/regression/test_l2_smi_curation_integrity.py`).

**Decision.**

1. Dedupe, refine and automatic supersede partition by `provenance.repository`
   in addition to their existing keys. Records with no repository (written
   before ADR-111) form one partition, exactly as before. Reconcile, which
   changes nothing, is unchanged.
2. A consolidation keeps the repository its sources share in the derived
   record's provenance. The service refuses, as a per-action failure, a
   consolidation whose sources name different repositories, as it already
   refuses one across consent grants (M-03).
3. `maintenance_status` is `FAILED` when the run recorded failures and no
   action in it was applied. `applied` on the run still means "an apply run",
   and per-action `applied` remains the proof of what committed.
4. The distill idempotency key includes the repository when one is given, so
   the same text distilled for two repositories is two facts. Without a
   repository the key is byte-identical to before.

**Consequences.** Cross-repository duplicates stay separate and stay
discoverable through the `repository` selector. A re-distill that names a
repository for a source first distilled before this amendment writes its
sentences once more under the new key; same-repository dedupe then
consolidates them.

**Validation.** `tests/regression/test_l2_smi_curation_integrity.py`.

**Rollback.** Revert the planner keys, the derived-record repository and the
status rule together; records written in the meantime are unaffected.

## Amendment 2026-12-21 (b) — Reuse events are never deduplicated (SMI-D8)

A reuse event (`memory.record_reuse`) is stored as one META record whose content
is `reuse:<outcome>:<record_id>`. Two campaigns reusing one record therefore wrote
byte-identical content, and dedupe merged them into one derived record that kept
neither event id nor its attribution, so reuse could no longer be counted across
campaigns (State–Memory Integration M5). Dedupe now skips records whose
`provenance.extraction_method` is `REUSE_EVENT_EXTRACTION_METHOD`
(`reuse-event/v1`, `contracts/generated_data.py`): each event is an append-only
observation, not a duplicate fact. Exact retries are unaffected; they already
resolve through the event's idempotency key. Validation:
`tests/regression/test_l2_smi_curation_integrity.py`. Rollback: remove the skip.

## Amendment 2026-12-23 — No schedule until l9-deploy can run the command

**Status:** Supersedes decisions 1 and 2 of the 2026-12-02 amendment for as long as it holds.

**Context.** The server was rebuilt. Its one runner takes jobs from `Quantum-L9/l9-deploy` only, and
`secondary-runner.yml`, which registered a runner for this repository, is removed (l9-deploy ADR
0020). This repository is public and gets no runner on that server. A scheduled run would wait a day
for a runner and be cancelled, every night. A GitHub-hosted runner still cannot reach the store.

**Decision.**

1. `nightly-maintenance.yml` has no schedule. A manual run fails in its first job, on a GitHub-hosted
   runner, and says why. `c1-graph-ops.yml` does the same.
2. Nothing takes the place of the schedule. The unattended run was a dry run, so records are neither
   consolidated nor archived less than before: that has always needed a manual run with a verified
   backup.
3. The `maintain` job and `tools/ci/nightly_maintenance_gate.py` stay as they are. They are the work
   l9-deploy has to take over: one job that runs a declared command in the running release container.
   Rebuilding the graph needs the same job (RUNBOOK.md, "The graph after the rebuild").
4. The rest of this ADR stands: the grants and the override, the dry run, and no database port.

**Validation.** `tests/unit/test_nightly_maintenance_schedule.py` refuses a schedule in either
workflow and any job that could wait for the missing runner.

**Rollback.** When l9-deploy has that job, the schedule belongs there and both workflows here are
removed.

## Amendment 2026-12-24 — l9-deploy runs maintenance, as operations the contract declares

**Status:** Ends the wait of the 2026-12-23 amendment. Supersedes decision 1 of the 2026-12-01 amendment
("`.l9/deployment.yaml` declares no maintenance command") and decisions 1 and 3 of the 2026-12-23
amendment, from the first deployed release that carries this contract (3.4.12).

**Context.** l9-deploy has the job the 2026-12-23 amendment asked for. Its workflow Release Operation
runs a command that a product's contract declares, inside the running release container (l9-deploy ADR
0023). The command comes from the contract sealed with the running release. Whoever starts it gives the
operation's name and values for its declared parameters, and nothing else. A scheduled operation may
change no data; the contract cannot declare it otherwise, and l9-deploy checks again.

**Decision.**

1. `.l9/deployment.yaml` declares four `operations`, and nobody can run any other command there:

   | Operation | Command | Started |
   |---|---|---|
   | `maintenance-plan` | `l9-memory maintain --group-id <namespace> --reason <run id>` | every night, or by hand |
   | `maintenance-apply` | `l9-memory maintain --group-id <namespace> --reason "backup <id>" --apply` | by hand |
   | `rebuild-projection-plan` | `l9-memory rebuild-projection --group-id <namespace> --limit <n> --reason <run id>` | by hand |
   | `rebuild-projection` | the same with `--apply` | by hand |

   The last two are the rebuild of ADR-076 and ADR-084; they need the same way into the container.
2. There is still one schedule (MAINT-SCHED1), and it is l9-deploy's: 02:07 America/New_York.
3. One run, one namespace, and that namespace is the whole grant: READ, and MAINTAIN where the command
   needs it. No operation holds a write, promote or administrator grant. A wildcard or a list is not a
   namespace and is refused, so a caller cannot widen a grant. `--all-granted` and its override stay in
   the command line and are not used here: an apply has to follow a plan of the same namespace, and a
   plan of every granted namespace could not name one.
4. The nightly run plans the organization namespace `quantum-l9`, where agents and hooks write since
   ADR-111. The `l9-graphiti-memory` default of the stopped workflow is older than that decision.
   Records in the namespaces from before ADR-111 are planned by hand, by name.
5. An apply names a verified backup (decision 3 of the 2026-12-01 amendment). The operation has no
   default for it, and the id is recorded as the run's reason. Nothing checks that the backup exists.
6. The tenant is the release's own setting. The stopped workflow passed one of its own.
7. `nightly-maintenance.yml` and `c1-graph-ops.yml` stay stopped, because this repository still has no
   runner on that server. The first is removed, with `tools/ci/nightly_maintenance_gate.py`, once a
   nightly run of `maintenance-plan` on the deployed release has been seen. The second waits for the
   Graphiti MCP server (RUNBOOK.md, "The graph after the rebuild").

**Consequences.** Another command, or another limit, needs a release: the contract that counts is the
deployed one. A run that hits its time limit ends the command without a receipt. An interrupted apply is
safe to repeat, because each consolidation carries its action digest as its idempotency key. A
deployment waits while an operation runs, for up to 25 minutes.

**Contract, migration and wiring impact.** Additive to the deployment contract, and no part of a
deployment plan. No package code, record schema or store schema changes. Wiring: l9-deploy
`release-operation.yml` → the sealed `.l9/deployment.yaml` → `docker exec` in
`l9-graphiti-memory-app-1` → `l9-memory`.

**Validation.** `tests/deployment/carrier/test_deployment_profile.py` parses each command with the
package's own parser, loads each setting with its own loader, and refuses eleven ways to go beyond this
decision. `tests/deployment/carrier/test_container_carrier.py` runs both dry runs in the built image and
requires that the store's row counts do not change; the release workflow runs it before it publishes an
image.

**Rollback.** Remove `operations` from the contract and release it. Nothing on the server remembers an
operation. Do not put a schedule back into this repository.
