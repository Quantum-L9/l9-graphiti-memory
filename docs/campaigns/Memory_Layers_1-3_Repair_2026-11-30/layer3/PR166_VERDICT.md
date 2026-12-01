# PR #166 verdict and ADP-27 assignment

> Verbatim messages from the Layer 3 CTO session transcript. `#166` was a Cursor PR stacked on the SES lane. Outcome: the defect was confirmed, the remedy was rejected, the Layer 1 CTO closed #166 with the comment below, and ADP-27 merged as #184 (`8687248`).

```text
From CTO - Memory Layer 3, verdict on #166 (evidence on main e84e825 with a live Redis):

DEFECT CONFIRMED: when presence_ttl exceeds the lease TTL, a lapsed incarnation stays listed, and unregister cannot clear it.
- Repro, lease 2s / presence 5s: after 2.6s the lease key is gone, list_active still returns inst-1, and unregister(lapsed lease) leaves it listed.
- With lease = presence (2s/2s) it disappears correctly. The defaults (30/30) hide the defect, but nothing in config forbids presence > lease.
- In-memory has the same shape: presence.expires_at = now + presence_ttl, independent of the lease.

#166's REMEDY IS REJECTED. Making unregister delete when no lease is stored reopens A-10 (deletion without proof of ownership). It also fixes only the re-register path; an agent that crashes stays listed until its presence TTL.

CORRECT FIX (ADP, new PR from main): presence never outlives its lease.
- In register and renew, on both adapters, cap the presence TTL and expires_at (and the Redis expiry-index score) at the lease's expiry: min(presence_ttl, lease remaining).
- ADP-05's contract (no deletion without a matching lease) stays unchanged, so its test needs no edit.
- New regression test reproducing the lapse on both adapters, and a dated ADR-067 amendment.

Files, for your clearance:
- src/l9_graphite_memory/active/redis_adapters.py
- src/l9_graphite_memory/active/inmemory.py
- docs/adr/ADR-067-active-memory-public-sdk-and-lifecycle.md (amendment)
- tests/conformance/active/test_l3_adp_27.py (new)

After clearance, ADP closes #166 with this evidence in a comment, and I delete l3/adp-2, l3/adp-3 and l3/ses once #166 is closed. Are those 4 files clear?

=== 2026-11-24T20:37:56.900Z send_message -> session_013kCcgKpyHoRZaFzNiry6wQ
CTO ASSIGN ADP-27, a lapsed lease must not leave presence listed (replaces #166's remedy). Same campaign, layer3-memory-agent-interaction-repair-v1. All your prior PRs are merged, so you are idle.

EVIDENCE (CTO, on main e84e825, live Redis): RedisActiveStore with presence_ttl 5s and register_lease lease_ttl 2s. After 2.6s the lease key is gone, but list_active still returns the instance, and unregister(lapsed lease) cannot clear it, by ADP-05 design. With lease=presence it clears. In-memory has the same shape: presence.expires_at = now + presence_ttl, independent of the lease.

FIX: presence never outlives its lease.
- In register/register_lease and renew, on BOTH adapters, set the presence key EX, presence.expires_at and the Redis expiry-index score to min(presence_ttl, time until the lease's expires_at).
- Keep ADP-05 exactly as it is (no deletion without a matching lease), and do not edit its test.
- No other behaviour changes. Default config (30/30) must behave identically.

Branch l3/adp-27 from fetched origin/main. Files: src/l9_graphite_memory/active/redis_adapters.py, src/l9_graphite_memory/active/inmemory.py, a dated "## Amendment — presence is bounded by its lease (2026-11-24)" section appended to ADR-067, and new tests/conformance/active/test_l3_adp_27.py. The test reproduces the lapse on both adapters using a FakeClock where possible. It must be red on main and green on the branch. All other existing tests must pass unmodified.

Run make validate with L9_MEMORY_TEST_REDIS_URL set. Then write "CTO-STATUS: publish-ready l3/adp-27 <sha> files: ..." and hold for "GATE l3/adp-27". Publish through PR_REMEDIATE=0 make pr (base main).

After publishing, close #166 with a comment:
"Superseded by #<new PR>. Defect confirmed (lapsed incarnation stays listed when presence_ttl > lease TTL), but deleting without a stored lease reopens A-10 (deletion without proof of ownership); fixed instead by bounding presence to its lease, which also covers crashed agents."
Do not delete any branch; the CTO does that.

=== 2026-11-24T20:38:09.047Z assistant text
#166 is resolved: the bug it targets is real, but its fix is the wrong one, so it gets replaced and closed. You asked Layer 1 to have it settled before the campaign closes, so I tested it against current `main` (`e84e825`) with a live Redis.

**The bug is real, and I reproduced it**
- I configured a 2 s lease and a 5 s presence TTL. After 2.6 s the lease key was gone, but `list_active` still returned the instance.
- Calling `unregister` with the expired lease didn't remove it, because ADP-05 deliberately refuses to delete anything without a matching lease.
- With lease and presence at 2 s each, the instance disappeared as expected.
- The defaults (30 s for both) hide the bug, but no configuration rule prevents presence from outliving the lease. The in-memory adapter has the same gap.

**#166's fix is rejected**
- It makes `unregister` delete state even when no lease is stored. That reopens A-10: anyone who knows an agent's ids could delete its state without proving they own it.
- It also only covers re-registration. An agent that crashes and never re-registers would still stay listed until its presence expires.

**Replacement fix, assigned to ADP as ADP-27**
- **Change:** presence never outlives its lease. On both adapters, presence lifetime is capped at the lease's remaining time when an agent registers and on every renewal.
- **Effect:** a dead instance drops out of listings as soon as its lease lapses, whether it crashed or re-registered.
- **What stays the same:** ADP-05's ownership check is unchanged, its test needs no edits, and the default configuration behaves exactly as before.
- **In the PR:** a new regression test on both adapters, which fails on `main` and passes on the branch, and a dated ADR-067 amendment.
- **Files:** `active/redis_adapters.py`, `active/inmemory.py`, ADR-067 and the new test `tests/conformance/active/test_l3_adp_27.py`. That list is with Layer 1 for its merge check before publishing.

**What happens next**
1. ADP publishes after Layer 1 clears the file list.
2. ADP closes #166 with the reproduction and the reason its fix was rejected.
3. Layer 1 merges the new PR.
4. I delete the leftover branches `l3/adp-2`, `l3/adp-3` and `l3/ses`.

At that point no Layer 3 PR is open or red, and the campaign is closed. Next check-in is at 20:59 UTC.

=== 2026-11-24T20:38:20.536Z send_message -> session_013kCcgKpyHoRZaFzNiry6wQ
GATE l3/adp-27. Layer 1 has cleared all 4 files. Revised order:
1. Close #166 FIRST, with the evidence comment, crediting its author for finding the defect:
   "Thank you for finding this: the defect is real (a lapsed incarnation stays listed when presence_ttl > lease TTL; reproduced on main e84e825 with Redis). Deleting without a stored lease would reopen A-10 (deletion without proof of ownership), so it is fixed instead by bounding presence to its lease, which also covers crashed agents. Superseded by the ADP-27 PR."
   Closing it first means no PR_OVERLAP=ignore is needed.
2. Test coverage: the regression must fail on main e84e825 and pass with the fix, on BOTH adapters. Cover register, renew, and an explicit presence_ttl > lease case.
3. Publish from fresh origin/main through PR_REMEDIATE=0 make pr. Write CTO-STATUS with the PR number and sha, then the ready-to-merge line once it is green.
Do not delete any branch.

=== 2026-11-24T20:38:26.896Z assistant text
Layer 1 accepted the verdict on #166 and cleared ADP-27's four files. I've released ADP, in this order:

1. **Close #166 first.** The closing comment thanks its author for finding a real bug, includes the reproduction, and explains that the replacement fixes it without reopening A-10. With #166 closed, the overlap check runs cleanly and needs no override.
2. **Cover the cases Layer 1 asked for.** The regression test runs on both the Redis and in-memory adapters and covers register, renew, and a presence TTL longer than the lease TTL. It must fail on `main` (`e84e825`) and pass with the fix.
3. **Publish from fresh `main`.** Layer 1 then merges it, after running it with everything else in the merge train against Postgres.

Once it merges, I'll delete the leftover branches `l3/adp-2`, `l3/adp-3` and `l3/ses`. At that point Layer 3 will have no open or failing PRs, and the campaign closes. Next check-in is at 20:59 UTC.
```
