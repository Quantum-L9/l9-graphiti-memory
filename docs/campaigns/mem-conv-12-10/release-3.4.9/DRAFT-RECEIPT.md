<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/mem-conv-12-10/release-3.4.9/DRAFT-RECEIPT.md
layer: documentation
owner: memory-control-plane
status: draft
version: 3.4.9
updated: 2026-12-12
/L9_META -->

# l9-graphite-memory 3.4.9 release admission — DRAFT (rehearsal only)

**This is not a receipt.** It is the rehearsal draft for lane MEM-REL-PREP-349 and lives under `docs/campaigns/` on
purpose: a file under `docs/receipts/` starts `release.yml` when merged (#329). Its coordinates bind the rehearsal head
`0aadf4fc`, which does not yet carry the protected carriers P1–P4 (`CARRIER_EDITS.md`). The real receipt
`docs/receipts/l9-memory-release-3.4.9.md` names the commit that carries P1–P4. Its digests are rebuilt there by the
method in `REHEARSAL.md`. They will differ from the ones below, because the sdist carries the whole tree.

| Coordinate | Value |
|---|---|
| Package | `l9-graphite-memory` `3.4.9` |
| Admitted source | `0aadf4fca962acc519437a1d6c31674d12b43797` |
| Admitted source tree | `6a9fe84aa4c7edf9069a96077e4ae398a50b09ea` |
| Merged pull requests | #325, #326, #328, #329, #330, #331, #332, #334, #335, #336, #337, #338, #339, #340, #341, #342, #344, #346, #348, #349, #351, #347 (merged into this PR's branch), and this PR (the 3.4.9 preparation) |
| Schema | `MEMORY_SCHEMA_VERSION` `2.2.0` |
| Control plane | `memory-control-plane/v1` (unchanged) |
| Admission policy | `memory-admission/v4` (unchanged) |
| Wheel | `l9_graphite_memory-3.4.9-py3-none-any.whl` |
| Wheel sha256 | `d1f7e441e6b7d8571979db7594eb0018dacc076b030d9a5a39c474577c528cb5` |
| Sdist | `l9_graphite_memory-3.4.9.tar.gz` |
| Sdist sha256 | `d5cccda51768aa46a1428a6f05953636ca93ee8f1d601e269f0093f83514eceb` |
| Build recipe | `scripts/build_release_artifacts.sh`, `SOURCE_DATE_EPOCH=1784592000` |
| Release tag | `v3.4.9`, annotated, not created; to be created on the admitted source |
| Source CI | the pull request carrying the real receipt |

## Why 3.4.9

See `RELEASE_NOTES.md` in this directory: hang bounds (#331), PostgreSQL bounds and settings (#330, #335, #344, #339),
the lexical pre-filter and trigram index (#325, #337), release idempotency (#329, #335, #344), and the ADR-111
organization namespace (#332, #341), which makes `repository` required on writes.
