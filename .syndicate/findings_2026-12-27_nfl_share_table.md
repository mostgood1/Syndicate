# Findings: NFL share table vs Ask's similar-spot method (2026-12-27; registered in prereg_2026-12-27_nfl_share_table.md, script committed in 6d2e8d803 before scoring)

Test: 2025 and 2026 regular season through week 15, rows of the same player-game index Ask uses, scored once, at the end of Q1, Q2 and Q3. Fit and A's pool: seasons up to 2024. Receptions 17,031 rows / 496 games; carries 6,271 rows / 495 games. Intervals: game-clustered bootstrap, 2,000 draws.

| stat | RMSE A (Ask) | RMSE C (table + in-game blend) | pooled Brier A | Brier C | gain A-C [95%] |
|---|---|---|---|---|---|
| receptions | 1.360 | 1.411 | 0.1440 | 0.1483 | -0.0043 [-0.0054, -0.0031] |
| carries | 3.197 | 3.131 | 0.1400 | 0.1384 | +0.0016 [+0.0001, +0.0031] |

Verdict by the registered rule: **NOT KEPT as the default; partial.** Carries pass both tests (RMSE lower, interval above 0, though the Brier interval barely clears 0 and all three checkpoints do not agree: at the end of Q3 A's Brier is slightly better). Receptions fail: the table with the in-game blend is clearly worse than Ask.

Side readings (B, the table with no in-game blend, is secondary and cannot decide): for receptions B is slightly better than A (Brier gain +0.0009 [+0.0002, +0.0017], RMSE 1.349 vs 1.360), so the blend weight I registered (20 team plays) hurts there; for carries B is much worse than A (-0.0101), so the in-game count matters a lot for carries. Neither is a registered result; a re-tuned blend would need fresh games.

What this says in plain terms: Ask's similar-spot method is already about as good as a margin-by-quarter share table for receptions. Team margin and quarter are largely absorbed by what it already conditions on (clock, margin, stat so far against his usual). A carries table helps a little, mostly early in the game, because the table knows how much more a team runs when ahead.

Not done: yards, snap share as a predictor (the `snap_counts` column was descriptive only; snap counts exist only for 2025-26 so they could not be fit), pass-attempts by QB. The table is saved on the laptop as `~/nfl_work/nfl_share_table.csv` (stat, usage tier, quarter finished, margin bucket, rate per team play, team plays left).
