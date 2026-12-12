# ADR-111: Organization Namespace

<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/adr/ADR-111-organization-namespace.md
layer: adr
owner: memory-control-plane
status: accepted
version: 1.0.0
updated: 2026-12-12
/L9_META -->

**Date:** 2026-12-11
**Decision owner:** Quantum-L9 memory architecture
**Applies to:** `memory.write_agent`, `memory.write_governed`, `memory.ingest`,
`memory.close`, `memory.search` and `memory.hydrate` in
`Quantum-L9/l9-graphiti-memory`; the read scope of `MemoryService`; the
operator grant values `L9_MEMORY_OAUTH_GRANTS_JSON` and
`L9_MEMORY_HOOK_PRINCIPALS_JSON`.
**Campaign:** mem-conv-12-10, lane MEM-ORG-NS
(`docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS.md`), 3.4.9 batch items A and D.
**Amends:** ADR-006 (namespace as the write unit; "use one global namespace"
listed as an alternative) and ADR-107 (`@l9-repositories` as the grant unit of
agent and hook memory).

## Status

**Status: Accepted (2026-12-12).** The Memory owner accepted it by merging
#332 to `main` (squash `28e89954`). That pull request carries the code, the
tests and the migration tool this ADR describes; #333, merged into #332's
branch, carries its validation-evidence declarations.

## Context

Operator rulings, typed in the master session on 2026-12-11 (verbatim):

> "I feel like namespace should be the org. And get added once. Then repos get
> treated like you said."

> "What else needs a fix before redeploy and rerelease I'm tired of fixing in
> tiny increments you can do a deep probe and diagnostic now then a bound
> repair"

Evidence at `main` `07e93608`:

- A hook principal's hosted search on 3.4.8 is refused whole:
  `-32010 principal 'hook-surface:claude-code:client:af0dd8fc884f' is not
  authorized to read 'l9-workspace'`. Cursor-Governance adds the shared fan-in
  namespace, the hook grant is `["@l9-repositories"]`, and
  `MemoryService._authorized_search_namespaces` (memory_service.py:1426-1438)
  called `NamespacePolicy.require` on every requested namespace, so one
  unauthorized namespace failed the whole request.
- `provenance.repository` exists on the record contract
  (`contracts/evidence.py` `Provenance.repository`) and is `null` on every
  agent-lane record: the MCP write path never set it (for example records
  `3d760cdd`, `95e3fe00`, `958ce2a0`).
- 418 records exist in the hosted store across per-repository namespaces
  (`l9-graphiti-memory`, `cursor-governance`, `l9-constellation-topology`,
  `l9-meta-injector`, `l9-deploy`, …). Each repository a session touches has
  to be granted, resolved and fanned in separately.

## Decision

a. **One organization namespace.** Agent and hook memory is written to
   `quantum-l9`, equal to `tenant_id` (`authz/org_namespace.py`
   `ORG_NAMESPACE`). Repository identity moves to `provenance.repository`
   (`owner/name`). It is **required** on the agent lane (`memory.write_agent`,
   `memory.write_governed`) and on the hook lane's writes (`memory.ingest`,
   `memory.close`). A call without it is refused before anything is read:
   `<tool> requires repository (owner/name, for example
   Quantum-L9/l9-graphiti-memory) …`. A GitHub URL or SSH remote is reduced to
   `owner/name`; anything else is refused (`contracts/requests.py`
   `require_repository`). `memory.ingest_governed_candidate` already requires
   `source.repository` in its contract, and the service now stamps it as
   `provenance.repository`. Local operator CLI writes, which call
   `MemoryService` in-process, do not require it. The remote `l9-memory write`
   and `close` go through the hosted door, so they send `repository`: from
   `--repository` when given, otherwise from the corpus member that owns the
   resolved namespace. When neither resolves, they refuse client-side with the
   same message. The namespace argument stays
   required on writes: the grant, not the server, decides where a record may
   land.
b. **Repository is a filter and a ranking boost.**
   - `repository` (owner/name) is an optional selector on `memory.search` and
     `memory.hydrate`. Only records whose `provenance.repository` equals it
     are returned. The planner applies it to the store window and to every
     projection hit (`retrieval/planner.py` `_matches_selectors`). Like tags,
     it exempts a selected record from the relevance cut.
   - `prefer_repository` is the caller's own repository. It filters nothing:
     a record about that repository gets `ScoreFactors.repository = 1.0`, and
     `RankingPolicy.repository_boost` (0.05, validated within [0, 0.25]) is
     added to the weighted total, then clamped to 1.0.
   - The five weights still sum to 1.0, so a record that does not match
     scores exactly as before.
   - Either field moves a request to search-selector canonicalization v4
     (the v3 identity shape plus both fields). The server now advertises v4.
   - The ranking policy is `memory-ranking/v3`.
   - The stores do not index `provenance.repository`. A match beyond a full
     recency window is therefore reported through the existing
     truncated-window path (ADR-039 amendment), never silently lost. A
     store-side prefilter is left to the store owner (lane MEM-PG-PREFILTER).
c. **Default scope.** A search or hydrate that names no namespace covers the
   organization namespace, the caller's concrete read grants (the previous
   default) and the legacy per-repository namespaces the caller may read.
   `namespaces` is no longer required in the `memory.search` and
   `memory.hydrate` input schemas.
d. **Topology stays separate.** `l9.constellation/*` stays its own namespace
   family: high-volume Topology publications with their own ADR-078
   provenance chain. The same principals read it through grant patterns.
e. **Filter-and-report.** A multi-namespace read searches the authorized
   subset. `SearchReceipt.namespaces_refused` and
   `HydrationResult.namespaces_refused` list every requested namespace that was
   refused, and `HydrationResult.namespaces_authorized` lists what was read. A
   read is refused only when no namespace at all is authorized, and the error
   names every refused namespace. The hook envelope path checks operations
   only, so this one change covers both doors.
f. **Legacy alias.** A read on the organization namespace also reads the
   legacy per-repository namespaces the caller may read, until the one-time
   migration moves them. The legacy set is the verified repository corpus
   projection (`RepositoryCorpus.namespaces(current_only=False)`, excluding the
   organization namespace and `l9.constellation/*`), each filtered through
   `NamespacePolicy` READ. The alias never widens a grant (L9-AUTH-001): a
   legacy namespace the caller may not read is not read, and is not reported
   either because the caller did not name it. When the projection is
   unusable, the read still serves the named namespaces and carries a
   `legacy_alias_unavailable: …` warning, never a silent narrowing
   (L9-UNKNOWN-001).

   **Migration tool:** `tools/migrate_org_namespace.py` runs on the operator
   MAINTAIN path through `MemoryService.maintain_write`. It is a dry run by
   default and reports per-namespace counts. `--apply` writes one copy per
   active legacy record into `quantum-l9`. Each copy carries
   `provenance.repository` from the corpus projection, or keeps the one it
   already names. Its operation identity is `org-migration:<record id>`, so a
   re-run is idempotent. It records `metadata.migrated_from`. Copies carry no
   `supersedes` and never reference a legacy record, because supersession never
   crosses a namespace (ADR-008). A namespace the corpus does not map is
   excluded and counted, never guessed. Legacy records are not retired by this
   tool. It is not run against production by this change.

   **Correction records (MEM-CONV-341, supersedes the MEM-ORG-NS-FIXES note).**
   A correction keeps its meaning in `quantum-l9`. Records migrate in
   dependency order (`recorded_at`, then id; a correction always names an
   older record). The original is copied first and its destination id is
   recorded. The correction is then admitted through `MemoryService` in the
   same namespace with `corrects:<destination copy id>` and that copy in its
   `references`, so `services/corrections.py` (`validate_correction`,
   `corrected_record_ids`) applies unchanged and an org-only reader ranks the
   correction ahead of the obsolete copy. The source ids stay in
   `metadata.migrated_from.corrects`. A correction whose original has no copy
   in `quantum-l9` (absent, not active, or refused in this run) is not written:
   it is reported `unresolved_dependency`, and a later run resumes it once its
   original is copied.

   Every record gets one disposition: `migrated`, `already_migrated`,
   `excluded`, `refused`, `rejected`, `quarantined` or
   `unresolved_dependency`. The run is complete only when every record is
   `migrated`, `already_migrated` or `excluded` and every namespace was
   readable. The tool exits 0 when complete, 2 when incomplete (including a dry
   run that would leave a dependency unresolved) and 1 on an error before a
   report exists. The JSON report, the text report and the exit code carry the
   same verdict, and an error detail is the exception type plus a bounded
   message, never record content.

### Grants

One entry per principal. The final values for the operator (the PR body
carries the same JSON):

`L9_MEMORY_OAUTH_GRANTS_JSON`, operator subject
`google-oauth2|109720409360060239454` (CTO answer M-ANS-MEM-79; keep the
entry's current `roles` unchanged if it has any):

```json
{"google-oauth2|109720409360060239454": {
  "read_namespaces": ["quantum-l9", "l9.constellation/*", "@l9-repositories"],
  "write_namespaces": ["quantum-l9"],
  "promote_namespaces": ["quantum-l9"]}}
```

`promote_namespaces` is `["quantum-l9"]` because
`memory.synthesize_procedures` checks PROMOTE on the namespace it writes to. It
replaces any hand-applied promote grant on `@l9-repositories`.

`L9_MEMORY_HOOK_PRINCIPALS_JSON`, `l9-memory-hooks` entry (keyed by its client
id; every key other than `operations`, `read_namespaces` and
`write_namespaces` keeps its current value; shown with the documented
REMOTE_MCP_CONTRACT §2b values):

```json
{"<l9-memory-hooks client id>": {
  "surface": "claude-code",
  "operations": ["write", "ingest_candidate", "close", "hydrate", "search"],
  "record_classes": ["meta", "semantic", "episodic"],
  "max_records": 1, "max_bytes": 65536,
  "provenance_required": true,
  "read_namespaces": ["quantum-l9"],
  "write_namespaces": ["quantum-l9"]}}
```

`@l9-repositories` keeps loading and expanding exactly as ADR-107 defines for
one release, so the deployed grants do not break before the operator applies
these values. It does not grant `quantum-l9`. Until the new values are
applied, agents keep writing their per-repository namespaces, now with
`repository`. In the OAuth value above the token remains only as the legacy
read alias for one release, and it is removed with the legacy namespaces after
the migration.

## Alternatives Considered

- Keep per-repository namespaces and add the hook grant for `l9-workspace`.
- Make the organization namespace implicit: the server picks it whatever the
  caller names.
- Let a READ grant on `quantum-l9` imply READ on every legacy namespace.
- Re-key existing records in place (change their namespace in the store).

## Rejected Alternatives

- Adding `l9-workspace` to the hook grant treats the symptom: the next shared
  namespace a client fans in fails the whole read again.
- An implicit server-chosen namespace makes the request argument meaningless
  and moves the decision away from the grant.
- READ on `quantum-l9` implying READ on legacy namespaces would let a
  component widen its own authority (L9-AUTH-001). The legacy alias reads only
  what the policy already allows.
- Re-keying in place mutates canonical records and their digests. It breaks
  the append-only audit and the phase-lock snapshot digests (ADR-079). Copying
  under MAINTAIN, with `migrated_from`, keeps both.

## Invariants

- Every namespace a read searches passed `NamespacePolicy` READ for the
  principal.
- A read names every requested namespace it refused; it is refused whole only
  when none is authorized.
- An agent-lane or hook-lane write without `repository` is never admitted.
- The legacy alias is read-only; no write ever targets a legacy namespace
  because of it.
- A migration copy is idempotent per source record.

## Consequences

Positive: one grant per principal, one namespace to resolve, and records that
say which repository they are about. A shared fan-in namespace no longer
fails a whole read.

Negative: callers must send `repository` on every agent-lane and hook-lane
write. Cursor-Governance's hook client and agent write builder must add it
before this release is deployed, or their writes are refused
(CG lane CG-ORG-NS). Until the migration runs, reads fan in the legacy
namespaces.

## Security Impact

No grant is widened. Filter-and-report reveals a refused namespace's name
only when the caller named it itself. The repository value is
caller-asserted provenance, like `source_id`, not an authority claim: it
selects and ranks, it never authorizes.

## Migration Impact

- Clients: add `repository` to `memory.write_agent`, `memory.write_governed`,
  `memory.ingest` and `memory.close` arguments. `namespaces` may be omitted on
  search and hydrate. Receipts gain `namespaces_refused` (and hydrate
  `namespaces_authorized`); both default to empty, so older clients parse them.
- Operator: apply the two grant values above, redeploy, then run
  `tools/migrate_org_namespace.py` as a dry run and, on instruction, with
  `--apply`.

## Validation Requirements

`tests/unit/test_org_namespace.py`:

- a write without `repository` is refused on `memory.write_agent`,
  `memory.ingest` and `memory.write_governed`, and on `memory.close`;
- with it, the record lands in `quantum-l9` carrying `provenance.repository`;
- a read naming no namespace covers `quantum-l9` and the readable legacy
  namespaces;
- one authorized and one unauthorized namespace are served and reported;
- a read with no authorized namespace is refused;
- an unusable legacy projection is reported as a warning;
- the hook principal, with the proposed grant values, searches, hydrates,
  writes and closes in `quantum-l9`;
- the proposed OAuth grant loads;
- the migration dry run counts and writes nothing; `--apply` copies with
  `repository`, is idempotent, and needs MAINTAIN on `quantum-l9`;
- the `repository` selector returns only that repository, on search and
  hydrate, even without a query-token match;
- `prefer_repository` ranks that repository first by exactly the boost and
  filters nothing; the boost is bounded and the policy versioned;
- a governed candidate's `source.repository` reaches `provenance.repository`;
- the remote CLI uses `--repository`, derives it from the corpus, or refuses.

`tests/unit/test_search_request_identity.py` binds both new fields under v4.

## Rollback Conditions

Revert this change and restore the previous grant values. Records written to
`quantum-l9` stay readable by any principal granted it. Migration copies are
separate records and can be archived under MAINTAIN without touching the
legacy originals.

## Supersedes / Superseded By

Amends ADR-006 (namespace as the unit of agent and hook memory) and ADR-107
(`@l9-repositories` as the agent and hook grant unit; the token stays for one
release). No later ADR supersedes this decision as of 2026-12-11.
