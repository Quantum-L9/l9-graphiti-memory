# MEM-RUNNER-ONBOARD — report

Campaign MEMORY-OPERATIONAL-ACTIVATION, lane MEM-RUNNER-ONBOARD (brief: [`../lanes/MEM-RUNNER-ONBOARD.md`](../lanes/MEM-RUNNER-ONBOARD.md)).

**This PR must not merge before v3.4.7 ships via release.yml**, so that Core's release runner never tags 3.4.7 a
second time.

## `.l9/release.json`

```json
{"schema": "l9.release/v1", "adapter": "python-uv", "version_authority": "pyproject.toml", "changelog": "CHANGELOG.md", "major_tag": true}
```

Validated with `jsonschema` against Quantum-L9/l9-ci-core `tools/l9_release/release.schema.json` at
`499268ce2b26acd36fb11b3c6e42d42a66719077` (the pin in Cursor-Governance `ops/config/release-core.json`): valid,
exactly the five required fields (`additionalProperties: false`).

## CHANGELOG dates

Each date is `git for-each-ref refs/tags --format='%(refname:short) %(creatordate:short)'` for the release's
annotated tag. For an annotated tag that is the tagger date in the tagger's own time zone.

| Version | Date | Date source | Text sources |
|---|---|---|---|
| 3.4.6 | 2026-12-08 | annotated tag `v3.4.6`, `creatordate:short` (tagger date `2026-12-08 13:48:52 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.6.md`, `CHANGE_SUMMARY.md`, `docs/campaigns/memory-12-07-26/release-3.4.6/RELEASE_NOTES.md` |
| 3.4.5 | 2026-12-03 | annotated tag `v3.4.5`, `creatordate:short` (tagger date `2026-12-03 23:43:19 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.5.md`, `CHANGE_SUMMARY.md` |
| 3.4.4 | 2026-12-03 | annotated tag `v3.4.4`, `creatordate:short` (tagger date `2026-12-03 22:53:48 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.4.md`, `CHANGE_SUMMARY.md` |
| 3.4.3 | 2026-12-03 | annotated tag `v3.4.3`, `creatordate:short` (tagger date `2026-12-03 21:50:40 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.3.md`, `CHANGE_SUMMARY.md` |
| 3.4.2 | 2026-12-03 | annotated tag `v3.4.2`, `creatordate:short` (tagger date `2026-12-03 19:57:39 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.2.md`, `CHANGE_SUMMARY.md` |
| 3.4.1 | 2026-12-03 | annotated tag `v3.4.1`, `creatordate:short` (tagger date `2026-12-03 16:39:36 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.1.md`, `CHANGE_SUMMARY.md` |
| 3.4.0 | 2026-12-02 | annotated tag `v3.4.0`, `creatordate:short` (tagger date `2026-12-02 22:11:44 +0000`) | tag message, `docs/receipts/l9-memory-release-3.4.0.md`, `CHANGE_SUMMARY.md` |
| 3.3.0 | 2026-12-02 | annotated tag `v3.3.0`, `creatordate:short` (tagger date `2026-12-02 15:17:18 +0000`) | tag message, `docs/receipts/l9-memory-release-3.3.0.md`, `CHANGE_SUMMARY.md` |
| 3.2.0 | 2026-12-02 | annotated tag `v3.2.0`, `creatordate:short` (tagger date `2026-12-02 05:12:14 +0000`) | tag message, `docs/receipts/l9-memory-release-3.2.0.md`, `CHANGE_SUMMARY.md` |
| 3.1.0 | 2026-12-01 | annotated tag `v3.1.0`, `creatordate:short` (tagger date `2026-12-01 15:34:29 -0500`) | tag message, `docs/receipts/l9-memory-release-3.1.0.md`, `CHANGE_SUMMARY.md` |
| 3.0.1 | 2026-11-18 | annotated tag `v3.0.1`, `creatordate:short` (tagger date `2026-11-18 20:13:00 +0000`) | tag message, `docs/receipts/l9-memory-release-3.0.1.md`, `CHANGE_SUMMARY.md` |
| 3.0.0 | 2026-11-15 | annotated tag `v3.0.0`, `creatordate:short` (tagger date `2026-11-15 12:13:05 -0500`) | tag message, `docs/receipts/l9-memory-release-3.0.0.md`, `CHANGE_SUMMARY.md` |
| 2.6.0 | 2026-10-08 | annotated tag `v2.6.0`, `creatordate:short` (tagger date `2026-10-08 21:22:49 -0400`) | tag message, `docs/receipts/l9-memory-release-2.6.0.md`, `CHANGE_SUMMARY.md` |
| 2.5.0 | 2026-09-30 | annotated tag `v2.5.0`, `creatordate:short` (tagger date `2026-09-30 22:09:05 -0400`) | tag message, `CHANGE_SUMMARY.md` |
| 2.3.1 | 2026-09-07 | annotated tag `v2.3.1`, `creatordate:short` (tagger date `2026-09-07 20:20:02 -0400`) | tag message, `CHANGE_SUMMARY.md` |
| 2.3.0 | 2026-09-07 | annotated tag `v2.3.0`, `creatordate:short` (tagger date `2026-09-07 14:25:24 +0000`) | tag message, `CHANGE_SUMMARY.md` |

The heading format matches Core's parser (`tools/l9_release/identity.py` `CHANGELOG_HEADING`:
`^##\s+\[?(?P<version>[0-9][0-9.]*)\]?\s+[-–—]\s+(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})\b`).

## Omitted releases

| Release | Why omitted |
|---|---|
| `client-v2.0.0` (2026-07-31) | The `@quantum-l9/graphiti-memory-client` TypeScript client (tag message: "Release @quantum-l9/graphiti-memory-client@2.0.0"), not the `l9-graphite-memory` package this CHANGELOG versions. |
| 2.4.0 | Never released: `CHANGE_SUMMARY.md` "2.4.0 — never released" (no `v2.4.0` tag, no wheel). Its changes ship in 2.5.0. |
| 2.2.0 and earlier | No release tag exists, so there is no recorded release date. `CHANGE_SUMMARY.md` "2.2.0 recursive alignment" has no date. |
| 3.4.7 | Not released. pyproject.toml at main's tip is `3.4.6`, and `plan` reports `work_pending: false`, so the engine requires no section. No date is invented. |

## `ALLOWED_TOP_LEVEL`

`tools/assurance/check_recursive_alignment.py` refused the new root file
(`CHANGELOG.md:1: file_structure: forbidden top-level entry`), which also failed the release engine's `build`
phase through `make validate`. Under the CTO scope amendment (2026-12-09T23:04Z) `ALLOWED_TOP_LEVEL` gains
`CHANGELOG.md` only.

Local checks at `97e51a9`:
- `tests/regression/test_recursive_alignment.py`: 6 passed.
- `make validate`: exit 0, `4184 passed, 568 skipped, 11 subtests passed`.

## Dry run

Run inside the Python 3.12 container `l9-ci-toolchain:core-7f4c764f0a77` (Python 3.12.14), against a clean
checkout of this branch at `97e51a9` whose `origin` is `https://github.com/Quantum-L9/l9-graphiti-memory`:

```bash
make -C /root/.cursor-governance release WS=<clean checkout> DRY_RUN=1 PYTHON=python3
```

Exit code **0**. Output, verbatim:

```text
Python 3.12.14
make: Entering directory '/root/.cursor-governance'
python3 ops/scripts/l9_release.py \
	--workspace "/tmp/claude-0/s/809858404659/scratchpad/cleanws2" \
	--dry-run \
	
l9 release: Quantum-L9/l9-ci-core@499268ce2b26 plan
{
  "advance_major": "false",
  "commit": "97e51a9f9a0ad266a57a307935c87506d874e186",
  "create_release": "false",
  "create_tag": "false",
  "exact_tag": "v3.4.6",
  "is_release_commit": "false",
  "major_tag": "v3",
  "major_verdict": "hold",
  "previous_major_sha": "",
  "reason": "v3.4.6 already exists at 69862f2c40b4a29877d805a634173545bec38ea0; this push is not a new release",
  "upload_assets": "false",
  "version": "3.4.6",
  "work_pending": "false"
}
l9 release: Quantum-L9/l9-ci-core@499268ce2b26 build --out /root/.cache/l9-release/build/Quantum-L9__l9-graphiti-memory/97e51a9f9a0ad266a57a307935c87506d874e186/dist --scratch /root/.cache/l9-release/build/Quantum-L9__l9-graphiti-memory/97e51a9f9a0ad266a57a307935c87506d874e186/scratch --phases run
df88ab0d0b433a8647fa5c13c9d7917adf60f0721b73fcf2dfc885653d1ef8e1  l9_graphite_memory-3.4.6-py3-none-any.whl
e5166eb66f2f315cac0bd3294a0dd0d614b6a7c2fbcdfe6be78630a2df71d35b  l9_graphite_memory-3.4.6.tar.gz
build: 3.4.6 at 97e51a9f9a0ad266a57a307935c87506d874e186 reproducible across 2 rounds
l9 release: DRY_RUN artifacts in /root/.cache/l9-release/build/Quantum-L9__l9-graphiti-memory/97e51a9f9a0ad266a57a307935c87506d874e186/dist (nothing tagged or published)
make: Leaving directory '/root/.cursor-governance'
exit=0
```

`DISPATCH=1` was never run.
