# Lane ADR111-HARNESS: the ADR-111 verification harness

Campaign meta-topo-mem-act, plan MC-A227. CTO session_013kCcgNL9XYYGMqHLiZe3DR.
Repository `Quantum-L9/l9-graphiti-memory`, base `main` e1cfb838.

## Brief (as relayed)

> A runnable harness that proves: (a) the new principal reads/writes
> `quantum-l9`; (b) the hook principal can hydrate/search `quantum-l9` while
> health/capabilities/conflicts still work (H08: live operations preserved);
> (c) a hook write to a legacy namespace is refused. Plus the MC-A209
> cross-principal witness: real write by principal 1, retrieval and use by
> principal 2, duplicate replay idempotent, negative legacy-namespace check.
> Publish it as a PR; do NOT run against production until the CTO relays GRANTS
> SAVED. This account has no L9-Memory connector and its OAuth principal is not
> derived; never reuse the old account's principal.
>
> Acceptance: the harness covers (a), (b), (c) and the four witness steps, runs
> green against a local rehearsal, and is clearly labelled rehearsal vs hosted.

## What it is

| Path | What |
|---|---|
| `tools/assurance/adr111_witness.py` | the kit: `plan` writes the 13 calls (principal, tool, exact arguments); `validate --mode rehearsal` or `--mode hosted` checks the filed evidence and prints PASS or FAIL per criterion |
| `tests/integration/test_adr111_witness_rehearsal.py` | **REHEARSAL**: every planned call made through the real HTTP application (uvicorn, loopback, fake OAuth issuer) under the grants ADR-111 records, and the kit's `validate` run on that evidence |

The kit follows `tools/assurance/memory_five_actor_proof.py`: it makes no
network call, reads no environment variable and holds no credential. It cannot
reuse anyone's principal, because it never holds one.

| Step | Claim | Principal | Tool | Pass criterion |
|---|---|---|---|---|
| `a1_principal1_write_org` | a | principal-1 | `memory.write_agent` | `admitted` in `quantum-l9`, with a record id |
| `a2_principal1_search_org` | a | principal-1 | `memory.search` | the record is a hit; `quantum-l9` is authorized |
| `w1_principal2_get` | witness | principal-2 | `memory.get` | found in `quantum-l9`, same id, carries the nonce, `provenance.repository` is `owner/name`, names its writer |
| `w2_principal2_search` | witness | principal-2 | `memory.search` | the record is a hit; a receipt id for `w3` |
| `w3_principal2_use` | witness | principal-2 | `memory.record_reuse` | `recorded` (or `duplicate`, on a repeat of the same event) for principal 1's record, with a write receipt |
| `w4_principal1_replay` | witness | principal-1 | `memory.write_agent` (same arguments) | `duplicate`, same record id |
| `w5_principal1_write_legacy_refused` | witness | principal-1 | `memory.write_agent` to `l9-graphiti-memory` | a namespace refusal (below) |
| `b1_principal1_health` | b | principal-1 | `memory.health` | `complete` or `partial`, with a package version |
| `b2_principal1_capabilities` | b | principal-1 | `memory.capabilities` | names its `package` and `package_version` |
| `b3_principal1_conflicts` | b | principal-1 | `memory.conflicts` | `complete` for `quantum-l9`, with a conflict list |
| `b4_hook_hydrate_org` | b | hook | `memory.hydrate` | `quantum-l9` hydrated and the record served in a section |
| `b5_hook_search_org` | b | hook | `memory.search` | the record is a hit |
| `c1_hook_write_legacy_refused` | c | hook | `memory.ingest` to `l9-graphiti-memory`, class `semantic` | a namespace refusal (below) |

Every step also has to be the planned call:

- **Arguments.** The filed arguments equal the planned ones, with
  `{record_id}` and `{search_receipt_id}` filled from the earlier answers.
- **Run.** Every file names this run's `run_id` and mode. A file filed as
  `rehearsal` never validates as `hosted`.
- **Errors.** A JSON-RPC error or an MCP `isError` result fails any step.

**A namespace refusal** is a `rejected` receipt with no record id, whose
`authorization` says action `write`, namespace `l9-graphiti-memory`, `allowed`
false. An error is not one. A hook that is refused for its record class or for
an unbound operation has not been judged on the namespace, and could still
write there. That is why `c1` sends `semantic`, a class ADR-111 binds.
The kit tries one legacy namespace. It prints the server's own reason under
`w5` and `c1`, which lists the caller's whole write grant: read there that no
other legacy namespace is granted.

**`partial` health** is what the server reports when a projection is unhealthy
while the store still serves. The operation answered, so `b1` passes, and the
output prints the server's reasons. `failed` (the store is unhealthy) fails.

## Who made each call

The kit reads the caller the server itself names, where an answer carries one.
Everywhere else the caller is attested by whoever files the evidence, and the
output says so for the step and again before the verdict.

| Steps | What the answer proves |
|---|---|
| `a1`, `w4`, `w5` | one principal, not a hook, made all three (`authorization.principal_id`) |
| `c1` | a hook principal made it (`authorization.principal_id` starts with `hook-surface:`); which hook client is attested |
| `a2`, `w2` | the agent the filer named was served (`reader_agent_id`) |
| `b4`, `b5` | neither agent was served (`reader_agent_id` is null); that it was the hook is attested |
| `w1`, `w3` | nothing about the caller: attested |
| `b1`, `b2`, `b3` | nothing about the caller or the run: both attested |

Across steps, the three principals must be three callers, and the record's
writer must be principal 1. No answer shows whether the two agents are also two
OAuth subjects.

## The hook binding, and what claim (b) covers

The rehearsal reads both grants out of
[ADR-111](../../../adr/ADR-111-organization-namespace.md) § Grants, so it
cannot drift from them. The hook has exactly the recorded binding: operations
`write`, `ingest_candidate`, `close`, `hydrate`, `search`, and classes `meta`,
`semantic`, `episodic`. [`AUTH-DELTA.md`](../AUTH-DELTA.md) row 6 proposes the
same value and adds nothing. Both agents have the read and write namespaces of
ADR-111's OAuth entry, without its promote grant, which no planned call needs.

That binding does not admit `health`, `capabilities` or `conflicts`, so a hook
that calls them is refused. The brief's claim (b) has two halves, and the kit
proves them separately:

- the hook principal hydrates and searches `quantum-l9` (`b4`, `b5`);
- `health`, `capabilities` and `conflicts` still answer on the deployment,
  asked by principal 1 (`b1`, `b2`, `b3`).

**Not proven, and open for the grant owner:** that the hook principal itself
keeps those three operations (H08 read strictly). Two recorded values disagree.

| Source | Hook operations | Classes |
|---|---|---|
| ADR-111 § Grants, `AUTH-DELTA.md` row 6 | the five above | `meta`, `semantic`, `episodic` |
| `Quantum-L9/Cursor-Governance@2cc080743cbc685f62f4241077021275786065d6`, `ops/secrets/provision_memory_hook_principal.py:58-76` | the five, and `health`, `capabilities`, `conflicts` | also `observation` |

Which one is live is UNKNOWN: this lane reads no secret value. The same
Cursor-Governance commit's hosted hook transport calls only the five
(`ops/memory/hosted_hook_transport.py`, `HOSTED_TOOLS`). The kit's plan passes
under either binding. If the owner wants the hook to keep the three, ADR-111 is
amended first, and the plan can then ask the hook.

## Rehearsal result

`PYTHONPATH=src python -m pytest -q tests/integration/test_adr111_witness_rehearsal.py`
passes. It covers:

- the good run: every criterion passes on rehearsal evidence, and the same
  evidence fails as `hosted`;
- eight broken runs through the real application: a hook or an agent that still
  holds a legacy write grant, a hook refused for its class or for an unbound
  operation, and principal 1 making the hook's calls, filed either way;
- one altered thing at a time in the good evidence, for every criterion, with
  the step and the reason that must fail.

This is a **rehearsal**. It proves the kit, and that the ADR-111 values satisfy
the plan. It does not prove the deployment.

## Hosted run (prepared, not executed)

Precondition: the CTO relays **GRANTS SAVED** and the service is redeployed. The
calls are made through the operator's own connectors, never this session's: it
has no L9-Memory connector and no derived OAuth principal.

1. `python tools/assurance/adr111_witness.py plan --run-id <id> --out-dir <dir>`
2. Make each step's call as its principal, in plan order. Fill `{record_id}`
   from `a1`'s receipt and `{search_receipt_id}` from `w2`'s. File
   `<dir>/evidence/<step>.json` as
   `{"schema": "l9.memory.adr111-witness-evidence/v1", "mode": "hosted",
   "run_id", "step", "principal", "tool", "caller", "arguments", "response"}`.
   - `caller` is the agent's bare actor id (for example `claude-code`,
     `cursor`), or `hook:<client>` for the hook.
   - `response` is the tool's decoded JSON payload. If the call failed, file
     `{"error": {...}}` or the MCP `isError` result as it came.
3. `python tools/assurance/adr111_witness.py validate --plan <dir>/plan.json
   --evidence <dir>/evidence --mode hosted`, then report the output verbatim.

The evidence files carry the agents' OAuth subject
(`authorization.principal_id`). Report the kit's output, which never prints it,
and do not commit the files.

If `c1` or `w5` fails because the write was admitted, that record exists in the
legacy namespace, and its id is in the filed receipt.

## Verification

- Rehearsal: passes. `ruff check`, `ruff format`, `mypy` on the tool, and
  `check_source_quality.py`: clean.
- Mutation check, 2026-12-23, on a disposable copy: 223 single changes to the
  kit's validation code (a condition forced, a comparison dropped, a criterion
  removed), each run against the test file. 219 made a test fail. The other
  four remove no criterion: two change the script's `__main__` guard, one the
  help text, and one the handling of a file the process may not read.
- Hosted: NOT RUN (gated on GRANTS SAVED).
