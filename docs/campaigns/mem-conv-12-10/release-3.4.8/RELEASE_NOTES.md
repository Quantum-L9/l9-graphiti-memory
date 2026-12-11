# l9-graphite-memory 3.4.8 — release notes (candidate)

Campaign mem-conv-12-10, lane MEM-REL-348 (cut stage; `../lanes/MEM-REL-348.md`).
This is the same cut-then-receipt flow as 3.4.6 and 3.4.7. It is not admission: nothing is tagged, published or
deployed here. The admission receipt `docs/receipts/l9-memory-release-3.4.8.md` follows at this PR's merge commit.

**Range.** The range is `git log --first-parent v3.4.7..origin/main`, fetched fresh on 2026-12-11. `v3.4.7` peels to
the 3.4.7 admitted commit `f7e3df4f`. The cut was taken at `0eb303ff` (6 commits). #321 merged right after, as
`9a9727b0`, and `origin/main` was merged into this branch, so the range now ends at `9a9727b0`: 7 commits, every one
listed below. Anything merged after `9a9727b0` must be added here before the receipt is filled.

| Commit | PR | Subject |
|---|---|---|
| `9a9727b0` | #321 | chore(memory): project canonical L9 repository corpus |
| `0eb303ff` | #319 | fix(ingestion): accept topology publication plan 1.1.0 (Topology v4.1.0); refuse unconsumed scope_observations |
| `38a1403f` | #320 | docs(campaign): mem-conv-12-10 CTO path grant for MEM-TOPO-QUAL (MEM-GRANT-P5) |
| `383efa4b` | #315 | chore(release): MEM-RUNNER-ONBOARD — onboard l9-graphiti-memory to Core's release runner |
| `9fb992c2` | #317 | chore(memory): project canonical L9 repository corpus |
| `65eae883` | #316 | release(3.4.7): admission receipt (MEM-REL-RECEIPT-347) |
| `60024d7e` | #314 | docs(memory-fr01): MEM-269-APPLY — derived hosted operator grant applied (#269) |

## Correction (changes package behavior)

| PR | Commit | Effect for users |
|---|---|---|
| #319 | `0eb303ff` | **Topology publication plan 1.1.0 is accepted; `scope_observations` is refused fail-closed** (MEM-TOPO-QUAL-FIX; evidence `docs/campaigns/mem-conv-12-10/evidence/MEM-TOPO-QUAL.md`). Topology v4.1.0 emits `l9.topology-publication-plan` 1.1.0, which adds `scope_observations` (producer ADR-0041). Memory used to refuse every real v4.1.0 plan at the forbid-extra plan model. `SUPPORTED_PLAN_VERSIONS` becomes `("1.0.0", "1.1.0")`. `scope_observations` is modelled on the producer's `ScopeObservation`/`ScopeObservedFact`. A plan carrying a non-empty `scope_observations` is refused at parse, preflight and apply with `scope_observations_unconsumed`, because Memory does not consume them. A 1.0.0 plan carrying the field is refused. Unknown versions are refused as before. Integrity and identity v3 paths are unchanged (`src/l9_graphite_memory/ingestion/topology_publication.py`; admission doc `docs/TOPOLOGY_PUBLICATION_ADMISSION.md`). |

## Packaged data (in the wheel; no code change)

| PR | Commit | Effect |
|---|---|---|
| #317, #321 | `9fb992c2`, `9a9727b0` | **Repository corpus re-projected** twice: #317 from `Quantum-L9/.github` @ `55eb7aad` (was `aa103864`), then #321 from `@ 8dfbd788`, the `.github` revision this campaign binds. 3.4.8 ships the `8dfbd788` projection. Each PR changed the same four files. Changed: `src/l9_graphite_memory/resources/repository_corpus.yaml`, its receipt, and the generated group registry (`src/l9_graphite_memory/resources/group_registry.yaml`, byte-identical to `config/group_registry.yaml`). This changes which repositories are addressable namespaces. A registration is an address and grants nothing (ADR-006, ADR-083). |

## Release records and process (no package behavior change)

| PR | Commit | Effect |
|---|---|---|
| #316 | `65eae883` | The 3.4.7 admission receipt (`docs/receipts/l9-memory-release-3.4.7.md`). |
| #315 | `383efa4b` | Onboarding to Core's release runner: `.l9/release.json` (`l9.release/v1`, adapter `python-uv`, version authority `pyproject.toml`, changelog `CHANGELOG.md`), the backfilled `CHANGELOG.md`, and a 1-line addition to `tools/assurance/check_recursive_alignment.py`. Nothing in `src/` changes. |
| #320 | `38a1403f` | Campaign record: the mem-conv-12-10 CTO path grant for MEM-TOPO-QUAL (`docs/campaigns/mem-conv-12-10/cto-grants.json`). Docs only. |
| #314 | `60024d7e` | Campaign record: the MEM-269-APPLY report (derived hosted operator grant applied, #269). Docs only. |

## Version carriers

`CARRIER_EDITS.md` lists every carrier. This cut applies U1–U18. The protected carriers P1–P4 (`Dockerfile:9`,
`Dockerfile:62`, `.l9/deployment.yaml:8`, `.l9/deployment.yaml:258`) are **not** applied: each needs the operator's
`APPROVED` line (rule 93). P4 is bound by
`tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint`,
which fails on this cut until P4 lands, exactly as on #306.

`CHANGELOG.md` gains `## 3.4.8 - 2026-12-11` (R1). Core's release engine refuses a release without a dated section for
the version. The campaign CTO decided to put R1 in the cut and to date it the day of the cut (CTO ANSWER, 2026-12-11).
If the tag lands on a later day, the date is amended in the receipt PR. The engine still releases nothing until the
receipt is merged and the founder or operator dispatches it.

## Not in this release

- Any tag, `release.yml`, `release-dispatch.yml` or `publish.yml` dispatch, environment approval or deploy. Those are
  founder and operator steps.
