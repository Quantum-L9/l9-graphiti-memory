Brief-Kind: builder

# CTO ASSIGN MEM-I3 to pool slot P1 (MEM-ISSUES) — event time is never replaced by ingestion time (memory#282)

The master's directive, relaying operator input: verify that #282 ("forward temporal.valid_from to Graphiti add_memory as reference_time") landed on main and is released. Then add witnesses for a historical event, out-of-order delivery and replay, each showing that ingestion time never substitutes for event time.

Facts the CTO established. Re-verify them:
- #282 merged as 9c9635e on 2026-12-07. It changed `src/l9_graphite_memory/adapters/graphiti_projection.py` (+2), `src/l9_graphite_memory/transport.py` (+20/-1), `tests/unit/test_transport_reference_time.py` (+110/-35) and `tools/assurance/suite_declared_removals.json` (+12).
- Tag v3.4.5 is b53e013, and main is 17 commits ahead of it, so #282 is NOT released. Record this in the receipt. Releasing is an operator action and is not part of this lane.
- `src/l9_graphite_memory/schema/upcasters.py:32` has `reference_time = raw.get("reference_time") or raw.get("timestamp") or _now_iso()`, which then becomes `valid_from` and `source_observed_at` (`:46-49`). That is a candidate path where ingestion time substitutes for event time. Determine whether it is reachable for any record that carries an event time.
- `tools/assurance/suite_declared_removals.json` gained 12 lines in #282. Determine which tests were declared removed, and whether any removed assertion covered event-time behaviour.

## WRITE PATHS
- `docs/campaigns/memory-12-07-26/lanes/MEM-I3.md`
- `tests/unit/test_event_time_witnesses.py`
- `src/l9_graphite_memory/transport.py`
- `src/l9_graphite_memory/adapters/graphiti_projection.py`
- `src/l9_graphite_memory/schema/upcasters.py`
- `docs/receipts/event-time-witnesses-2026-12-08.md`

## WORK
1. Add `tests/unit/test_event_time_witnesses.py`, offline, with Graphiti faked at the transport boundary. It must prove:
   - (a) **Historical event:** a record whose `temporal.valid_from` is years in the past reaches `add_memory` with `reference_time` equal to that `valid_from` (timezone-aware), never the ingestion clock. Freeze the clock to show it.
   - (b) **Out-of-order delivery:** two records delivered newest-first each keep their own `reference_time`. Neither takes the delivery time or the other's time.
   - (c) **Replay:** re-delivering the same record later, under a later frozen clock, carries the original `reference_time`.
   - (d) **Upcaster path:** for a legacy record that carries `timestamp` or `reference_time`, the upcast `valid_from` equals it. For a record with no event time at all, the behaviour is stated explicitly and asserted, never left implicit.
2. If any witness fails, that is a product defect. Fix it at the narrowest true cause, in the src paths above only, and keep the witness. A record with no event time may keep a clearly labelled ingestion-time fallback only if the existing contract (an ADR or the schema docs) defines it. Cite that contract, or raise a CTO-QUESTION.
3. Write the receipt `docs/receipts/event-time-witnesses-2026-12-08.md`: whether #282 landed (commit), whether it is released (NO, with the tag and ahead-count evidence), what the declared removals are, each witness with its result, and any defect fixed.
4. Commit this brief's lane text verbatim as the spec at `docs/campaigns/memory-12-07-26/lanes/MEM-I3.md`.

## NON-GOALS
- No tag, release, dispatch or deploy. No C1 action. No grant, namespace or admission change. Never a secret value.
- No edit to existing tests (`tests/unit/test_transport_reference_time.py` stays byte-identical) and no new declared removal.

## SPEC
- `docs/campaigns/memory-12-07-26/lanes/MEM-I3.md`
- tests/unit/test_event_time_witnesses.py contains passing witnesses (a) historical event, (b) out-of-order delivery, (c) replay and (d) the upcaster path, each with the ingestion clock frozen to a time distinct from the event time.
- Any src change is covered by a witness that failed before the change and passes after it, and the PR body shows both runs.
- The receipt states #282's merge commit, states that it is not in tag v3.4.5 with evidence, and lists the tests declared removed by #282.
- tests/unit/test_transport_reference_time.py and tools/assurance/suite_declared_removals.json are byte-identical to main.
- The PR diff touches only the WRITE PATHS.

## PUBLISH
When done, publish without asking anyone: scoped commit, `l4_local.py begin`/`authorize-release` as separate calls, then `PR_REMEDIATE=0 make pr` (or `PR_REMEDIATE=0 l9 pr` / `make -C "$GOV" pr WS="$PWD"` from the memory checkout). Base: main. Subscribe to the PR, repair CI at the root, resolve every thread, then write `CTO-STATUS: ready-to-merge <pr> <head>` and go idle. Never merge.

## OPERATOR DECISIONS (binding)
The operator-decision block in your launch brief still binds. New since launch: MEM7 A (hold all Neo4j credential movement), MEM8 (automatic Memory reads default-off; hook-lane writes unchanged), MEM9 A and MEM10 B.
