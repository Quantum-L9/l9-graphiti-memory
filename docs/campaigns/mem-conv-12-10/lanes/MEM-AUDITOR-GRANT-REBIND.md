# Lane MEM-AUDITOR-GRANT-REBIND — rebind the campaign auditor to the Memory CTO

Brief-SHA256: 56c87b229be0f72710599e0b1cebed3fadd6872a1b109ee82b94935958824522 (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-AUDITOR-GRANT-REBIND (docs-only, urgent; it unblocks #335).
- In docs/campaigns/mem-conv-12-10/cto-grants.json on origin/main (from #340), change the single `auditors` entry's `cto_session` from session_017xwbxwDPvH4MJLZ28guzpY to session_017xwbxyRm7uuFfw6QH4pHnW, the Memory CTO the auditor transfers to. Keep session, author and brief_sha256 unchanged.
- The Cursor-Governance binding gate (registered_auditors) counts an auditor only for the builder's own CTO.
- Use a fresh worktree off origin/main and publish with `PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-AUDITOR-GRANT-REBIND.md.
- Report `ready-to-merge #<n> <head>` as soon as it's green.
Also: #342 is on the operator's 07:00 list. Don't touch it.
<!-- brief:end -->

## Builder notes (2026-12-12)

- Changed only `auditors[0].cto_session` in `docs/campaigns/mem-conv-12-10/cto-grants.json`, from the master `session_017xwbxwDPvH4MJLZ28guzpY` to the Memory CTO `session_017xwbxyRm7uuFfw6QH4pHnW`. `session`, `author` and `brief_sha256` are unchanged.
- Reason: Cursor-Governance `registered_auditors` (`ops/autonomy/coding_agent_binding_gate.py`) serves an auditor only to builders whose registered CTO equals `cto_session`. The campaign's builders are registered to the Memory CTO, so the entry from [MEM-AUDITOR-GRANT](MEM-AUDITOR-GRANT.md) (#340) served none of them.
- Validation: `jq` parses the file; `validate_cto_grants.py --root <worktree>` is the shape check.
