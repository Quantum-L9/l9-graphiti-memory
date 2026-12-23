# ADR-107: Derived L9 Repository Grant Token

**Date:** 2026-11-17
**Decision owner:** Quantum-L9 memory architecture. Source: the operator decisions of 2026-11-17 in campaign L9-ORG-MEMORY-SSOT-01, quoted here: "i want the list of org members in Quantum-L9/.github to be ssot and the one in l9-graphiti-memory a projection of that so all flows down Quantum-L9/.github", "if a repo is in the ORG it's to be included in memory", and "i want agents working in those repos to write to memory".
**Applies to:** `src/l9_graphite_memory/authz/derived_grants.py` and every principal grant model that calls it: `OAuthSubjectGrant`, `AgentDoorGrant`, `TokenPrincipalConfig` and `MemorySettings.local_*_namespaces`. Also the per-repository namespace in `repository_corpus.py`, `tools/authority/project_l9_repository_corpus.py`, `tools/authority/generate_group_registry.py` and both `group_registry.yaml` mirrors.

## Status

Proposed

The author of this change does not accept its own decision record. The
decision owner accepts it by merging this record on the default branch, and the
index status changes in that same merge.

## Context

The repository identities the organization holds are owned by
`Quantum-L9/.github` (`semantics/repository_registry.yaml`). ADR-096 binds that
registry's `l9.repository-view/memory-namespace-l9@1` view to this package as
the projection `repository_corpus.yaml`, verified by a receipt.

Write authority did not follow that projection. Each principal's namespaces
were a hand-typed list in operator data:

- `L9_MEMORY_OAUTH_GRANTS_JSON` per OAuth subject;
- `L9_MEMORY_AGENT_GRANTS_JSON` per signed agent;
- `L9_MEMORY_AUTH_TOKENS_JSON` per bearer token;
- `L9_MEMORY_LOCAL_*_NAMESPACES` for the local operator.

A repository the organization registered was therefore unwritable until someone
edited every one of those lists. The lists also drifted from the registry,
which is the second source of truth that ADR-096 forbids for membership.

ADR-083 decision 2 says registry membership grants nothing. That rule exists so
a *request* can never produce its own grant. It does not stop an operator from
writing, in trusted server-side configuration, a grant that refers to the
projected set by name.

## Decision

1. **One derived token, `@l9-repositories`.** It may appear as an entry in any
   principal's `read_namespaces`, `write_namespaces`, `promote_namespaces` or
   `maintain_namespaces`, or in the matching `local_*_namespaces` setting.
   It is expanded when the grant is loaded, by the one shared function
   `expand_namespace_grants` in `authz/derived_grants.py`. Every grant model
   calls that function from a field validator. No door expands it a second
   way.
2. **Expansion by action.**
   - Write, promote and maintain expand to the namespaces of corpus members
     whose lifecycle is `current`.
   - Read expands to every projected member: current, superseded and retired.
     This matches ADR-096's `historical_resolution_allowed`.
3. **Explicit entries stay.** The token is replaced in place by the sorted
   projected namespaces. Explicit entries beside it, including glob patterns,
   are kept, and the result is de-duplicated. A grant held today keeps every
   namespace it held: the effective grant is the token's set together with
   the explicit list.
4. **The namespace address is memory-owned.** A member's namespace is its
   registry `id`, except where the committed alias table in
   `repository_corpus_binding.yaml` (`namespace_binding.repository_aliases`)
   maps it. That table currently maps `dot-github` to `quantum-l9-github` and
   `l9-pr-repair` to `pr-repair`, preserving namespaces already written.

   The projector writes each member's `namespace` and the alias table's digest
   into the corpus. The loader recomputes both from the binding and refuses
   any disagreement. It also refuses a collision: two members with one
   namespace, or an alias target equal to another member's id.
5. **Fail closed, never empty.** A grant naming the token stops startup, and is
   never loaded as an empty set, when any of these holds:
   - the projection is missing or unreadable;
   - its digest does not match its receipt;
   - it is otherwise invalid;
   - it expands to no namespace for the requested action.

   An `@`-prefixed entry other than a known token is a configuration error. A
   grant that does not name the token never loads the projection.
6. **Hints follow the projection.** Both `group_registry.yaml` mirrors are
   generated, byte-identical, by `tools/authority/generate_group_registry.py`.
   - Each current or superseded corpus member gets an entry under its
     namespace. Its `remote_patterns` are the four exact forms of its
     coordinate. It gets no generated `path_hints`: the resolver matches path
     hints as substrings, so a bare directory name is not evidence of identity
     (the RECON-0 contract of 2026-10-12).
   - The memory-owned extras file `config/group_registry_extras.yaml` merges
     in today's hand-written hints, path hints included, and the repositories
     not yet projected. It cannot override a projected `github` coordinate.
   - Hints still grant nothing (ADR-083 decision 2).
7. **Registration alone still grants nothing.** A principal reaches a newly
   registered repository only if its operator-written grant already names
   `@l9-repositories` and a release carries the re-projection. No request
   field, hint or registry entry creates a grant.

## Alternatives Considered

- **Expand at request time in `NamespacePolicy`.** One call site, but a stale
  or broken projection would surface on one subject's request instead of at
  startup. It would also hide the effective grant from the receipt. Rejected
  for the fail-closed requirement.
- **A glob (`*`) grant.** It reaches every namespace, including non-repository
  and forbidden ones, and the campaign's non-goals exclude it.
- **Generate the hand lists in Infisical from the registry.** That keeps a
  second copy of the set in operator data and needs a secret write on every
  registration. It is the drift this decision removes.

## Rejected Alternatives

- **Treat corpus membership as an implicit grant.** That contradicts ADR-083
  decision 2 and L9-AUTH-001: authority would follow from registration with no
  operator statement.
- **Let a request name the token.** Rejected: a request is an address and never
  a claim (ADR-006, ADR-083).

## Invariants

- `INV-GRANT-TOKEN-01` `@l9-repositories` is expanded only by
  `expand_namespace_grants`, and only at grant load.
- `INV-GRANT-TOKEN-02` Write, promote and maintain expansion contains no member
  whose lifecycle is not `current`.
- `INV-GRANT-TOKEN-03` A token that cannot be expanded from a verified
  projection stops startup. It never yields an empty grant.
- `INV-GRANT-TOKEN-04` Explicit grant entries are preserved unchanged.
- `INV-GRANT-TOKEN-05` A namespace outside the expanded set and the explicit
  entries is refused exactly as before.
- `INV-GRANT-TOKEN-06` The alias table is the only mapping from registry id to
  namespace other than identity. It is committed and digest-bound in the
  projection.

## Consequences

Positive:

- Registering a repository in `.github` and releasing a re-projection grants
  it to every principal holding the token, with no grant-list edit.
- The hint registry stops drifting from the organization registry.

Negative:

- Every principal holding the token gains each newly registered current
  repository on the next release. That is the operator's stated intent.
- A broken projection now stops a server that names the token, rather than
  running on stale lists.

## Security Impact

The token widens a grant only to repositories `.github` classifies as `l9` and
`current`. Admin, `is_admin` and `*` grants are unchanged and still refused
over HTTP (ADR-098, ADR-100). The expansion is computed from a
receipt-verified, digest-bound package resource, never from request data or the
network. Rollback is an operator data change.

## Migration Impact

There is no store or schema change. Existing grants without the token load
byte-for-byte as before.

The operator migrates one principal at a time. In Infisical, replace a
subject's hand-typed list with `["@l9-repositories", <extras>]`, then redeploy
a release containing this change. `<extras>` is any namespace not in the
projection. RUNBOOK §OAuth grants shows the shape.

The corpus gains a per-member `namespace` field and a
`projection.namespace_aliases` digest. The loader accepts a corpus written
before this change and computes both from the binding. The next re-projection
writes them.

## Validation Requirements

- `tests/unit/test_derived_grants.py` covers:
  - expansion for each principal type (OAuth subject, signed agent, bearer
    token, local settings);
  - write excluding a non-`current` member;
  - read including it;
  - explicit entries preserved;
  - an unknown `@` token refused;
  - a missing, tampered or stale projection refused at load;
  - the alias mapping and alias collisions;
  - a subject holding the token admitted to `seo-bot`;
  - a non-member namespace refused.
- `tests/unit/test_repository_corpus_projector.py` runs the projector against
  the committed fixture registry, checks `--check`, and checks the aliases.
- `tests/unit/test_group_registry_generation.py` requires both mirrors to equal
  the generator's output.
- `bash scripts/validate_release.sh` must pass.

## Rollback Conditions

Replace `@l9-repositories` in every grant in operator data with the expanded
explicit namespace list (read: every projected member; write, promote and
maintain: the `current` members), then redeploy. The principal keeps the same
effective access and no longer depends on the projection. If the code must go,
or the service must roll back to a release older than this ADR, that same data
change comes first, then the revert or rollback.

Startup refusal is not a rollback or compatibility signal. A release without
this ADR, including a revert of `derived_grants.py` and its callers, has no
token validator: the grant models accept `@l9-repositories` as an ordinary
string and `NamespacePolicy` matches it with `fnmatchcase` as a literal pattern.
Such a server starts normally and denies the principal every repository the
token was meant to reach. It is never silently granted, but the loss of access
is silent too, so the expanded lists must be in place before the older code
runs. RUNBOOK §OAuth grants prints the expanded lists.

## Supersedes / Superseded By

Amends ADR-083 decision 2. Registry membership still grants nothing by itself.
A trusted server-side grant may name the projected set with
`@l9-repositories`, and it is expanded under decisions 2–5 here. Extends ADR-096
with a memory-owned per-repository namespace address and alias table.
Supersedes none.

## Amendment — canonical `dot-github`, legacy namespaces, derived namespaces (2026-11-20)

Operator decisions of 2026-11-20, mirrored from Cursor-Governance
(`ops/memory/namespace_context.py`, `ops/graphiti/group_registry.yaml`):

1. **`dot-github` is canonical.** Quantum-L9/.github writes under its registry
   id `dot-github`. Decision 4's alias `dot-github` → `quantum-l9-github` is
   removed from `namespace_binding.repository_aliases`; `l9-pr-repair` →
   `pr-repair` stays.
2. **Legacy namespaces are read-only.** The new memory-owned table
   `namespace_binding.repository_legacy_namespaces` (`dot-github:
   [quantum-l9-github]`) keeps records written under a former namespace
   readable. The loader attaches each list to its member; `@l9-repositories`
   in a read field expands to it, in a write, promote or maintain field never.
   The generated group registry carries it as the entry's
   `legacy_namespaces`, and `resolve_group` reports it as
   `legacy_group_ids`, which the unconfigured local principal may read but
   never write. Stored records are not moved or rewritten. The loader refuses a
   legacy namespace that is any member's namespace or registry id, names a
   repository outside the corpus, is claimed twice or is forbidden; the
   generator refuses one that is registered or forbidden.
3. **Every repository gets a namespace.** An unregistered checkout with an
   origin remote resolves, with method `derived_from_remote`, to its
   `owner/name` lowercased with every other run of characters one `-`, trimmed
   (`acme/My_Repo` → `acme-my-repo`), when that fits `^[a-z][a-z0-9-]{0,61}$`
   and is not a registered slug, a legacy namespace, the workspace namespace or
   a forbidden namespace. A registry match and an explicit namespace still win.
   A checkout without a usable remote keeps the existing read-only fallback.
   A derived namespace is an address the caller requests; the server's grants
   still decide (ADR-006, ADR-083).

The corpus projection and both registry mirrors are regenerated from
Quantum-L9/.github `main` with `tools/authority/project_l9_repository_corpus.py`
and `tools/authority/generate_group_registry.py`. The identity pin
`GLOBAL_IDENTITY_AUTHORITY_REVISION` is unchanged.

Rollback: restore the alias `dot-github: quantum-l9-github`, drop the legacy
table, regenerate the corpus and registry, and revert the resolver. Records
written under `dot-github` in the meantime stay in that namespace and need an
explicit grant to be read.

## Amendment — registration keeps earlier records readable; one open projection (2026-12-23)

Findings F-399-2, F-409-1 and F-409-2 of the 2026-12-23 pull request audit.

1. **The derived namespace becomes a read-only legacy namespace on
   registration.** Decision 3 of the 2026-11-20 amendment gives an unregistered
   checkout the namespace its origin remote derives to. When the projection
   later registers that repository, `resolve_group` returns the registered
   namespace and now also lists the derived one in `legacy_group_ids`, after
   the entry's declared legacy namespaces. The unconfigured local principal
   reads it and never writes it, under the same rule as decision 2 there. A
   derivation the registry reserves (a registered slug, a declared legacy
   namespace, the workspace namespace or a forbidden one) was never written
   under and is not listed. Configured grants are unaffected: `@l9-repositories`
   does not expand to a derived namespace, and hosted writes go to the
   organization namespace (ADR-111). Stored records are not moved or rewritten.
2. **A projection pull request opens only for a repository change.** The refresh
   job compares the regenerated corpus with the committed one without its
   `projection` block, and the parsed group registry
   (`tools/authority/corpus_projection_change.py`). A new authority revision
   that changes neither opens nothing, so the recorded `source_revision` may be
   older than Quantum-L9/.github `main` while the membership is current. The
   pull request names the repositories added, removed or changed, the grant
   effect and the rollback.
3. **At most one projection pull request stays open.** Every projection edits
   the same generated lines. After a refresh from `main`, the `retire` job
   closes the other open `automation/l9-repository-corpus-<revision>` pull
   requests. It never merges and never deletes a branch.

Rollback: revert the resolver change, the tool and the workflow jobs. No stored
data changes in either direction.
