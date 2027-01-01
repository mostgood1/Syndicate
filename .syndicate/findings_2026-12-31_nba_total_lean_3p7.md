# The "+3.7" (simulated NBA total above the engine's own target): it was two regimes, and the lean ended on 12-08 (nba owner, read-only, 2026-12-31)

**One line:** the +3.7 was an average of +5.4 (562 smart_sim files, 396 before 12-08) and -0.3 (166 files from 12-08 on). The 12-08 load of item R
(`nba_engine_config.json`, `exact_target_calibration: true`, written 08:30:27Z) closed it. Today's numbers do not run high; older ones did.

## 1. Is it still in December? Without overtime?
Realized `score.total_mean` minus the engine's own target total, per game file (`target_home_points + target_away_points`):

| period | games | mean gap | se |
|---|---|---|---|
| 10-09..12-07 | 396 | +5.44 | 0.19 |
| 12-08..12-31 | 166 | -0.31 | 0.15 (SD 1.91 = the 100-run noise, 1.95) |

Daily means step from +4.2 (12-07) to -0.9 (12-08) and stay within +-1.3 through 12-31. Overtime: the sim's own `regulation` and `full`
histograms differ by 0.0 and 0.5 points in the two files I opened (11-20 ATL_CHA 223.0 / 223.0; 12-20 ATL_OKC 228.0 / 228.5), so overtime is not the
source. I did not strip overtime from the finals: `recon_games` carries no period count, so real overtime games cannot be identified there.

## 2. Against final scores, and the book (541 games with sim total, book total and final; `scripts/basketball_hunt/nba_total_vs_final.py`)
`pred_total` in game_cards is the smart-sim total (CHA_SAS 208.73 equals the file's score). "Book" is the `total` column of game_cards (the odds-feed
consensus at the card's last write; I cannot show it is the close).

| games | n | final | sim | sim - final | book | book - final | sim closer than book |
|---|---|---|---|---|---|---|---|
| before 12-08 | 384 | 225.6 | 229.6 | +3.99 (se 0.97) | 227.0 | +1.38 | 41% |
| 12-08 on | 157 | 223.6 | 223.9 | +0.34 (se 1.33) | 223.4 | -0.17 | 52% |

So before 12-08 our shown total ran about 4 above the finals and about 2.6 above the book; since then it is within noise of both (n=157, one slate month).
Mean absolute error vs finals: sim 13.3 vs book 13.5 since 12-08 (15.4 vs 14.5 before).

## 3. Where it came in
Not pace, free throws or overtime on this evidence. It was the step that scales to the target: the old engine landed +6.21 [5.79, 6.71] over its own
target in the lane's 81-game replay (11-17..11-28), with the exact-target solver terms for bonus trips and end-game fouling
(`6f092c743`, default off since 10-14) the part that was missing; ON replays at -0.19 [-0.58, +0.26], matching the live files above.
I did not re-decompose it by component myself; the lane's replay did (H-OS1).

## 4. Player points
The same lane measured served player prop means moving <= 0.001 MAE between OFF and ON (H-OS2), i.e. the team overshoot was not in the player means. I did not
re-verify that. Summing `players[].pts_mean` per game does not give the team total in either period (209.0 vs 223.0 on 11-20, 203.1 vs 228.0 on 12-20: the
prop pool is a subset of the roster), so that sum cannot test it.

## Consequence
- Pages: no "NBA totals run high" note is needed for current numbers.
- Anything that used the NBA sim total from before 12-08 (backtests, calibration fits, edge counts) carries a +5.4 lean on that total. Cut such analyses at 12-08.
- Nothing to write up as a default-off fix: it is already loaded.

## Smallest timing check that touches no live worker
The pregame engine persists each game's inputs (`nba_source/data/processed/engine_inputs/<date>/<HOME>_<AWAY>.pkl`, about 100 KB). One such file read
over the read-only channel is enough to run the engine here, no raw tree needed: one game at n = 100, 400, 1,000, 2,500, one process, `nice -n 19`,
`/usr/bin/time -v` for wall time and peak RSS, a hard `ulimit -v` of 3 GB. It is a pickle, so it would be loaded only with your go-ahead, since unpickling runs code
(it is our own pipeline's artifact, but I will not open it unasked). Nothing is run on the fleet.
