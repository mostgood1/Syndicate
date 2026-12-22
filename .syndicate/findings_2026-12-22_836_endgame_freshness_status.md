# #836 end-game freshness: status, reproduction re-check, shadow tally (12-22 ~5:15 PM CST, lane layer2-rail-monitor; read-only, betting change no)

Routed to live-rail by the ledger owner (PR 336). Nothing loaded.

## What is already solved
- **College basketball (NCAAB/WNCAAB h2h + spreads): gate is ON and working** (`college_basketball/endgame_freshness.py`, default `on` since 11-29, risk reduction). Fleet `refresh-worker.log` + `.log.1`, 12-19..12-22 (CST evenings), `COLLEGE_ENDGAME_FRESHNESS`, `mode=on` on all 1,444 lines: NCAAB refused 4,102 of 40,770 judged end-game row-builds (10%: 4,033 `college_endgame_state_stale`, 69 `college_overtime_spread_not_priced`); WNCAAB 464 of 9,476 (5%).
- **Rail:** the stale-state hold (`live_stale_hold`, display only) already drops the green box on a row whose re-sim state is stale (intelligence.html reads `item.live_stale_hold`).

## What is NOT solved: NBA, NCAAF, NHL (`SYNDICATE_LIVE_ENDGAME_FRESHNESS`, ABSENT = shadow)
Shadow is already running on the fleet: nothing to set to "run" it. Same log, 12-19..12-22, `LIVE_ENDGAME_FRESHNESS`, all `mode=shadow`, `refused={}`:
| sport | builds | judged end-game rows | would refuse | of those priced now |
|---|---|---|---|---|
| NBA | 134 | 14,968 | 2,177 (15%) | 342 |
| NCAAF | 43 | 782 | 135 (17%) | 84 |
| NHL | 86 | 482 | 240 (50%) | 37 |
Same shares as the 11-20 reading (NBA 15%, NCAAF 26%, NHL 51%), so the staleness has not moved. Counts are row-builds (a row is judged again each build).

## Reproduction check (M3 pinned experts) re-run on current main
The 11-20 argument (findings 2026-11-18, last section) still holds on main: a gated row never reaches the pinned JOIN/PRIOR checks (they read priced ledger records only; a refused row is a `ledger_refusal_row`). Re-verified by test, not just argument: `tests/test_live_endgame_freshness.py` + `tests/test_college_endgame_freshness.py` 93 passed, including the join reachability test (the same stale Q4 1:00 NBA row: off and shadow price it identically, `on` withholds it by name, nothing priced, `live_aware` absent), the NHL no-lane-ceiling case, the absent-switch-is-shadow case and the board caller's wall clock. NOT re-run: the 11-20 script `C:\tmp\elp\t836read\repro_on.py` (not on this PC). `tests/test_engine_paper_m3.py` has 13 failures here that are the title resolver on a data-less worktree (`unresolved_no_match`), not the gate; `test_engine_experts.py` passes.

## Outcome read from the shadow ledgers (the "no outcome grade" gap), NBA only, existing data
Graded first-sighting flags (|gap| >= 3 pp) in the NBA end game (Q4 last 5% or OT), 12-08..12-21, Brier(model) - Brier(book's no-vig fair), game bootstrap, state age = recorded_at - live_state_as_of:
- state <= 30 s: -0.0085 [-0.0346, +0.0191], 76 flags / 26 games
- state > 30 s: +0.0099 [-0.0073, +0.0269], 201 flags / 62 games
- the stale rows are the worse ones, as the dev read said, but the gap (+0.018, se about 0.016, z about 1.1) is NOT significant on 65 games.

## Answers
- **Setting for shadow:** none (absent = shadow, already live). The setting for refusing is `SYNDICATE_LIVE_ENDGAME_FRESHNESS=on`, a betting change, env built only at `up` (role-prefixed in `local_production.env`, drained full down/up). Loading needs a window and Amyn's LOAD YES: next window **2027-01-05 08:00Z..13:00Z**, so it CAN join the 01-05 update; before that only as a recorded risk-reduction exception (what the college gate used).
- **Games for a verdict:** the dev read (767 line-instants / 85 games, +0.174 nats se 0.053 vs Kalshi) is the evidence for `on`; the ledger outcome read above is the confirmation. To see the stale-vs-fresh Brier gap at z >= 2 at today's size, NBA needs about 3x the games (about 200 end-game games, about 6 more weeks at 65 per 14 days); NHL and NCAAF have far fewer (NHL 482 judged rows in 4 days, but NHL end-game rows are mostly unpriced already).
- **Recommendation:** load `on` for NBA, NCAAF and NHL in the 01-05 window on the dev evidence (it removes about 15%/17%/50% of late rows, of which 342/84/37 were priced), keep the NBA outcome read running as the check, and revert if the stale rows do not read worse by mid-February. Close #836 only after that load; it stays open until then.
