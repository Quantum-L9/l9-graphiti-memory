# Lane P35-OFFLINE: P3-5 publication plan and offline qualification

Campaign meta-topo-mem-act, master directive MC-A317 item 1. CTO
session_013kCcgNL9XYYGMqHLiZe3DR, builder 3.
Repository `Quantum-L9/l9-graphiti-memory`, base `main` `cdcd735e`.
Deliverable: [`../P35-OFFLINE.md`](../P35-OFFLINE.md).

## Brief (as relayed)

> Input: the DISC-3 multi-repo discovery packet from builder 2, relayed by the
> CTO (never the 146-record local witness). Until it arrives, prepare the
> procedure and the validation tooling invocation read-only.
>
> 1. Generate the publication plan with the existing Topology tooling, keeping
>    policy-held and rejected candidates. Validate it against Memory 3.4.10's
>    ingest contract.
> 2. Offline qualification: dry-run `l9-memory ingest-topology-plan` (Memory
>    3.4.10, installed locally) against the plan with NO hosted write. Prove
>    idempotency by a second dry run with an identical result.
> 3. Stop at the governed-runner execution step. List exactly what that runner
>    needs: the workflow or job in l9-deploy, its inputs, the principal it runs
>    as, its environment and approvals, and the plan artifact's location and
>    digest. Cite file:line.

## Input amendment (CTO directive MC-A429, 2026-12-16)

The input is no longer the DISC-3 packet. DISC is evidence only. The input is:

- **The T2 Topology Packet and publication plan, by digest.** The Founder's
  plan session runs the Meta→Topology feed. Its step T2 compiles the fed Meta
  packets into a Topology Packet and emits the publication plan of
  `memory.ingest` intents.
- **This lane consumes those two bundles.** They are resolved by the digests
  the CTO relays, never by tag.
- **Brief item 1 becomes "take T2's plan and validate it".** The plan is not
  regenerated here.

Items 2 and 3 are unchanged: offline qualification only, a double dry-run
proof of idempotency, no hosted write, and a stop at the governed-runner step.
MC-A429 held #370 until the T2 plan was qualified. That hold is superseded by CTO assignment MC-A473 (Founder close-out): #370 lands as the procedure. The digest run is follow-up evidence, open item O-1 in `../P35-OFFLINE.md`.

| Input | Digest |
|---|---|
| T2 Topology Packet bundle | `pending T2 (MC-A429)` |
| T2 publication plan bundle | `pending T2 (MC-A429)` |

## Handover

The T2 digest run is open item O-1. To carry it out in a follow-up docs PR:

1. Fill both digests above and in `../P35-OFFLINE.md` from the CTO relay.
2. Run `../P35-OFFLINE.md` Step 1: fetch the bundles, confirm the digests,
   record the plan id, version and `semantic_hash`, apply the offline gate, and
   take the plan's exact namespaces.
3. Run `p35/offline_qualify.sh` on the two bundles. It exits 0 only when the
   admission, identity and store checks all pass.
4. Fill the "P3-5 plan" receipt table and the plan artifact digest in
   Step 3, then publish through `PR_REMEDIATE=1 make pr`.

## Acceptance

- The plan is validated against Memory 3.4.10, and two dry runs produce
  identical results with no hosted write.
- The governed-runner requirements are listed with file:line.
- All checks are green at the live head, and `mergeable_state` is neither
  behind nor blocked.

## Change

| Path | What |
|---|---|
| `docs/campaigns/meta-topo-mem-act/P35-OFFLINE.md` | Procedure, receipts and runner requirements |
| `docs/campaigns/meta-topo-mem-act/p35/offline_qualify.sh` | The offline qualification: two preflights on a scratch store, then normalized compare and store check |
| `docs/campaigns/meta-topo-mem-act/p35/rehearsal-fixture-summary.txt` | The tooling rehearsal on Memory's own fixture. The second block is a negative control in which every eligible intent is refused and the gate fails. |
| `docs/campaigns/meta-topo-mem-act/lanes/P35-OFFLINE.md` | This spec |

Docs and one campaign script. There is no change to source, workflow,
configuration or tests.

## Decisions (lane-local)

- **Validation against 3.4.10 is Memory's own preflight.** No second validator
  is written: preflight is the ingest contract
  (`docs/TOPOLOGY_PUBLICATION_ADMISSION.md:82-90`).
- **"Identical result" excludes two fields:** `memory_receipt_id` (a UUID per
  call) and `created_at` (wall clock). Both vary by design and carry no
  admission outcome. The unnormalized digests are reported too.
- **"No hosted write" is shown three ways:**
  - `env -i` with no remote URL or credential;
  - no `--apply`;
  - `l9-memory stats` identical before and after.
- **The runner gap is reported, not worked around.** l9-deploy has no job for
  this command at `5735362b`. It is a CTO-QUESTION.

## Evidence

- The l9-deploy runner search came from a read-only helper subagent. The
  builder confirmed the `deploy-dispatch.yml` lines and the absence of
  `ingest-topology-plan` in l9-deploy directly.
- Rehearsal receipt: `p35/rehearsal-fixture-summary.txt`.
