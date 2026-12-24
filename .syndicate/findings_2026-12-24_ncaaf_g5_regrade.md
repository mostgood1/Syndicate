# NCAAF live totals (rail rule G5): regrade from raw ledger rows (evaluation owner, 2026-12-24, read-only, betting change no)

Question: G5 (NCAAF live totals, gap 10+, quote 30 s or less) shows green on the rail while the registry row `("ncaaf","totals","full","live")` says PROVEN_LOSES. Has the green earned its place?

## Method
- Rows: fleet `ncaaf_source/data/live_gameline_ledger/*.jsonl`, totals, full game, `game_state=live`, 10-01 to 12-23 (159,931 live rows, 470 games). Finals: ESPN scoreboard (FBS), 462 of 470 matched, ties on the line dropped.
- STRICT = `live_state_as_of <= quote_updated_at` (the strict feed's rule). One row per (game, line, score). Brier gap = model minus market fair on P(over); `hit-fair` = side the model prefers hits minus the de-vigged fair for that side.
- Intervals: bootstrap over GAMES (the cluster), 2,000 draws, seed 7. Scripts: `scripts/evaluation_feeds/ncaaf_live_totals_regrade/` (fetch via `ssh syndicate-ro "grep -r -h -F '\"market\":\"totals\"' .../ncaaf_source/data/live_gameline_ledger"`, finals via `fetch_finals.py`).
- Coverage caveat: 40 dates, but the weekday dates have 1-6 games each. Post-11-09 the weight is on four Saturdays (11-14, 11-21, 11-28; 11-27 and 12-04 smaller).

## Where the PROVEN_LOSES row came from
`measured_market_skill.py`, added 2026-09-14 in commit `17c8208e8` (accuracy-assessment-0914). It is a POINT-ESTIMATE test, not the rail's: total MAE of the model mean versus the live line, 75 games, "2026 weeks 1-2 live", all rows in every game phase: model 10.28, line 8.40, +1.88 [+0.79, +3.04]. It is hand-kept, never refreshed, and `as_of` is null.
Same metric, same strict rows, quote 120 s or less, re-read today:

| window | games | MAE model - line [95%] |
|---|---|---|
| 09-15..10-31 | 220 | +0.60 [+0.18, +1.01] |
| 11-01..12-23 | 241 | -0.01 [-0.43, +0.41] |
| 11-26..12-23 | 90 | -0.19 [-0.75, +0.43] |

So the row measured a real early-season loss, and on its own metric it now reads PARITY.

## The regrade (G5 rows, strict, quote <= 30 s, gap >= 10)
| window | games | Brier gap [95% game CI] | hit - fair |
|---|---|---|---|
| all dates (to 12-23) | 443 | +0.0086 [-0.006, +0.024] | |
| through 11-08 | 239 | **+0.0569 [+0.031, +0.081]** (model WORSE) | -2.8 pp [-8.3, +2.6] |
| 11-09 on | 204 | **-0.0219 [-0.040, -0.004]** | **+13.5 pp [+8.0, +19.1]** |
| 11-26..12-23 | 89 | -0.0244 [-0.046, -0.001] | |
| 12-03..12-23 | 26 | -0.0072 [-0.038, +0.023] | |

There is a regime break between the 11-07 Saturday (+0.12) and the 11-14 Saturday (-0.04). The rail's own record "112 games, 11-05..12-02, Brier -0.040" straddles it and so is not one population.
The cause of the break is NOT identified. Changes that landed in that window: lane-age gate ON 11-08 00:43Z (NCAAF refused 0 rows, so probably not it), score-change rule 11-08 (ncaab only), quote ceiling 120 s 11-11 (`0f6e4a723`). Do not credit any of them.
Fragility: of 19 post-11-09 dates, 4 carry 150 of 204 games. Leaving out 11-28 alone gives -0.0154 [-0.034, +0.005] (CI touches zero). Leave-one-date-out stays negative on the mean for every date.
Against the strict feed's bar (CI upper < 0, LODO < 0, >= 60 games, >= 5 dates) the post-11-09 population passes by my read; the fleet feed reports 41 games for 11-26..12-23 where I count 89-90 on ESPN finals, so its finals source looks to be missing about half the games. To check next, on the fleet side.

## Time in game (the user's question), same population, 11-09 on
G5 (quote <= 30 s, gap >= 10), hit - fair by share of regulation elapsed: Q1 +11.7 pp [+1.6, +21.3] (119 games), Q2 +14.2 [+5.6, +22.7], Q3 +14.0 [+6.7, +21.4], Q4 +10.6 [+5.2, +15.9]. For NCAAF totals the edge is flat across the game; no quarter stands out. The pre-11-09 ledger rows carry no period or clock, so no time read exists for them. The same slice is owed for college basketball (halves and minutes left).

## Verdict
1. The registry PROVEN_LOSES row is stale, measured on 75 games of 09-14 with a different metric and no refresh. It does not describe the rows G5 selects.
2. G5's green has earned a PROBATIONARY place on the 11-09-on record (204 games, Brier -0.022 and +13.5 pp over fair, both with game-clustered intervals excluding zero), NOT a proven one: it lost clearly before 11-08, the cause of the change is unknown, it rests on about four Saturdays, and the fair price is the de-vigged market, not a bettable price (a -110 vig is about 2.4 pp a side).
3. In ON mode the registry row would NOT revoke G5 alone: `_static_rows_yield` drops a static row once a dated decided row (the 28-day scorecard, PARITY) exists. What it would still do is keep the registry stake multiplier 0.5298 (min across sources). Reconciling is a stake change, so it is not made here.
4. Do not switch the shared grade to ON for this cell until the registry row is re-measured on the current regime.

## Why the strict feed held 41 games, not about 90 (coordinator ask 2)
`strict_live_cells.final_for` matched teams on the first 7 characters of the normalised name. The ledger carries the odds feed's full name ("Utah Utes"); a board chip with the school alone ("Utah", "Iowa", "Ohio", "Toledo", "Akron", "Tulsa") normalises to under 7 characters, so `utah` never equals `utahute`. Replaying the rule offline on 90 games from 11-26..12-23 with ESPN `location` names as the chip name: the old rule matches 43 (the feed read 41), the new rule 82. With ESPN short names (e.g. "Jax State") the new rule gets 69, the rest need an alias. I could not read the board chips themselves (read-only ssh has no HTTP), so the chip spelling is the inferred part; the match counts are measured.
Fix in this PR: containment match (4+ chars on the shorter side), both teams required, the longest shared name wins, an ambiguous pair returns no final, and every cell now records `finals_unmatched` / `events_seen` and the log line prints them. It changes grades only by adding games the feed was dropping. Other sports: NCAAB/WNCAAB/NBA/NHL graded 988/351/183/201 games against 1,434/455/220/234 ledger events over a window a few days wider, so none looks as bad, but only the new counter will say; read it after the next fleet load.
Bias note: games lost to a name mismatch are not random (short school names, mostly mid-major and Group of Five), and G5 itself is a mostly Group of Five rule.
