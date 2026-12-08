# M0 baseline — live Memory baseline (SCU-2026-12-m-activation / TASK-001)

Repo: `Quantum-L9/l9-graphiti-memory`. Task: `TASK-001` (revision-bound capability
classification). Base SHA: `7e6568b2c77dd0c170902a052e655804200621a3`.

This record captures the live baseline for the deployed Memory control plane (M0)
and the admission evidence (`EVID-001`) that binds this campaign to the target
repository revision. It is a record, not a decision.

## 1. Live baseline from EVID-001 (verbatim)

```json
{
  "contradicts": [],
  "digest": null,
  "environment": "local",
  "expires_at": null,
  "freshness": "collect_at_admission",
  "id": "EVID-001",
  "method": "read_only_inspection",
  "notes": "make campaign admission bind",
  "produced_at": "2026-12-06T17:23:18+00:00",
  "producer": "make-campaign",
  "result": "INFORMATIONAL",
  "revision": "7e6568b2c77dd0c170902a052e655804200621a3",
  "source": "Quantum-L9/l9-graphiti-memory",
  "status": "available",
  "supports": [
    "GATE-001"
  ],
  "type": "inspection"
}
```

## 2. Deployed baseline facts stated by the cited receipts

| Fact | Value | Source |
| --- | --- | --- |
| Hosted service release | `3.0.0` | `docs/receipts/l9-memory-release-3.4.5.md` line 55 — "The hosted service still runs 3.0.0." |
| Admitted, not deployed | `3.4.5` admitted for publication; production-composition proof not claimed | `docs/receipts/l9-memory-release-3.4.5.md` lines 51–57 |
| Graph-enabled carrier | admitted in the 3.4.x line; not deployed | `docs/receipts/l9-memory-release-3.4.5.md`; `docs/campaigns/MEM_STATE_01_Memory_2026-12-01/PROFILE_DELTA_3.4.0_GRAPH_ON.md` (prepared, not applied) |
| Live qualification | G34-D live suite passed 7/7 on C1 against the actual Graphiti MCP server and Neo4j/GDS substrate | `docs/receipts/l9-memory-release-3.4.5.md` line 45 |
| Usage | healthy but barely used — 101 canonical records | program problem statement (`scu-2026-12-m-activation`) |

## 3. Fields marked UNKNOWN (no cited receipt states them)

| Field | Value | Why |
| --- | --- | --- |
| image digest | **UNKNOWN** | `EVID-001.digest` is `null`. No cited receipt states a deployed container image digest; `docs/receipts/l9-memory-release-3.4.5.md` states wheel and sdist sha256 only (lines 26–28), not an OCI image digest. |
| source revision | **UNKNOWN** | No cited receipt states the deployed service's source revision. `docs/receipts/l9-memory-release-3.4.5.md` states the *admitted* 3.4.5 source (`e2784039…`, line 19) and that the hosted service still runs 3.0.0 (line 55), but not the deployed 3.0.0 source revision. `EVID-001.revision` (`7e6568b2…`) is the campaign-bound base SHA recorded verbatim in section 1, not a deployed-source statement. |
| consumer bindings | **UNKNOWN** | No cited receipt states which consumers are actually bound. `product-topology.yaml` records `identity.bindings: []`, `bindings.product_bindings: []` and `bindings.protocol_bindings: []`; `docs/adr/README.md` (ADR-094) records consumer binding as a separate downstream decision. |

### Correction 2026-12-08 (lane MEM-C1)

The section 2 row "Hosted service release `3.0.0`" and the matching clause in the
section 3 "source revision" row are kept above as originally written. They are
superseded by live evidence:

- Probe: unauthenticated `GET https://memory.quantumaipartners.com/healthz` at
  `2026-12-08T00:47:02Z` (service `checked_at` `2026-12-08T00:47:03.653949+00:00`).
- Response: `status` `complete`, `package_version` **`3.4.5`**, `schema_version`
  `2.2.0`, `contract_version` `memory-control-plane/v1`, store `postgres`
  healthy, projection `facts` enabled and healthy, gate not configured,
  `degraded_reasons` empty.
- An earlier probe relayed in the lane brief (2026-12-08 00:37 UTC) reported the
  same `package_version` 3.4.5.

So the hosted service reports package version 3.4.5, not 3.0.0. This correction
states only what `/healthz` reports. It does not establish:

| Field | Value | Why |
| --- | --- | --- |
| deployed image digest | **UNKNOWN** | `/healthz` reports no image digest, and no receipt cited here states one. |
| deployed source revision | **UNKNOWN** | `/healthz` reports a package version, not a source revision; no receipt cited here binds the running service to a commit. |
| graph-enabled carrier deployed | **UNKNOWN** | `/healthz` reports the `facts` projection only; it does not show whether the graph-on profile is applied. |

## 4. Companion artifact

The per-capability six-axis classification (supported / implemented / configured /
deployed / independently_qualified / actually_used) for every Memory / Graphiti /
Neo4j / GDS capability lives in
`docs/campaigns/SCU_2026_12_MEMORY/M0_CAPABILITY_CLASSIFICATION.yaml`.
