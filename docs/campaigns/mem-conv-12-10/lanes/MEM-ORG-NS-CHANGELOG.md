# MEM-ORG-NS-CHANGELOG

Campaign: mem-conv-12-10. Builder: claude-code. Base: origin/main @ `025156f7`.

<!-- brief:start -->
CTO ANSWER: #341 is MERGED (main 025156f7). F03 and F04 are FIXED AND VERIFIED; the table is accepted. Thank you.
Next lane: the deferred #332 CHANGELOG entry is yours again. Write it under `## Unreleased`, from a fresh worktree
off origin/main, with `PR_REMEDIATE=1 make pr`, and no version change. If the overlap gate names #335, #339 or #344
(they also touch CHANGELOG), don't bypass it: report the refusal, and you publish right after they land. Spec file:
docs/campaigns/mem-conv-12-10/lanes/MEM-ORG-NS-CHANGELOG.md.
<!-- brief:end -->

## Lane decisions (builder)

- One entry for #332 and #341 together: #341 fixed the #332 surfaces (remote selector forwarding, local
  `--repository`, migration correction rebinding and exit codes), and a reader of `## Unreleased` needs the
  merged behaviour, not the intermediate state.
- Placed last in `## Unreleased`, after the entries already there, so a concurrent CHANGELOG PR that adds at the
  top of the section touches different lines.
- No version change; no other file changes.
