# l9-graphite-memory 3.4.9 — release rehearsal

Campaign mem-conv-12-10, lane MEM-REL-PREP-349. This is the 3.4.8 receipt's method (`docs/receipts/l9-memory-release-3.4.8.md`,
"How the digests were obtained") run against the draft receipt `DRAFT-RECEIPT.md`. Nothing was tagged, published,
dispatched or deployed. No file was written under `docs/receipts/`: the checks read the draft from a scratch receipt
root outside the repository.

## Rehearsal head

| | |
|---|---|
| Rehearsal head H | `0aadf4fca962acc519437a1d6c31674d12b43797` (this PR's branch after the carriers, CHANGELOG, notes, carrier list and deploy runbook) |
| Tree | `6a9fe84aa4c7edf9069a96077e4ae398a50b09ea` |
| Base | `origin/main` `b3212302ddddeed84d5931b4c08b21475f289bdb` |

The sdist carries the whole tree, `docs/campaigns/` included. So this record and `DRAFT-RECEIPT.md` cannot be part of
the build they describe. They are committed on top of H, and that later commit changes the sdist digest but not the
wheel's (see "Later heads" below). The real receipt is rebuilt anyway at the commit that carries P1–P4.

## Builds

Two runs, each in its own `git clone --no-local` of H checked out at H, each with its own locked environment kept
outside the tree:

```
uv sync --frozen --no-install-project --no-build --extra dev --extra server --extra postgres --extra active --extra zep
SOURCE_DATE_EPOCH=1784592000 PYTHON=<env>/bin/python bash scripts/build_release_artifacts.sh <out>
```

Toolchain: Python 3.13.18, zlib 1.3, `build` 1.5.0 (the version locked in `uv.lock`). `git status --porcelain
--untracked-files=all` was empty before the sync, after it and after the build, in both clones.

| Run | Output |
|---|---|
| a | `build_release_artifacts: source 0aadf4fc… SOURCE_DATE_EPOCH=1784592000` · `Successfully built l9_graphite_memory-3.4.9.tar.gz and l9_graphite_memory-3.4.9-py3-none-any.whl` · `reproducible-artifacts: PASS: artifact set is canonical` |
| b | identical lines |

| Artifact | sha256 (run a = run b) |
|---|---|
| `l9_graphite_memory-3.4.9-py3-none-any.whl` | `d1f7e441e6b7d8571979db7594eb0018dacc076b030d9a5a39c474577c528cb5` |
| `l9_graphite_memory-3.4.9.tar.gz` | `d5cccda51768aa46a1428a6f05953636ca93ee8f1d601e269f0093f83514eceb` |

`cmp` reported both wheels identical and both sdists identical.

## Receipt checks

Run in clone a with its locked environment. The receipt root is a scratch directory whose only file is
`docs/receipts/l9-memory-release-3.4.9.md`, a byte copy of `DRAFT-RECEIPT.md`.

| Command | Result |
|---|---|
| `scripts/release_receipt_check.py assets --receipt-root <draft root> --version 3.4.9 --dir <out-a>` | `PASS: assets: … admits l9-graphite-memory 3.4.9 at 0aadf4fc… (wheel d1f7e441…, sdist d5cccda5…)`, exit 0 |
| the same with `--dir <out-b>` | PASS, exit 0 |
| `scripts/release_receipt_check.py receipt --receipt-root <draft root> --version 3.4.9 --admitted-commit 0aadf4fc…` | `PASS: receipt: …`, exit 0 |
| `tools/assurance/verify_release_admission.py --admission-root <draft root> --artifact-dir <out-a> --version 3.4.9 --source-revision 0aadf4fc… --tag v3.4.9` | `PASS: the default-branch receipt admits l9-graphite-memory 3.4.9 at 0aadf4fc… with wheel d1f7e441… and sdist d5cccda5…`, exit 0 |
| the same with `--artifact-dir <out-b>` | PASS, exit 0 |
| `scripts/release_receipt_check.py plan --receipt-root <draft root> --version 3.4.9 --admitted-commit 0aadf4fc…` (no tag, PyPI or Release document, so all absent) | `tag_action: create`, `pypi_action: publish`, `release_action: create`, `epoch: 1784592000`, PASS, exit 0 |
| `git rev-parse --verify -q refs/tags/v3.4.9` | exit 1: no `v3.4.9` tag exists |

**What refuses for lack of a tag.** Nothing in this set. `verify_release_admission.py` checks the `--tag` argument
against the version and receipt. It does not look the tag up, so it passes without one. The tag is decided by
`release.yml`'s `plan` (above: `tag_action: create`). The tag job then creates it over REST, annotated and never
forced, and only after the real receipt is merged.

## Tests and preflight at H

- **Carrier-bound tests** (`tests/deployment`, `tests/regression`, `tests/unit/test_graph_on_carrier.py`,
  `tests/unit/test_release_receipt_check.py`, PostgreSQL 16, Python 3.12): **1175 passed, 63 skipped, 1 failed**.
  - The failure is the expected P4 line:
    `tests/deployment/carrier/test_deployment_profile.py::test_the_committed_profile_targets_only_the_c1_memory_endpoint`,
    `only the release tag v3.4.9 may deploy` (`CARRIER_EDITS.md`).
  - The skips are environment-gated, for example `L9_SEMANTIC_AUTHORITY_ROOT` unset.
- **`scripts/preflight.sh`** in clone a (locked environment on `PATH`, `PYTHONPATH=src`): `Preflight complete: 25 gates
  passed.`, exit 0. The clone stayed clean.
- **Full suite:** NOT RUN here; CI runs it.

## Later heads

The sdist carries the whole tree, so each later commit changes the sdist digest. The wheel's digest stays
`d1f7e441e6b7d8571979db7594eb0018dacc076b030d9a5a39c474577c528cb5` throughout.

| Head | What it adds | Wheel sha256 | Sdist sha256 |
|---|---|---|---|
| `c18345777d740b8e7f8ee4bd6bd4e956fdfb086d` | `DRAFT-RECEIPT.md` and this file (sdist file list differs from H's only by those two) | `d1f7e441…` | `d2a021aab36853bd607a1a12c3c76c79d4e585088901cb98a8aa8900b33a7771` |
| `2e1894540fe887d4e2f151e9128c8fa278539c54` (tree `027b2c97…`) | P1–P4, operator-approved (`CARRIER_EDITS.md`) | `d1f7e441…` | `1f0c3e39ef903b651c78bfe86c3dae596ba3a836b5e65e44ccc0d2f9961bfc96` |

**Rebuild at `2e189454`.**
- Two fresh clean clones were built with the same method, and both builds were byte-identical (`cmp`).
- Porcelain was empty throughout, and the toolchain was the same.
- These checks exited 0 with PASS: `assets` (both builds), `receipt` and `verify_release_admission.py` (both
  builds). The draft they ran against is a scratch copy of `DRAFT-RECEIPT.md` with the admitted source, tree and
  sdist digest rebound to `2e189454`, and it was not committed.
- Tests: the carrier-bound set passes in full, 1176 passed, 63 skipped, 0 failed. P4 is green.

The real receipt is written after this PR merges. It names the merge commit, and its digests are rebuilt there by
this method.
