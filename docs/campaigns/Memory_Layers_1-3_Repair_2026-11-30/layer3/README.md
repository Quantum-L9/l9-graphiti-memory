# Layer 3: `layer3-memory-agent-interaction-repair-v1`

Start with [`SESSION_BRIEF.md`](SESSION_BRIEF.md).

| File                                                 | Content                                                                                                            |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| [`CAMPAIGN_SPEC.md`](CAMPAIGN_SPEC.md)               | campaign as compiled on 2026-11-22: constraints, findings register with verdicts (§1), decisions (§2), lanes, gates, review dispositions, swarm roster |
| [`AUDIT1_VERIFICATION.md`](AUDIT1_VERIFICATION.md)   | the CTO's verification of audit 1 before the pack was compiled                                                     |
| [`OPERATOR_DECISIONS.md`](OPERATOR_DECISIONS.md)     | operator decisions in order, including those made after launch                                                     |
| [`PR166_VERDICT.md`](PR166_VERDICT.md)               | the #166 verdict, its reproduction, and the ADP-27 assignment that replaced it                                     |
| [`lane-briefs/`](lane-briefs/)                       | launch brief for ADP, SES, GATE, MCP and XL                                                                        |
| session, friction, swarm briefs and close-out receipt | as in Cursor-Governance #1191                                                                                      |

## Reconstruction note

The CTO container was reset before this package was assembled, so the working copies
were lost. They were rebuilt from the CTO session transcript on 2026-12-01:

- `CAMPAIGN_SPEC.md`: rebuilt by replaying the original write and the edits that
  succeeded. Its status line reflects the moment of launch.
- `AUDIT1_VERIFICATION.md`, `lane-briefs/` and `PR166_VERDICT.md`: verbatim from the
  transcript.

Nothing was added beyond what the transcript holds. The three external audit archives
(Deep, Fable and Opus, at `16491ab`) were uploads and are no longer on disk, so they are
not included. Their findings and verdicts are in CAMPAIGN_SPEC §1.
