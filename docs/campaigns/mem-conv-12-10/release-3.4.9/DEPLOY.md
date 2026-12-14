# l9-graphite-memory 3.4.9 — deploy, migration and rollback

Campaign mem-conv-12-10, lane MEM-REL-PREP-349. This is the operator's runbook for 3.4.9. Nothing in it has been
run. Every step that changes the hosted service, a tag, a secret or a protected file is the operator's, or needs the
operator's explicit APPROVED line. The steps run in this order: each depends on the one before it.

| # | Step | Who | Why here |
|---|---|---|---|
| 1 | Restart `l9-graphiti-memory-app-1` on C1. | Operator | The hosted 3.4.8 MCP is hung (2026-12-12). Nothing later can reach it until it answers. |
| 2 | Drain the six B-332 `pr-publish` relay entries **on 3.4.8**. | Operator / Cursor-Governance relay | They were queued by hooks that do not send `repository`. 3.4.8 admits them. 3.4.9 refuses writes without `repository` (ADR-111), so they must land before the deploy or they are lost. |
| 3 | CG#2059 (CG-ORG-NS) merged and activated in the governance SSOT. | Cursor-Governance owner | It makes the governance hooks and clients send `repository`. Without it, every hook write fails on 3.4.9. |
| 4 | Confirm the P1–P4 carriers already applied in this preparation (`CARRIER_EDITS.md`). | Operator approves; CTO merges this preparation | Those carrier edits are already on this head, the deployment-profile test is green, and `.l9/deployment.yaml` admits only `refs/tags/v3.4.9`. |
| 5 | Merge the real receipt `docs/receipts/l9-memory-release-3.4.9.md`. | Decision owner | The merge is the admission (ADR-094) and starts `release.yml` → `publish.yml` → the container release (#329). The receipt names the commit from step 4 and digests rebuilt there (the rehearsal method is in `REHEARSAL.md`). |
| 6 | `l9-deploy` deploy of the 3.4.9 image. | Operator (l9-deploy) | Its startup probe (`/readyz`, 24 attempts) and automatic rollback apply (`.l9/deployment.yaml`). |
| 7 | Apply the ADR-111 grant values in Infisical, then redeploy. | Operator | ADR-111 § Grants (lines 166–209 at `b3212302`; the brief cites the earlier 140–182) gives `L9_MEMORY_OAUTH_GRANTS_JSON` for subject `google-oauth2\|109720409360060239454` and the `l9-memory-hooks` entry of `L9_MEMORY_HOOK_PRINCIPALS_JSON`. Until then `quantum-l9` grants nothing, and agents keep writing their per-repository namespaces with `repository`. |
| 8 | Verify (below). | Operator or CTO | Every check must pass before the release is called deployed. |
| 9 | Optional: migration dry run, then apply on operator instruction. | Operator | `tools/migrate_org_namespace.py` runs on the MAINTAIN path; dry run by default (below). |
| 10 | Optional: `CREATE EXTENSION pg_trgm`, then restart. | Operator (database) | The trigram indexes are created only where the extension exists (#337). |

## Step 8 — verification

| Check | Pass condition |
|---|---|
| Version | `GET /readyz` returns 200 with `"package_version": "3.4.9"` (`public_probe.py` `public_readiness`); the image label `org.opencontainers.image.version` reads `3.4.9`. |
| Health | Connector `memory.health` answers in under 5 s. A 3.4.8-style hang shows here as a timeout. |
| Write without `repository` | `memory.write_agent` with no `repository` is refused with `memory.write_agent requires repository (owner/name, …)`. Use `dry_run: true`. |
| Write with `repository` | `memory.write_agent` with `repository: Quantum-L9/l9-graphiti-memory` is admitted. Use `dry_run: true`, unless a real record is wanted. |

After step 7, a write to `quantum-l9` must also be admitted for the operator subject and the hook principal.

## Step 9 — migration (optional)

1. Dry run: `python tools/migrate_org_namespace.py` (the default is dry run). Read the report. Every record gets one
   disposition, and the run is complete only when all are `migrated`, `already_migrated` or `excluded`. Exit codes:
   0 complete, 2 incomplete (including an unresolved correction), 1 setup error.
2. Apply, only on the operator's instruction, with the tool's apply flag. A re-run is idempotent. A partial run
   resumes. Corrections are rebound to their original's copy.

Legacy records are never retired or changed by the tool.

## Rollback

1. Redeploy the 3.4.8 image **by digest** through `l9-deploy`. `.l9/deployment.yaml` at 3.4.8 admits
   `refs/tags/v3.4.8`, and l9-deploy's automatic rollback uses the previous sealed release when the deploy itself
   fails.
2. Revert the ADR-111 grant values in Infisical to their pre-step-7 values, and redeploy.
3. Data:
   - Legacy per-repository namespaces are untouched by 3.4.9 and by the migration tool, so 3.4.8 reads them as before.
   - Records written in `quantum-l9` after step 7 stay in the store. 3.4.8 does not read that namespace.
   - The `pg_trgm` indexes, if built, are ordinary indexes that 3.4.8 ignores.
4. Writes made on 3.4.9 carry `provenance.repository`. 3.4.8's `Provenance` model already has that field
   (`contracts/evidence.py`, `repository: str | None`), and no stored-record contract changed after 3.4.8 (only
   request and receipt models did), so 3.4.8 reads every record 3.4.9 wrote. `MEMORY_SCHEMA_VERSION` stays 2.2.0.

PyPI files and the `v3.4.9` tag are immutable. A rollback never deletes or moves them. A corrected release is 3.4.10.
