# Layer 3 operator decisions

The design decisions D1–D7 and D1′ are recorded with their rationale in
[`CAMPAIGN_SPEC.md`](CAMPAIGN_SPEC.md) §2. This file lists them in order, with the
operator decisions that came after launch. Quotes are the operator's words, taken
from the CTO session transcript.

| When       | Decision                                                                                                                                                                                       | Effect                                                                     |
| ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| 2026-11-22 | Campaign framing: "this is a memory repo patch and repair campaign not a ci repair campaign"                                                                                                   | CI-only findings out of scope                                              |
| 2026-11-22 | D1–D5: all "Yes"                                                                                                                                                                               | CAMPAIGN_SPEC §2                                                           |
| 2026-11-22 | Pack review: "accept suggestions - long as D7 doesn't break anything like how agents use memory and how they access it … none of your fixes should require more 'fixes' - keep it surgical!" | D1′ ruled A, D6, D7 ruled; surgical rule (CAMPAIGN_SPEC §0 item 7)        |
| 2026-11-22 | "launch and own the swarm when ready"                                                                                                                                                          | Five lanes launched after the Layer 1 CTO cleared collisions               |
| 2026-11-24 | "dont' wait for pr's to merge to finish if you can finish by stacking the pr's instead"                                                                                                        | Dependent lanes stacked rather than waiting for a merge                    |
| 2026-11-24 | "drop it, stack, finish remainng 5 items"                                                                                                                                                      | XL-04 dropped; remaining items finished on stacks                          |
| 2026-11-24 | #166 resolved through the Layer 1 CTO, which held the operator's directive to resolve it                                                                                                       | #166 closed with credit; ADP-27 (#184) replaces it, see `PR166_VERDICT.md` |
| 2026-11-30 | Close out with end-session briefs (relayed by the Layer 1 CTO)                                                                                                                                 | Cursor-Governance #1191                                                    |
| 2026-12-01 | Publish the Layer 3 package to this repository's handoff PR #195 (relayed by the Layer 1 CTO)                                                                                                 | This folder                                                                |

Still owed by the operator: authorize deletion of the branches `l3/adp-3` and
`l3/ses`, and decide whether to schedule XL-06 (D1′ option B) as its own campaign.
