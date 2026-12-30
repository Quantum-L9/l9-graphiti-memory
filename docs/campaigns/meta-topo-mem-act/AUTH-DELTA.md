# AUTH-DELTA — the smallest authorization delta for this account

Campaign meta-topo-mem-act, master directive MC-A317 items 2 and 3, Founder
rulings FD-1 and FD-2. CTO session_013kCcgNL9XYYGMqHLiZe3DR. Lane spec:
[`lanes/AUTH-DELTA.md`](lanes/AUTH-DELTA.md).

> **2026-12-30: rows 4 and 7 are no longer needed.** CEG owns current-state facts and their lifecycle (Founder decision, CEG-DN-D1 Option C),
> so no Topology publication is applied to hosted Memory. See ADR-078 and ADR-095, amendments of that date.
> They existed only for that publication. The text below is kept as written.

This document proposes nothing that is applied. It changes no grant, secret,
deployment or namespace. FD-1 and FD-2 authorize no new grant, redeploy or
migration, so every row below is a candidate for the Founder's decision.
Secret names appear here. Secret values never do. The prior account's OAuth
subject is not repeated, reused or proposed.

## Pinned sources

| Short | Repository | Commit |
|---|---|---|
| M | `Quantum-L9/l9-graphiti-memory` | `cdcd735e48e38646232d62beb25e8224fd4afe7a` (Memory 3.4.10, `pyproject.toml:17`) |
| CG | `Quantum-L9/Cursor-Governance` | `6067eef5147649605b66a5136b0318c84c37e1d2` |
| T | `Quantum-L9/l9-constellation-topology` | `1f3837780cdbffacb46dab2092cb2db2d0c54801` |
| D | `Quantum-L9/l9-deploy` | `5735362b63ed761b06a3f2a3a9cc2c8a4682f823` |

`M:docs/adr/ADR-111-organization-namespace.md` and `M:src/l9_graphite_memory/authz/*`
are byte-identical between `b3212302` (the brief's pin) and `cdcd735e`
(`git diff --stat b3212302 cdcd735e` lists neither path). `release-3.4.9/DEPLOY.md`
did not exist at `b3212302`, so every citation uses `cdcd735e`.

## What "existing" means here

The live grant values are kept in Infisical `l9-graphite-memory` `prod`
(`M:RUNBOOK.md:322-334`, the grants row at `:329`). This lane does not read secret values. "Existing"
therefore means what the repository records. Two consequences:

- Every live value is **UNKNOWN**.
- The only live observation in the repository is dated 2026-12-12. In it the
  prior operator subject was refused a read of `quantum-l9`
  (`M:docs/campaigns/mem-conv-12-10/evidence/LIFECYCLE-WITNESS-20261212T030848Z.md:28`).
  So the ADR-111 grant values had not been applied at that time. Whether they
  have been applied since is UNKNOWN.

## How Memory decides

| Rule | Evidence |
|---|---|
| An OAuth grant is keyed by the verified token `sub`. It holds only `roles`, `read_namespaces`, `write_namespaces` and `promote_namespaces`. It has no maintain field, and `is_admin` stops startup. | `M:src/l9_graphite_memory/authz/oauth.py:550-606` |
| A subject with no grant entry authenticates but holds no namespace. | `M:src/l9_graphite_memory/authz/oauth.py:813-817`, `:827` |
| An OAuth write needs an operator actor binding for the exact pair of subject and client id (`L9_MEMORY_OAUTH_ACTORS_JSON`). Without one, every OAuth write is refused. | `M:docs/adr/ADR-103-oauth-actor-binding-and-user-subjects.md:58-75`, `:209-211`; `M:.l9/deployment.yaml:46-51` |
| Each action checks its own grant list. | `M:src/l9_graphite_memory/authz/policy.py:32-45`, `:106-117` |
| A write (`memory.write_agent`, and `memory.record_reuse`, which writes a META record) needs WRITE on the namespace. | `M:src/l9_graphite_memory/services/memory_service.py:524-527`; `M:src/l9_graphite_memory/services/generated_data.py:279-320` |
| `memory.phase_lock` needs WRITE. | `M:src/l9_graphite_memory/services/memory_service.py:1837-1838` |
| `memory.promote` and `memory.synthesize_procedures` need PROMOTE. | `M:src/l9_graphite_memory/services/memory_service.py:1903-1907`; `M:src/l9_graphite_memory/mcp_tools.py:1510-1512` |
| A read of `quantum-l9` also searches the legacy per-repository namespaces, but only those the caller may READ. It never widens a grant. | `M:src/l9_graphite_memory/authz/org_namespace.py:1-20`, `:105-147` |
| Topology publications stay in `l9.constellation/*`, apart from `quantum-l9`. | `M:src/l9_graphite_memory/authz/org_namespace.py:38-39`, `:53-58` |
| `l9-memory ingest-topology-plan` acts as the runtime's local principal, built from `L9_MEMORY_LOCAL_*_NAMESPACES`. It never acts as an OAuth subject, and it never takes the principal from the plan. | `M:src/l9_graphite_memory/cli.py:1232-1249`; `M:src/l9_graphite_memory/runtime.py:455-476`; `M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:111-115` |

## The delta

The three outcomes are kept separate:

- **a**: agent connector availability for this account;
- **b**: hosted Topology ingestion P3-5, which runs through the governed deployment runner;
- **c**: cross-principal consumption.

| # | Principal | Operation | Namespace | Existing | Proposed | Why needed | Unblocks |
|---|---|---|---|---|---|---|---|
| 1 | This account's new OAuth subject (determined as in § OAuth subject) | READ: `memory.hydrate`, `memory.search`, `memory.get` | `quantum-l9` | None for this subject. Grants are keyed by `sub` (`M:…/authz/oauth.py:550-567`). The only recorded entry is the prior account's (`M:docs/adr/ADR-111-organization-namespace.md:171-179`). Live: UNKNOWN. | `read_namespaces` contains `"quantum-l9"` | The connector's hydrate and search on the organization namespace (`M:…/authz/org_namespace.py:105-142`). | a |
| 2 | Same subject | WRITE: `memory.write_agent`, `memory.record_reuse`, `memory.phase_lock` | `quantum-l9` | None for this subject. Live: UNKNOWN. | `write_namespaces: ["quantum-l9"]` | Agent writes go to the organization namespace (`M:docs/adr/ADR-111-organization-namespace.md:176-178`; `M:…/services/memory_service.py:524-527`, `:1837-1838`). | a |
| 3 | Same subject, through client `vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ` (public client id of `claude-account-connector`, `M:docs/campaigns/Memory_Last_Mile_2026-12-01/PROOF_KIT.md:111`) | Actor binding in `L9_MEMORY_OAUTH_ACTORS_JSON` | n/a | None for this subject. Live: UNKNOWN. | `{"<new sub>": {"vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ": {"actor_ref": "l9.actor-registry/global@1#claude-code"}}}`, with the actor taken from `PROOF_KIT.md:111`. No `surface_ref`: it is optional (`ADR-103:58-75`), and the surface is not needed to admit a write. | Without the binding, rows 2 and 4 cannot write: every OAuth write is refused (`M:docs/adr/ADR-103-oauth-actor-binding-and-user-subjects.md:209-211`). | a |
| 4 | Same subject | READ | `l9.constellation/*` | None for this subject. The prior operator entry carries it (`ADR-111:177`). Live: UNKNOWN. | `read_namespaces` contains `"l9.constellation/*"` (read only) | P3-5 publications live in `l9.constellation/*` and are written by the runner's local principal (row 7). An agent consumes them only through a READ grant. A read of `quantum-l9` does not fan into them (`M:…/authz/org_namespace.py:53-58`). | c |
| 5 | Same subject | READ | `@l9-repositories` (legacy alias, ADR-107) | None for this subject. The prior operator entry carries it for one release (`ADR-111:177`, `:202-208`). Live: UNKNOWN. | `read_namespaces` contains `"@l9-repositories"` (read only) | Pre-migration records written by other principals stay in per-repository namespaces. A `quantum-l9` read reaches them only where the caller may READ each one (`M:…/authz/org_namespace.py:120-137`). The migration that would make this row unnecessary is not authorized (FD-1/FD-2). It is retired with the legacy namespaces (`M:docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS-FOLLOWUP.md:62-66`). | c |
| 6 | `l9-memory-hooks` hook principal (client credentials, keyed by its client id; unchanged by the account move) | READ and WRITE; `operations` `["write","ingest_candidate","close","hydrate","search"]` | `quantum-l9` | The ADR-111 value is recorded but was not applied as of 2026-12-12 (`ADR-111:186-200`; `MEM-ORG-NS-FOLLOWUP.md:44-48`; `release-3.4.9/DEPLOY.md:15`). Live: UNKNOWN. | Exactly the ADR-111 value. Nothing is added. | Hook-written records (session close, PR publish) and the agent's records then share one readable namespace in both directions (`ADR-111:186-200`). | c |
| 7 | Governed-runner local principal (`l9-memory` CLI on the runtime host; `L9_MEMORY_LOCAL_READ_NAMESPACES`, `L9_MEMORY_LOCAL_WRITE_NAMESPACES` for that one invocation) | WRITE and READ: `ingest-topology-plan` preflight, `--apply`, replay | The exact `l9.constellation/<Owner>/<repo>` namespaces the plan's eligible intents name, plus `l9.constellation/unscoped` if the plan uses it. P3-2 used `l9.constellation/Quantum-L9/l9-constellation-topology,l9.constellation/unscoped` (`T:docs/campaigns/meta-topo-mem-act/P3-2/run.sh:31`, `:157-160`). | None declared. `M:.l9/deployment.yaml:52-69` sets no `L9_MEMORY_LOCAL_*`. Without them the CLI principal is derived from the working directory's group and does not write `l9.constellation/*` (`M:src/l9_graphite_memory/runtime.py:470-499`). | A per-invocation environment on the runner, listing the plan's exact namespaces. It is not a glob and not a standing grant to any agent or OAuth subject. | P3-5 admits publications only under the local principal (`M:…/cli.py:1232-1249`; `T:docs/campaigns/meta-topo-mem-act/lanes/TOPO-FMT.md:72-75`). Without the plan's namespaces, every intent comes back `memory_rejected` (`M:docs/TOPOLOGY_PUBLICATION_ADMISSION.md:113-115`). | b |

**Row 7 has a runner gap.** As of `D@5735362b`, no workflow, job or CLI
subcommand in `l9-deploy` runs `l9-memory ingest-topology-plan` or any
arbitrary operation. The workflows are fixed-purpose: `deploy-dispatch`,
`deploy-manual`, `promote`, `rollback`, `backup` and similar, and
`deploy-dispatch.yml` runs only `l9-deploy deploy`. The P3-5 route exists
only as a plan (`T:…/lanes/TOPO-FMT.md:70-94`). Lane P35-OFFLINE carries this
as its blocker. It does not change the grant: whatever runs the command needs
exactly row 7.

### Proposed values in one place

The subject below is a placeholder, never a guess.

```json
{"L9_MEMORY_OAUTH_GRANTS_JSON": {"<new sub>": {
   "read_namespaces": ["quantum-l9", "l9.constellation/*", "@l9-repositories"],
   "write_namespaces": ["quantum-l9"]}},
 "L9_MEMORY_OAUTH_ACTORS_JSON": {"<new sub>": {
   "vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ": {
     "actor_ref": "l9.actor-registry/global@1#claude-code"}}}}
```

The `l9-memory-hooks` entry of `L9_MEMORY_HOOK_PRINCIPALS_JSON` is exactly
ADR-111:191-200. The runner's per-invocation `L9_MEMORY_LOCAL_*_NAMESPACES`
are set as in row 7.

## Dropped grants

| Dropped | Why it is not strictly required | Cost of dropping it |
|---|---|---|
| `promote_namespaces: ["quantum-l9"]` for the new subject (ADR-111:179-184 gives it to the prior operator entry) | None of outcomes a, b or c needs PROMOTE. Hydrate, search, write and record_reuse do not check it (§ How Memory decides). | `memory.synthesize_procedures` and `memory.promote` are refused for this subject (`M:…/mcp_tools.py:1510-1512`; `M:…/services/memory_service.py:1907`). The lane-close step "memory_synthesize_procedures" in the swarm child prompt cannot run on this account until PROMOTE is granted. Recorded here as a known consequence, not worked around. |
| WRITE or PROMOTE on `@l9-repositories` | ADR-111 moves agent writes to `quantum-l9`. The legacy namespaces are a read alias only (`ADR-111:202-208`). | None. |
| WRITE on `l9.constellation/*` for any agent or OAuth subject | P3-5 runs under the runner's local principal (row 7), not under an agent grant (FD ruling; `T:…/TOPO-FMT.md:72-75`; `M:…/cli.py:1232-1249`). | None. |
| `l9.constellation/*` as a glob in row 7 | The plan names its namespaces, so the exact list suffices. A glob would let one invocation write any Topology namespace (`M:…/authz/policy.py:47-67`: `*` matches across `/`). | None. |
| MAINTAIN on anything | The organization migration is the only MAINTAIN user here (`M:…/services/memory_service.py:529-539`), and FD-1/FD-2 do not authorize it. OAuth grants carry no maintain field at all (`M:…/authz/oauth.py:561-566`). | Legacy records stay where they are and are read through row 5. |
| `roles` for the new subject | No check in outcomes a, b or c reads a role. | None. |
| Any change to the prior account's entries | Out of scope. This delta adds; it removes nothing. Whether and when the prior subject's entry is retired is the Founder's decision. | None. |
| `hydrate` in Cursor-Governance's `claude-session-start` hook envelope (`CG:ops/config/memory-hook-envelopes.json:39-48`, which admits `resolve`, `health`, `capabilities` only) | It is a client-side narrowing in Cursor-Governance, not a Memory grant. The account move does not need it. | SessionStart keeps reporting `hydrate=skipped`. Agents hydrate on demand through the connector (row 1). |

## OAuth subject

| Question | Answer | Evidence |
|---|---|---|
| Issuer | `https://quantum-ai-partners.us.auth0.com/`, compared with `iss` character for character | `M:.l9/deployment.yaml:56`; `M:src/l9_graphite_memory/authz/oauth.py:476-490`; `M:docs/REMOTE_MCP_CONTRACT.md:198` |
| Claim | `sub`, required. It must be a user token: client-credentials signals, an `@clients` suffix, `sub` equal to `azp`, or a non-`user` `sub_profile` are refused. | `M:…/authz/oauth.py:444-446`, `:484`, `:517-547`; `M:docs/REMOTE_MCP_CONTRACT.md:200-201` |
| Artifact it appears in | The access token that the tenant issues to client `vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ` for audience `https://memory.quantumaipartners.com/mcp`, after the Auth0 login the connector starts | `M:docs/REMOTE_MCP_CONTRACT.md:199`; `M:docs/campaigns/Memory_Last_Mile_2026-12-01/PROOF_KIT.md:111`, `:177-191` |
| Whose identity it is | The identity chosen at the Auth0 login (the Auth0 connection), not the claude.ai account as such. The prior subject had the form `<connection>\|<id>`. | `M:docs/adr/ADR-111-organization-namespace.md:172` |
| Does Memory record it anywhere readable? | No. The server logs a subject only as a 12-hex fingerprint. It names the subject in clear only inside the refusal it returns to the calling client. | `M:…/authz/oauth.py:242-246`, `:459-463`, `:587`; `M:…/authz/policy.py:113-116`; `M:…/authz/org_namespace.py:139-142`; observed in `LIFECYCLE-WITNESS-20261212T030848Z.md:28` |

### Can it be determined without enabling the claude.ai L9-Memory connector?

**No, not by an agent, and not with certainty by anyone, without a token from
the tenant.**

- The subject exists only in a token the tenant issues after a login.
- Memory never stores or logs it in clear (above).
- Agents hold no Auth0 credential.

Two narrower routes exist. Neither yields a verified subject without a token.

1. **Login through another registered client of the same tenant**, for example
   `cursor-native` or `codex-native` (`PROOF_KIT.md:112-115`). It issues a
   token with the same `sub` for the same Auth0 identity. A read call with no
   grant then returns the refusal naming the subject (`policy.py:113-116`).
   This avoids the claude.ai connector, but it still enables another MCP client
   of the same door. It writes nothing.
2. **The Auth0 Management API**, read by the Founder: the user's `user_id`.
   - It requires that the identity already has a user record in the tenant.
     When the tenant creates that record is not stated in the vendor pages
     read: UNKNOWN.
   - It requires a Management credential with a users-read scope. The
     runbook's Management application lists `create:clients`,
     `create:client_grants` and `read:clients` only (`M:RUNBOOK.md:390-392`).
     Whether it can read users is UNKNOWN.
   - The vendor pages read for this lane (Auth0 "Identify users" and "JSON Web
     Token claims", fetched 2026-12-15) do not state that an access token's
     `sub` equals `user_id`. That equality is UNKNOWN until it is checked
     against one real token.

**Recommended determination, with no hosted write:**

1. The Founder connects the connector, completing the Auth0 login with the
   identity meant for this account.
2. An agent calls one read, for example `memory_search` on `quantum-l9`.
3. With no grant, the call is refused with
   `principal '<sub>' is not authorized to read 'quantum-l9'`
   (`org_namespace.py:139-142`).
4. That value is the key for rows 1-5. It is copied, never guessed.
