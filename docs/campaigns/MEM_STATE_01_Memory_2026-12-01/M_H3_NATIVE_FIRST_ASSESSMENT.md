# M-H3 native-first assessment (v3.4.0 G34-E, L15)

Status: assessment complete; the proposed residual disposition is recorded
below and **awaits a CTO decision**. No code change in this release. Owner:
Manus. Decision point: CTO.

## The original obligation

M-H3 (EXECUTABLE_SPEC §4, M-H split): LLM synthesis proposals delivered through
the existing provider port (`ports/synthesis.py`, ADR-045/052), written as
maintenance records **without content** (ADR-075:52-55, amendment required),
running in nightly maintenance only, after D-MAINT. Decision X16 records that
the hosted profile declares PostgreSQL as its only external system, so M-H3 is
not hosted and needs an ADR-075 amendment before any run.

The v3.4.0 amendment revises M-H3 to a **native-first residual**: implement
only demonstrable missing governed functionality, or close with evidence. This
document is that evidence.

## What Graphiti natively offers (pinned `graphiti-core` 0.30.2, MCP server `v0.30.2`)

The native features that could be mistaken for M-H3's function are episode
extraction with entity/relation resolution and deduplication, temporal edge
invalidation, hybrid entity/fact search, `summarize_saga`, `build_communities`,
`add_triplet` and `get_episode_entities` (full inventory and dispositions:
`docs/graph-intelligence/NATIVE_FEATURE_CENSUS.md`).

## Comparison with M-H3's actual requirement

| M-H3 requirement | Native equivalent | Verdict |
| --- | --- | --- |
| Proposals are **canonical maintenance records** (content-free) with deterministic maintenance semantics | Graphiti writes episodes, entities, edges and communities into its own derived graph; it has no concept of a canonical proposal record | **Not equivalent.** Native output cannot become canonical state. |
| Canonical consolidation and contradiction handling across records | Resolution/dedup and temporal invalidation are derived-graph behaviours over episodes; they never retire, supersede or contradict canonical records | **Not equivalent.** Graphiti's temporal facts are derived knowledge, not canonical correction/retirement. |
| Runs only in nightly maintenance, after D-MAINT, through the existing provider port | `summarize_saga`/`build_communities` are on-demand LLM batches callable through the MCP server; running them per write or per episode would be unbounded spend | **Not acceptable as a substitute.** Expensive on demand; not wired to maintenance. |
| No automatic LLM canonical mutations | Native community/saga construction never mutates canonical memory | **Compatible, but only because it is advisory.** |

Native Graphiti communities also differ from L9's `graph.community` operation,
which is a bounded GDS (Louvain/Leiden) analytic under existing policy; they are
not interchangeable and neither replaces canonical consolidation.

## Conclusion

The native-first review finds **no native feature that meets M-H3's governed
requirement**. Graphiti is an advisory projection; M-H3's residual is the
canonical-side proposal path, and it remains missing:

- `ProceduralSynthesisWorker` (`src/l9_graphite_memory/curation/procedural.py`)
  implements synthesis through the `ProceduralSynthesizer` port
  (`src/l9_graphite_memory/ports/synthesis.py`) but is reachable only through
  the `l9-memory synthesize-procedures` CLI command. It is not part of
  `MaintenanceService.run`, so nightly maintenance does not produce proposals.
- No maintenance-run proposal record type exists; ADR-075 has no amendment
  authorizing content-free proposal records.
- The hosted profile has no provider credential or egress for an LLM; X16 keeps
  M-H3 unhosted.

## Residual disposition

The residual is **pending a CTO disposition; it is not silently dropped, and
this assessment is not that disposition**. No decision ID authorizing the
deferral exists in the campaign ledger, so none is claimed. The proposed
disposition, for the CTO to accept or reject, is to implement the content-free
maintenance proposal path (synthesis worker call inside
`MaintenanceService.run`, after D-MAINT, behind an ADR-075 amendment, with the
existing provider port and deterministic maintenance authority) only when an
actual operator use-case requires it and an approved provider
credential/egress exists. It is **not a v3.4.0 release gate** because the
amendment revises M-H3 to this residual and X16 keeps it unhosted; it must not
block graph activation, and D-MAINT remains the operational dependency for
deterministic retirement. If the CTO later promotes it, the work reuses the
existing port and worker, adds no new scheduler, and never lets an LLM mutate
canonical state automatically.

## Release consequence

v3.4.0 ships with M-H3 assessed and the residual disposition **pending CTO
sign-off**, recorded as such in the handoff. G34-10's M-H3 obligation is the
documented actual status plus this pending disposition; nothing in the
GRAPH-ON gate depends on it. The campaign close-out must cite the CTO's
decision, not this document.
