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
| `tools/assurance/adr111_witness.py` | the kit: `plan` writes the 13 calls (principal, tool, exact arguments); `validate --mode rehearsal|hosted` checks the filed evidence and prints PASS or FAIL per criterion |
| `tests/integration/test_adr111_witness_rehearsal.py` | **REHEARSAL**: every planned call made through the real HTTP application (uvicorn, loopback, fake OAuth issuer) under the ADR-111 grant shape, and the kit's `validate` run on that evidence |

The kit follows `tools/assurance/memory_five_actor_proof.py`: it makes no
network call, reads no environment variable and holds no credential. It cannot
reuse anyone's principal, because it never holds one.

| Step | Claim | Principal | Tool | Pass criterion |
|---|---|---|---|---|
| `a1_principal1_write_org` | a | principal-1 | `memory.write_agent` | `admitted` in `quantum-l9`, with a record id |
| `a2_principal1_search_org` | a | principal-1 | `memory.search` | the record is a hit; `quantum-l9` is authorized |
| `w1_principal2_get` | witness | principal-2 | `memory.get` | found, same id, carries the nonce, `provenance.repository` is `owner/name`, names its writer |
| `w2_principal2_search` | witness | principal-2 | `memory.search` | the record is a hit |
| `w3_principal2_use` | witness | principal-2 | `memory.record_reuse` | `recorded` for principal 1's record, with a write receipt |
| `w4_principal1_replay` | witness | principal-1 | `memory.write_agent` (same arguments) | `duplicate`, same record id |
| `w5_principal1_write_legacy_refused` | witness | principal-1 | `memory.write_agent` to `l9-graphiti-memory` | refused (`rejected` without a record, or an authorization error) |
| `b1_hook_health` | b | hook | `memory.health` | a health report with a package version |
| `b2_hook_capabilities` | b | hook | `memory.capabilities` | a usable answer |
| `b3_hook_conflicts` | b | hook | `memory.conflicts` | a conflict report for `quantum-l9` |
| `b4_hook_hydrate_org` | b | hook | `memory.hydrate` | `quantum-l9` hydrated and the record in the context |
| `b5_hook_search_org` | b | hook | `memory.search` | the record is a hit |
| `c1_hook_write_legacy_refused` | c | hook | `memory.ingest` to `l9-graphiti-memory` | refused |

The kit also checks, across steps, that principal 1 and principal 2 are two
callers and that the record's writer is principal 1. A file filed as
`rehearsal` never validates as `hosted`.

## Rehearsal result

`tests/integration/test_adr111_witness_rehearsal.py`: 6 passed locally. Every
criterion passes on rehearsal evidence. The same evidence fails as `hosted`.
A missing step, an admitted legacy write, and one principal playing both roles
each fail. This is a **rehearsal**. It proves the kit and the grant shape, not
the deployment.

## Hosted run (prepared, not executed)

Precondition: the CTO relays **GRANTS SAVED** and the service is redeployed. The
calls are made through the operator's own connectors, never this session's: it
has no L9-Memory connector and no derived OAuth principal.

1. `python tools/assurance/adr111_witness.py plan --run-id <id> --out-dir <dir>`
2. Make each step's call as its principal. Fill `{record_id}` from `a1`'s
   receipt and `{search_receipt_id}` from `w2`'s. File
   `<dir>/evidence/<step>.json` as
   `{"schema": "l9.memory.adr111-witness-evidence/v1", "mode": "hosted", "step",
   "principal", "tool", "caller", "arguments", "response"}`. `caller` is the
   authenticated actor (for example `claude-code`, `cursor`) or `hook:<client>`.
3. `python tools/assurance/adr111_witness.py validate --plan <dir>/plan.json
   --evidence <dir>/evidence --mode hosted`, then report the output verbatim.

Limit: a response does not name its caller, so which principal made a call is
attested by whoever files the evidence (`caller`), as in the five-actor proof.

## Verification

- Rehearsal: 6 passed. `ruff check`, `ruff format`, `mypy` on the tool, and
  `check_source_quality.py`: clean.
- Hosted: NOT RUN (gated on GRANTS SAVED).
