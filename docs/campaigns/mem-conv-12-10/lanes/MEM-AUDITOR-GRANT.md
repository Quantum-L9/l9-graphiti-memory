# Lane MEM-AUDITOR-GRANT — register the campaign auditor in cto-grants.json

Brief-SHA256: 176c10f7f37fd737394f5db6a369a10d088035638186ad1d589b7b80d8bb5a0f (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-AUDITOR-GRANT (docs-only; master M-ASN-MEM-207 item 1). After the #336 README rows, publish a separate docs-only PR from a fresh worktree off origin/main with `PR_REMEDIATE=1 make pr`:
- Add the auditor to docs/campaigns/mem-conv-12-10/cto-grants.json, field `auditors`, with:
  - session: session_017xwbxuWQKEDcfE8zDpi1Zd
  - author: "Claude <noreply@anthropic.com>"
  - launch-brief sha256: 6304e5b0b3e2985e87ad19c2199649ad16f795913566c175f768221da0209b9f
  - launched by master: session_017xwbxwDPvH4MJLZ28guzpY
- If the file or the `auditors` field does not exist on main, read how Cursor-Governance's cto-grants.json and its validator shape that field (ops/autonomy/cto_campaign.py or session_role.py, `auditors`), and create it to match exactly. JSON must parse.
- Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-AUDITOR-GRANT.md.
Report `ready-to-merge #<n> <head>`. The master merges docs-only PRs.
<!-- brief:end -->

## Builder notes (2026-12-12)

- The `auditors` field did not exist on `main` (`28e89954`). Its shape follows
  Cursor-Governance `governance/cto-mode/schemas/cto-grants.schema.json`
  (`$defs.auditor`: exactly `session`, `cto_session`, `author`,
  `brief_sha256`) and `ops/autonomy/coding_agent_binding_gate.py`
  (`_valid_auditor`, `_valid_grant_document`).
- `cto_session` is `session_017xwbxwDPvH4MJLZ28guzpY`, the master that
  launched the auditor, as the brief names it. The schema says the route
  serves only that CTO's builders: `registered_auditors` matches
  `cto_session` against the builder's registered CTO. Builders registered to
  the Memory CTO `session_017xwbxyRm7uuFfw6QH4pHnW` are not served by this
  entry. That is raised to the CTO as a question; it is not changed here.
- `brief_sha256` is the digest the brief states. The launch brief file was
  not available to the builder, so it was not recomputed with
  `validate_cto_grants.py --auditor-entry --brief` and `--verify-briefs` was
  not run.
- Validation: `validate_cto_grants.py --root <worktree>` reports PASS (schema
  and binding-gate shape); `jq` parses the file.
- The entry is committed by this builder, not by the auditor, so it is not a
  self-registration.
