# NBA rebounds picks "trail the fair by 17 points": real fault or small sample? -- area `nba-props`. Betting change: no (read-only).

Data: `cheatsheets/nba/<D>.json` + `.reconciled.json`, 2026-11-13..12-23 (copied read-only), graded with `scripts/cheat_sheet_scorecard.day_bets`
and `cell` (the scorecard's own code, 95% bootstrap over games). I could NOT reproduce the cheat-sheets audit's "46 bets, -17 [-30, -3]" for
rebounds. Nearest cells: `consistency` threes 46 bets -16.2 [-29.9, -3.9] (this looks like the audit's number), `consistency` rebounds 50 bets
-13.7 [-27.4, -0.1], `hot_streaks` rebounds 47 -12.1 [-24.7, +1.0].

## Verdict: not a fault in the rebounds projection; a small-sample cell in streak-driven sections
- Our own rebounds projection, every graded sheet row (not just featured ones), 1,025 rows: mean(projected - actual) = -0.18 rebounds
  (actual 5.60, projected 5.42); MAE 2.18. No band is off by more than 0.6 (the 0-3 band is -0.58, the 9-12 band +0.29).
  Rebounds is the LEAST biased counting stat (points -0.78, PRA -1.05, assists -0.21, threes -0.04).
- Model vs the books' de-vigged price on those rows: Brier(model) - Brier(book) = +0.0007 (overs, 488) and +0.0010 (unders, 537): level.
  Over won 48.6% vs 50.1% market, under 53.1% vs 51.5%: no side problem.
- The losing cells are not sim-backed sections. `consistency` and `hot_streaks` pick on recent hit rate; the `picks` section (sim-backed)
  had 7 rebounds bets, 3-4. `sim_edge` rebounds: 48 bets, -7.0 [-19.5, +6.2].
- Multiple looks: of 37 NBA section x market cells with 30+ bets on 5+ games since 11-13, 3 have their excess interval wholly below 0 and 0
  wholly above (consistency rebounds, consistency threes, pvp_scorers PRA). At a one-sided 2.5% about 1 in 37 is expected, so 3 is a little
  more than chance and says the streak sections lose, not that rebounds projections are wrong.
- Pooled "featured" rebounds (every section), 208 bets on 129 games: -5.6 [-11.4, +0.5].

## For tomorrow's Christmas games
Nothing to switch for the rebounds projection. If anything is acted on, it is the streak sections (consistency, hot streaks): for rebounds
they trail the price on 50 / 47 bets; the cheat-sheets owner owns those rules. No fix built (no fault found).
