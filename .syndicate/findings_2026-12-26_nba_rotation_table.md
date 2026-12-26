# NBA rotation table vs the current Ask model: NOT KEPT as a replacement; a blend is worth a fresh test (run 2026-12-26; betting change: no)

Rules: `prereg_2026-12-26_nba_rotation_table.md`, committed (5d1d7fcf4) before the comparison was run. Scripts `scripts/nba_player_rotation_rows.py`, `scripts/nba_player_rotation_table.py`; raw `data_2026-12-26_nba_rotation_table_result.json`. One evaluation run, nothing changed after reading it.

## What was built
`~/rotation_work/nba_player_rotation_table.csv` (laptop, not in the repo): 657 players with ESPN ids and names, fit on all 1,611 regular-season games from 2025-10-21 to 2026-12-23 (non-overtime). Columns: `espn_id, name, team, role, games, avg_min`; minutes by quarter `min_q1..min_q4`; `sit_rate_q2/q4` (share of games he sits at all in that quarter), `n_sit_q2/q4`, `exit_clock_q2/q4`, `return_clock_q2/q4` (median game-clock seconds left when he first leaves and first returns; 720 = at the start of the quarter); Q4 minutes by the team's margin after Q3 `q4min_close` (0-8), `q4min_mid` (9-14), `q4min_blow` (15+) with `n_close/n_mid/n_blow`; foul loss `q4min_ratio_with_4plus_fouls` (+ `n_4fouls_q3`) and `second_half_min_ratio_with_3plus_fouls` (+ `n_3fouls_half`); points per minute by quarter `ppm_q1..ppm_q4`; `minutes_observed`. Every player value is shrunk toward his role (starter 28+ minutes, rotation 16-28, bench) with the weights in the registration. On-floor time is rebuilt from substitutions and matches box-score minutes within 1 minute for 99.7% of non-overtime player-games.

## Out-of-sample check at the end of the third quarter (fit on the first 70% of games, to 2026-04-07; test the last 30%: 484 games, 9,023 player-games with 6+ minutes in Q1-3; this window includes the season's end and the first two months of 2026-27)
| | Brier, mean of P(Q4 pts >= 2,3,4,5) | gain vs current (A minus model), game-clustered 95% | Q4 minutes MAE |
|---|---|---|---|
| **All players** A current Ask model | 0.2091 | | 2.770 |
| C table (registered primary) | 0.2048 | +0.0043 [+0.0016, +0.0070] | 2.782 |
| B table, no in-game information | 0.2038 | +0.0053 [+0.0020, +0.0088] | 2.784 |
| D average of A's and C's minutes, C's rate | 0.2022 | +0.0068 [+0.0052, +0.0085] | **2.672** |
| **Starters** A | 0.2143 | | 2.620 |
| C | 0.2163 | -0.0020 [-0.0050, +0.0009] | 2.706 |
| B | 0.2128 | +0.0014 [-0.0027, +0.0053] | 2.703 |
| D | 0.2128 | +0.0015 [-0.0002, +0.0033] | **2.564** |

**Registered verdict: NOT KEPT.** The keep rule needed the table (C) to win on both minutes MAE and Brier in BOTH populations. C wins Brier for all players but its minutes are no better than the current model's (2.782 vs 2.770), and for starters it is worse on both.

## Reading
- The current model's minutes, which use this game's share of minutes, are about as good as the table's usual-pattern minutes; the table adds a better prior on scoring rate for the many non-starters (the Brier gain for all players), which is where the current model has no prior.
- The blend D (secondary, not allowed to decide) is better than A on every number: all players Brier +0.0068 and minutes MAE 2.67 vs 2.77; starters minutes MAE 2.56 vs 2.62 and Brier +0.0015 (interval touches 0). It is a candidate, not a result: it was one of four variants read from the same test games.
- What I'd do: do NOT replace the model with the table; consider D after a fresh pre-registered check on games from 12-24 on (not yet played in this file) with D as the single primary, using the table in `~/rotation_work` fit through 12-23.
- The foul-loss ratios show why the sample is thin: role-level ratios are 1.00 (starters), 0.93 (rotation) and 1.01 (bench) for players with 4+ fouls after Q3, so foul loss at that point is small once the fouled-out cases are excluded.
