<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/graph-intelligence/GRAPH_ON_QUALIFICATION_RECEIPT.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.4.5
updated: 2026-12-08
/L9_META -->

# GRAPH-ON qualification receipt (MEM-GQ1)

Operator decision MEM25 requires canonical evidence binding before GRAPH-ON is
activated. This page defines the receipt that carries that binding. The binder
[`tests/qualification/graph_on_receipt.py`](../../tests/qualification/graph_on_receipt.py)
checks it, and
[`tests/qualification/test_graph_on_receipt.py`](../../tests/qualification/test_graph_on_receipt.py)
tests the binder offline.

A receipt is evidence only of what it names (L9-EVIDENCE-001). An accepted
receipt is not activation. Activation is an operator action on C1.

## Format

A JSON document with schema `l9.graph-on-qualification-receipt/v1`:

| Field | Requirement |
| --- | --- |
| `schema` | `l9.graph-on-qualification-receipt/v1` |
| `admitted_commit` | The full 40-hex commit. It must equal the commit the release receipt admits. |
| `profile_sha256` | SHA-256 of `.l9/deployment.yaml` at that commit. |
| `schema_fingerprint` | The 64-hex fingerprint reported by the live reader's `health()` on the C1 substrate. It must equal the profile's `L9_MEMORY_GRAPH_SCHEMA_FINGERPRINT`. |
| `substrate.neo4j_version`, `.neo4j_edition`, `.gds_version` | As reported by `health()`. |
| `credential_separation.reader_user`, `.writer_user` | User names only, never a value. They must differ: decision (d) gives the reader its own user, and no exception admits a shared credential. |
| `proofs[]` | Exactly one entry per requirement: `production_composition`, `isolation`, `restart_recovery`, `provider_failure`, `canonical_evidence_binding`. Each entry carries `status: PASSED`, `kind` (`ci` or `live`), `evidence` (test, workflow or procedure step) and `run_ref` (the CI run id or the C1 run). |

The binder also refuses a profile that would undo MEM25. It refuses a profile
whose canonical store is not PostgreSQL, one that is not the GRAPH-ON shape,
one that marks the graph required, and one that pins no schema fingerprint. It
refuses any credential-shaped field (`password`, `token`, `secret`, `dsn`,
`api_key`, `auth`) that carries a value.

## Command

```bash
python tests/qualification/graph_on_receipt.py RECEIPT.json \
  --commit <admitted 40-hex commit> --profile <.l9/deployment.yaml at that commit>
```

It exits 0 only when there is no violation, and it prints each violation.
