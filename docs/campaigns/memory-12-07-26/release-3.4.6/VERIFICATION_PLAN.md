# 3.4.6 candidate verification plan

Campaign memory-12-07-26, lane MEM-REL-PREP. These commands verify the 3.4.6
candidate **after** the cut: after the carrier commit (CARRIER_EDITS.md) and
before the receipt merges. Nothing here tags, publishes or deploys.

Set once, from the cut:

```bash
REPO=Quantum-L9/l9-graphiti-memory
ADMITTED=<to fill at cut: 40-hex carrier commit>
EPOCH=<to fill at cut: integer SOURCE_DATE_EPOCH>   # 3.4.5 used 1784592000
WORK="$(mktemp -d)"                               # fresh, empty
MAIN="$WORK/main"; git clone -q "https://github.com/$REPO" "$MAIN"   # default-branch checkout
```

## 1. Double build, byte-for-byte

Each build runs in its own clean clone at the admitted commit, with one pinned
toolchain. The 3.4.5 toolchain was Python 3.13.18, zlib 1.3 and `build` 1.3.0.

```bash
python3.13 -m venv "$WORK/venv" && "$WORK/venv/bin/pip" install -q build==1.3.0
for i in 1 2; do
  git clone -q "https://github.com/$REPO" "$WORK/src$i"
  git -C "$WORK/src$i" checkout -q --detach "$ADMITTED"
  test -z "$(git -C "$WORK/src$i" status --porcelain --untracked-files=all)"   # clean tree
  (cd "$WORK/src$i" && SOURCE_DATE_EPOCH="$EPOCH" PYTHON="$WORK/venv/bin/python" \
     bash scripts/build_release_artifacts.sh "$WORK/out$i")                       # ends: PASS: artifact set is canonical
done
sha256sum "$WORK"/out1/* "$WORK"/out2/*
cmp "$WORK/out1/l9_graphite_memory-3.4.6-py3-none-any.whl" "$WORK/out2/l9_graphite_memory-3.4.6-py3-none-any.whl"
cmp "$WORK/out1/l9_graphite_memory-3.4.6.tar.gz"          "$WORK/out2/l9_graphite_memory-3.4.6.tar.gz"
```

Pass condition: both builds exit 0, both print
`PASS: artifact set is canonical`, both `cmp` calls are silent, and the file
names say `3.4.6`. Those two sha256 values go into the receipt.

## 2. Receipt binding (`scripts/release_receipt_check.py`)

Run this once the receipt is on the default branch (`$MAIN` pulled), exactly as
`release.yml` will:

```bash
git -C "$MAIN" pull -q
python3 "$MAIN/scripts/release_receipt_check.py" receipt \
  --receipt-root "$MAIN" --version 3.4.6 --admitted-commit "$ADMITTED"
python3 "$MAIN/scripts/release_receipt_check.py" assets \
  --receipt-root "$MAIN" --version 3.4.6 --dir "$WORK/out1"
```

Pass condition: both exit 0. `receipt` binds version and commit. `assets`
requires `out1` to hold exactly the admitted wheel and sdist, byte-equal to the
receipt's digests.

## 3. Release validation (`scripts/validate_release.sh`)

Publication mode validates the artifacts already built and builds nothing:

```bash
cd "$WORK/src1"
uv sync --locked            # the environment CI's validate job uses (Repo.mk repo-setup)
L9_RELEASE_ARTIFACT_DIR="$WORK/out1" bash scripts/validate_release.sh
```

Pass condition: exit 0. The script is observational and writes evidence under
`build/release-validation`, never into tracked files.

## 4. Carrier tests

```bash
cd "$WORK/src1"
uv run pytest -q \
  tests/regression/test_release_version_consistency.py \
  tests/regression/test_remaining_proof_classification.py \
  tests/regression/test_release_admission.py \
  tests/regression/test_release_shell.py \
  tests/regression/test_reproducible_release_artifacts.py \
  tests/regression/test_product_release_governance.py \
  tests/regression/test_l1_sto_f03_schema_version.py \
  tests/unit/test_graph_on_carrier.py \
  tests/unit/test_reuse_operation_result.py \
  tests/unit/test_reuse_status_mapping.py \
  tests/unit/test_transport_reference_time.py \
  tests/unit/test_event_time_witnesses.py
python3 tools/assurance/validate_adrs.py   # PASS: 109 ADRs complete and indexed
```

Pass condition: no failure. Environment-gated skips are recorded with their
count in the receipt's *Integration evidence*. The container carrier tests need
a built image; they run in `release-container.yml`'s carrier smoke.

## 5. Workflow files equal main's

```bash
git -C "$MAIN" fetch -q origin "$ADMITTED"
git -C "$MAIN" diff --quiet origin/main "$ADMITTED" -- .github/workflows \
  && echo "workflows equal main" || git -C "$MAIN" diff --stat origin/main "$ADMITTED" -- .github/workflows
```

Pass condition: `workflows equal main`. #270 to #273 changed six release-path
workflows after v3.4.5, so the admitted source must carry exactly `main`'s.

## 6. Post-deploy probe

After l9-deploy's `production` run:

```bash
curl -s https://memory.quantumaipartners.com/healthz
```

Pass condition: `"package_version":"3.4.6"`, `store.healthy` true,
`projection.healthy` true, and `degraded_reasons` `[]`. Before the deploy the
probe reports `3.4.5` (observed 2026-12-08T00:47:02Z).

## Rehearsal (dry run on `main`, not the admitted build)

Run on 2026-12-08 at `origin/main` `4013e932` (carriers still `3.4.5`, so the
artifacts are named 3.4.5). This rehearses the recipe; it does not admit
anything.

- **Setup:** two separate `git clone` copies of `4013e932`, each clean;
  `SOURCE_DATE_EPOCH=1784592000`; Python 3.13.18, zlib 1.3, `build` 1.3.0
  (fresh venv); `scripts/build_release_artifacts.sh` into two empty directories.
- **Result:** both builds exited 0, and each printed
  `reproducible-artifacts: PASS: artifact set is canonical`.
- **Digests**, identical across both builds:
  - wheel `l9_graphite_memory-3.4.5-py3-none-any.whl`
    `a63f532d9cc95dd659b8ad75af3e016e25d128290a4aed10edb8a9cb6d5b559b`
  - sdist `l9_graphite_memory-3.4.5.tar.gz`
    `cde30c46a00e114eb41a09988554ad1736edead4a6f31b751fab1503495394f6`
- **`cmp`:** wheels identical, sdists identical. **The two builds are
  byte-identical.**
- **Caution:** these are rehearsal digests of an unreleased tree that still
  says 3.4.5. They are not 3.4.6 digests, and they differ from the admitted
  3.4.5 receipt's because the source differs. Never copy them into a receipt.

## Remaining operator action (template)

```text
After the carrier and receipt PRs merge: run Release (release.yml) with version=3.4.6 admitted_commit=<admitted sha>, which creates annotated tag v3.4.6 on <admitted sha> and publishes; then run Release dispatch (release-dispatch.yml) with tag=v3.4.6 environment=production.
```

`release.yml` itself creates the annotated tag over REST when it is absent,
and never forces it (`tag_action=create`, release.yml lines 145–157). A tag
pushed by hand on `<admitted sha>` beforehand is equivalent: the planner reuses
an annotated tag that peels to the admitted commit and refuses any other.
