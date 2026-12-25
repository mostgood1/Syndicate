# NBA combinations, second pass: results (rules in PREREG_PASS2.md, written before any result)

Run: `python scripts/scouting_nba_combos2.py --out-dir <dir>`. 153,670 player-games, 7 regular seasons; fit 2019-20..2022-23, choose 2023-24, secondary 2024-25 (seen), **primary test 2025-26 (fresh, never looked at before this run)**. Peak memory 313 MB, 17 s.
"Out" is from the box score (a top-4 trailing-minutes player with 0 minutes). **This assumes the absence was known before tip**; it also counts coach's decisions. Not the injury report.

| combination (primary outcome) | fresh affected cases | games | improvement over singles (fresh) | seen 2024-25 | lower bound | verdict |
|---|---|---|---|---|---|---|
| 1 two or more top-4 teammates out (points) | 4,159 | 482 | +0.009% | +0.012% | +0.005% | FAIL (bar 2%) |
| 2 top-2 teammate out x back-to-back (minutes) | 1,322 | 169 | -0.07% | -0.01% | -0.37% | FAIL |
| 3 big favourite x back-to-back, starters (minutes) | 143 | 42 | -0.04% | +0.14% | -0.44% | THIN |
| 4 early-pull coach x big favourite, starters (minutes) | 108 | 38 | -0.15% | -0.06% | -0.27% | THIN |
| 5 both teams missing a top-2 player: total vs closing total | 176 games | 176 | -7.4% (error vs line gets worse) | +11.6% | -24.6% | FAIL |
| 6 home missing top-2, away not: margin vs closing margin | 248 games | 248 | -5.0% | -6.9% | -13.3% | FAIL |

Secondary (not graded): minutes, rebounds for 1-4 and the other half of 5-6 are in `combos_pass2.csv`; all within about 0.3%. Assists are only through 2024-25 (2025-26 lineup source has none).
The single notes themselves work on minutes (for example, "two or more teammates out" lowers the minutes error from 5.40 to 5.21 on the 4,162 affected player-games), and the product term adds nothing on top. For points the single-note gain is 0.3%.
Holm over the six primary tests. 2019-20 has no rows in the team-level tables (the line join did not return those games; not investigated), so combos 5-6 are fitted on 2020-21 to 2023-24.
Verdict: **no combination beats its single notes or the closing line on fresh data.** NBA combinations closed on this evidence; next, the same method once for NFL.
