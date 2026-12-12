# Lane MEM-ORG-NS-FOLLOWUP — ADR-111 acceptance, CHANGELOG, deployment readiness

Brief-SHA256: 824628d81118e00eaff06a67d92e4134328e1bf28a27511fb3fa593ef52f06f8 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-ORG-NS-FOLLOWUP: #332 is MERGED to main (squash 28e89954). Thank you.
Next, a small fix PR from a fresh worktree off origin/main via `PR_REMEDIATE=1 make pr` (no version change). Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS-FOLLOWUP.md.
1. ADR-111 status: if docs/adr/ADR-111-organization-namespace.md still reads "Proposed" on main, mark it Accepted with the date 2026-12-12 and the merge sha 28e89954, the same way ADR-039's amendment records acceptance. Keep tools/assurance/validate_adrs.py green.
2. CHANGELOG: under `## Unreleased`, add the #332 entry if absent: org namespace, required provenance.repository, filter-and-report, legacy alias, migration tool dry-run by default.
3. Deployment readiness, read-only: list every operator step ADR-111 requires at deploy. That covers the grant env values (ADR-111:140-182), whether the migration tool must run, and when `@l9-repositories` is retired. Report it verbatim in your status. Do not apply any of it.
Report `ready-to-merge #<n> <head>`. Merges go through the master with operator confirmation.
<!-- brief:end -->

## Lane decisions (builder)

- On `main` @ `28e89954`, ADR-111 read "Proposed". This lane marks it accepted
  in the same form as the ADR-039 amendment (`**Status: Accepted (date).**`
  plus where it shipped). The L9_META header becomes `status: accepted`,
  matching ADR-109.
- The CHANGELOG had no #332 entry under `## Unreleased`. No version changes.
- Deployment readiness is reported in the lane's CTO-STATUS and is not applied.
- Split (CTO ANSWER on the overlap gate, route 1: commit into the PR that owns
  the file). This PR carries only the ADR-111 status and this spec.
  - The two ADR-111 rows in `docs/adr/README.md` go into #336
    (MEM-OPEN-TRIAGE).
  - The CHANGELOG #332 entry is an OPEN row owned by this builder. It is
    published on top of `main` once the operator decides on #335, which holds
    `CHANGELOG.md` and is under the operator's own review.

## Deployment readiness (read-only, from ADR-111 at `28e89954`)

1. Before the release that carries ADR-111 deploys, Cursor-Governance's hook
   client and agent write builder must send `repository` (owner/name) on
   `memory.write_agent`, `memory.write_governed`, `memory.ingest` and
   `memory.close` (lane CG-ORG-NS). Without it those writes are refused.
2. In Infisical `l9-graphite-memory` `prod`, set `L9_MEMORY_OAUTH_GRANTS_JSON`
   for subject `google-oauth2|109720409360060239454` to:
   - read `["quantum-l9", "l9.constellation/*", "@l9-repositories"]`;
   - write `["quantum-l9"]`;
   - promote `["quantum-l9"]`;
   - `roles` kept as they are.
3. In the same project, in the `l9-memory-hooks` entry of
   `L9_MEMORY_HOOK_PRINCIPALS_JSON`:
   - set `operations` to `["write", "ingest_candidate", "close", "hydrate", "search"]`;
   - set `read_namespaces` and `write_namespaces` to `["quantum-l9"]`;
   - keep every other key at its live value.
4. Redeploy so the server reloads both variables. A grant change is an
   Infisical change, not a release.
5. The migration tool is not required for the deploy. A read of `quantum-l9`
   also reads, through the legacy alias, the per-repository namespaces the
   caller may read. So legacy records stay readable for any principal whose
   grant still covers them: the OAuth subject through `@l9-repositories`. The
   hook principal's new grant is `["quantum-l9"]` only, so it does not read
   legacy namespaces until the migration copies them. To make legacy history
   readable to the hook principal, run `tools/migrate_org_namespace.py`:
   - first as a dry run, which reports per-namespace counts and writes nothing;
   - then, on the operator's instruction, with `--apply`. The principal must
     READ each legacy namespace and MAINTAIN `quantum-l9`. The tool never runs
     against production on its own.
6. `@l9-repositories` stays for one release as the legacy read alias. It
   expands exactly as ADR-107 defines and does not grant `quantum-l9`. It is
   removed together with the legacy namespaces after the migration. That needs
   a later decision and change: removing the token from the OAuth read grant
   and retiring the legacy namespaces.
