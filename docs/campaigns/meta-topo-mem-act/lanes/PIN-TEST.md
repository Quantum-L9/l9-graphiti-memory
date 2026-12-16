# PIN-TEST: the release-workflow test stops hardcoding the Core revision

Campaign meta-topo-mem-act · CTO ASSIGN-PRIORITY MC-A394 (WP2 critical path) · builder claude-code.

## Cause

Bot PR #373 (repo-birth[bot], head 83daea08) is the binding engine's pull request
enrolled by `.l9/bindings.yaml` (#371). It moves the two Core pins in
`.github/workflows/release-container.yml` from `ff4d6c9a…` to `5fdd4742…`. Apart from
those SHAs, its file is byte-identical to main's.

Two required checks fail on the same test:

- `validate (3.12)`:
  https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/49673931313/job/153005147449
- `Analyze (central Core)`:
  https://github.com/Quantum-L9/l9-graphiti-memory/actions/runs/49673931256/job/153005149326

The failing test is
`tests/deployment/carrier/test_release_workflow.py::test_the_core_publisher_is_called_exactly_once_at_the_v2_producer_revision`.
It failed with `AssertionError: assert ['Quantum-L9/...ce1866ea3a3c'] == ['Quantum-L9/...1e8a705a0048']`.
Analyze reported `1 failed, 4414 passed`. The test pinned the literal `CORE_REVISION = "ff4d6c9a…"`,
so every revision the engine moves to was a failure by construction.

## Change

Only the test changes. #373's content is untouched, as is every pin.

The test now says *which* revision is right only through its governing source.
`.l9/bindings.yaml` must hold exactly one binding for `release-container.yml`, with
producer `Quantum-L9/l9-ci-core`, class `core-ref` and version source `core-qualified`.
Its channel (`v2`) is the comment every Core pin must carry.

The intent is kept, and `_verify_core_caller` asserts it:

- The only Core call sites are the analysis gate (`analyze-semgrep.yml`) and the
  publisher (`.github/actions/container-release`).
- Each is pinned at a full 40-hex SHA and marked `# v2`.
- Both pin the same SHA.
- Across every workflow, the publisher is called exactly once.

The YAML-level checks remain as before: the release job uses the publisher, the
analysis job uses the gate at that same SHA, and every third-party reference is
immutable.

Each negative case named in the brief has its own test, and each must raise:

- floating tag
- abbreviated SHA
- wrong Core action path
- missing `# v2`
- another channel comment
- two different SHAs
- a second container-release call

## Evidence

| Workflow content | New test file | Original test file |
|---|---|---|
| main (`ff4d6c9a`) | 22 passed | (passes) |
| #373 (`5fdd4742`, copied in) | 22 passed | 1 failed, 12 passed, the same failure as CI |

The parametrized case `test_the_caller_check_holds_for_any_revision_the_engine_moves_to`
keeps both revisions in the suite.
