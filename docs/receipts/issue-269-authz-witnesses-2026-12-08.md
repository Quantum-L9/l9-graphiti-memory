<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/receipts/issue-269-authz-witnesses-2026-12-08.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-08
/L9_META -->

# Issue #269: authorization witnesses (MEM-I6)

Campaign `memory-12-07-26`, lane MEM-I6 (`docs/campaigns/memory-12-07-26/lanes/MEM-I6.md`). Issue: memory#269.

Source examined: `main` at `c4ea7ac7`.

**This lane changes no `src/` file.** Every witness passed on unmodified source. The package's authorization realization already does what #269 needs. The refusal in #269 comes from the live grant's contents, not from the code.

## How the witnesses run

`tests/unit/test_authz_witnesses_269.py` runs offline.

- **Door.** Each principal comes from the real resource server. A token signed by the in-process issuer in `tests/oauth_fakes.py` is validated by `OAuthResourceServer` (`authz/oauth.py`), with operator grants and actor bindings. A `@l9-repositories` grant is expanded at load from the packaged registry projection (`authz/derived_grants.py`).
- **Path.** The principal is driven through `MCPToolApplication.call` (`mcp_tools.py`) into `MemoryService` admission and policy (`authz/policy.py`), over `InMemoryRecordStore`.
- **Boundaries.** Nothing touches Graphiti or PostgreSQL, and no request switches principal.

## Is `cognitive-engine-graphs` in the packaged registry?

**Yes, as a current member.**

- `src/l9_graphite_memory/resources/repository_corpus.yaml:34-41` has `id: cognitive-engine-graphs`, `namespace: cognitive-engine-graphs`, `lifecycle: current` (repository `Quantum-L9/Cognitive.Engine.Graphs`).
- It is therefore in `load_repository_corpus().namespaces(current_only=True)`, the set `@l9-repositories` expands to for write. That set has 60 namespaces; the read set has 62.
- `test_a_cognitive_engine_graphs_is_a_current_member_of_the_packaged_registry` asserts the membership.

The other namespaces #146 lists as refused are also current members: `enrichment-inference-engine`, `dot-github`, `seo-bot`, `website-bot` and `deckhouseodoo`.

`quantum-l9-github`, one of the 9 hand-typed entries, is **not** in the packaged registry at all, current or otherwise (see the operator steps below).

## Witness results

Run on `main` `c4ea7ac7`: **26 passed.** The nearest group, the witnesses plus `test_authz.py`, `test_derived_grants.py`, `test_namespace_derivation.py`, `test_oauth_actor_path.py`, `test_oauth_resource_server.py` and `test_hook_principal.py`, gave **287 passed**. No existing test file was edited.

| # | Witness | Test | Result |
| --- | --- | --- | --- |
| a | `cognitive-engine-graphs` is a current registry member | `test_a_cognitive_engine_graphs_is_a_current_member_of_the_packaged_registry` | PASSED |
| a | A `@l9-repositories` subject: the grant is expanded (no raw token held); dry run and write to `cognitive-engine-graphs` are admitted, attributed to `claude-code`; search returns the record; hydrate completes | `test_a_derived_grant_writes_searches_and_hydrates_cognitive_engine_graphs` | PASSED |
| b | The hand-typed 9-namespace grant is refused on `cognitive-engine-graphs`, for both write and dry run, with authorization reason `namespace did not match any write grant (…)` (`authz/policy.py:95`). `cursor-governance` from the same grant is admitted. | `test_b_the_hand_typed_nine_namespace_grant_refuses_cognitive_engine_graphs` | PASSED |
| c | A grant on X only: a write to Y is rejected, and X is admitted | `test_c_a_write_to_an_ungranted_namespace_is_refused` | PASSED |
| c | A dry-run write to Y is rejected, never reported admitted | `test_c_a_dry_run_never_reports_admitted_for_an_ungranted_namespace` | PASSED |
| c | Search and hydrate naming Y, and the fan-in lists `[X, Y]` for each, are denied with `not authorized to read 'repo-y'` (`authz/policy.py:115`) | `test_c_a_read_naming_an_ungranted_namespace_is_denied[…]` | PASSED ×4 |
| d | The identity arguments `actor`, `actor_identity`, `surface`, `surface_identity` and `client_id` are refused with "cannot set … server-derived" (`mcp_tools.py:1082`) | `test_d_no_caller_supplied_identity_is_honoured[…]` | PASSED ×5 |
| d | `principal_id`, `agent_id`, `actor_ref` and `subject` are refused as unknown arguments, never ignored (`mcp_tools.py:1114`) | `test_d_an_identity_shaped_argument_is_refused_not_ignored[…]` | PASSED ×4 |
| d | A, holding write but not MAINTAIN, cannot supersede B's record: rejected with a MAINTAIN reason (`services/memory_service.py:254`), and B's record stays ACTIVE | `test_d_a_principal_without_maintain_cannot_supersede_another_principals_record` | PASSED |
| d | A cannot delete B's record, live or dry run: `not authorized to admin 'repo-x'`, and B's record stays ACTIVE | `test_d_a_principal_without_maintain_cannot_delete_another_principals_record[…]` | PASSED ×2 |
| d | A records a reuse of B's record in a shared namespace. Policy does not reserve reuse to the author. The event is A's (`created_by l9:<A>`), never B's, and B's record is untouched. | `test_d_a_reuse_against_another_principals_record_is_attributed_to_the_caller` | PASSED |
| d | A cannot record a reuse against a record in a namespace it cannot read | `test_d_a_reuse_against_a_record_in_an_ungranted_namespace_is_denied` | PASSED |
| d | A hook principal cannot call `memory.record_reuse`, `memory.write_agent` or `memory.delete` (`authz/hook_principal.py:355`) | `test_d_a_hook_principal_cannot_perform_agent_only_operations[…]` | PASSED ×3 |

**Defects found: none.** No witness failed, so no `src/` change was made and there is no before/after run.

Two failures during authoring were test defects in the first draft, not product defects, and were corrected in the test:

- A dry run returns the planned `record_id` and commits nothing.
- `created_by` is tenant-qualified (`l9:<subject>`).

## Live fix: an operator action, not this lane

The hosted service refuses `cognitive-engine-graphs` because its `L9_MEMORY_OAUTH_GRANTS_JSON` still holds the hand-typed list, not the derived token. The package is not the cause.

The fix is the two steps #146 and #269 already name, run by the operator from a Cursor-Governance checkout (`ops/secrets/provision_memory_operator_grants.py`). This receipt contains no secret value.

1. Dry run: `python ops/secrets/provision_memory_operator_grants.py`. It reports, for each operator-bound subject, the derived grant and any **extra** entries.
   - `quantum-l9-github` will be reported as an extra, because it is not a repository id or a legacy namespace in the projection.
   - `--apply` stops until the operator chooses `--keep-extra` or `--drop-extra`.
2. Apply: `python ops/secrets/provision_memory_operator_grants.py --apply` with that extras decision.
   - This writes `L9_MEMORY_OAUTH_GRANTS_JSON` (Infisical project `l9-graphite-memory`, `prod`, `/`) as read and write on `@l9-repositories`, keeping `promote_namespaces` and `roles`.
   - Its ordering guard requires the live `/healthz` `package_version` to be at least `3.1.0` (`MIN_DERIVED_RELEASE`). Live is 3.4.5, so the guard holds.
3. Redeploy the hosted Memory service through l9-deploy's approved path, so the server reloads `L9_MEMORY_OAUTH_GRANTS_JSON`. The grant is expanded at load (`authz/derived_grants.py`).

## Re-probe after the operator acts

From a `claude-code` session on the hosted service:

```text
memory_write_agent {namespace: "cognitive-engine-graphs", content: "<one-line probe>", dry_run: true}
```

Expected: `status: admitted`, authorization `allowed: true`, nothing committed. Then repeat the same dry run for `enrichment-inference-engine`, `dot-github`, `seo-bot`, `website-bot` and `deckhouseodoo` (#146).
