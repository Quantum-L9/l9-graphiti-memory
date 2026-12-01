# Read-only audit handoff

This bundle is an incomplete, evidence-bounded audit, not an implementation pack or readiness certificate. Source evidence is pinned in every register. UNKNOWN fields are intentional.

## Run supplied regression tests
Extract this bundle outside the repository. Use a disposable checkout of the pinned revision. From the checkout, run:

```bash
bash /absolute/path/to/extracted/bundle/run_regressions.sh
```

The runner verifies HEAD, then invokes uv against the real package. It can create/update a local virtual environment; review before executing. No services or infrastructure are provisioned by this bundle. Test database is temporary SQLite, not the required PostgreSQL qualification. Tests are expected to expose defects on the audited revision; that expectation is not an executed result.

The provider assertion test permits rejecting or dropping an unsupported assertion. Fixing candidate content alone must not let unrelated structured meaning through. PostgreSQL end-to-end closure remains separately required.
