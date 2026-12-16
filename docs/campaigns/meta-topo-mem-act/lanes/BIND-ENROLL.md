# BIND-ENROLL — enroll Memory's Core pins in the binding engine

Campaign meta-topo-mem-act · CTO directive MC-A315 (MC-A253 item (a)) · builder claude-code.

## Change

The lane adds a new `.l9/bindings.yaml` (`l9.bindings/v1`), byte-exact as supplied
by the CI CTO. It declares one binding, `core`:

- class `core-ref`
- producer `Quantum-L9/l9-ci-core`, channel `v2`
- `version_source.kind: core-qualified`
- file `.github/workflows/release-container.yml`

sha256 `ab9a3ed7cc47cc6e3918319b731bd9aa63a51029610f41513ae5e92da585022e`.

The lane edits no pin. The two Core pins in `release-container.yml` (lines 164
and 200, `@ff4d6c9a… # v2`) move only through the engine's own pull request, and
`auto_merge` stays false.

## Evidence

Checks ran against Core `tools/l9_bindings` at l9-ci-core main 2a461f9, which
introduced the `core-ref` class:

- `python3 -m tools.l9_bindings --workspace <this tree> validate` exits 0 with
  `bindings: 1 declared for Quantum-L9/l9-graphiti-memory`.
- `plan`, run anonymously, exits 3 (drift). It reports
  `core drifted ff4d6c9a… -> 56575065…`, that `release-container.yml:164` pins
  Core at ff4d6c9a11c2, and that Core main 4fcbb76e60fb qualified 56575065666b.
  Two of the two pins differ. This is the expected first verdict: the engine
  proposes the move and a human merges it.
- **Trailing `# v2` comments.** Core's pin rewrite keeps the comment.
  `tools/advance_core_action_pins.py:44-48` captures `(?P<suffix>\s*(?:#.*)?)`,
  and `:87` writes `prefix + sha + suffix`. No Core fix is needed for this
  shape, and the consumer is not edited.
