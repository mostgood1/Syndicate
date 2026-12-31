# College basketball sim noise at 200 runs (2026-12-31)

betting change: no. Read-only measure; nothing loaded.

## Pregame (12-31 pregame_sim files, 200 draws per game, 41 men's and 71 women's games)
Bootstrap of the recorded draws (margin and total drawn separately; home win = share of draws with margin > 0). Average over games of the standard error of the published number:

| runs | men margin / total / home win | women margin / total / home win |
|---|---|---|
| 200 (today) | 1.05 / 1.13 / 3.2 pp | 1.01 / 1.04 / 2.7 pp |
| 400 | 0.74 / 0.80 / 2.3 pp | 0.70 / 0.73 / 1.9 pp |
| 1000 | 0.47 / 0.51 / 1.4 pp | 0.45 / 0.46 / 1.2 pp |
| 2500 | 0.30 / 0.33 / 0.9 pp | 0.28 / 0.29 / 0.8 pp |

So the pregame margin and total move about +/-1 point from draw noise alone, the home win chance about +/-3 pp.

## Live (12-30 live_gameline_ledger, full-game rows, 200 runs each)
CORRECTION (same day): `model_home_win_prob` means the home-win chance only on `market: h2h` rows. On `totals` rows it is the over chance and on `spreads` rows the cover chance, so the first version of this table, which paired rows across markets, was wrong. Pairs below are consecutive ticks of the same game AND the same market, same score and period, 0 to 75 s of game clock apart. Script: `scripts/basketball_hunt/college_live_tick_noise.py` (patched to pair per market).

| market | men n | win-chance diff SD | margin diff SD | total diff SD | women n | win-chance diff SD | margin SD | total SD |
|---|---|---|---|---|---|---|---|---|
| h2h (home win) | 402 | 2.6 pp (3.7 pp before calibration) | 1.08 | 1.50 | 99 | 3.8 pp (3.8 raw) | 0.88 | 1.55 |
| totals (over chance) | 471 | 8.7 pp | 1.01 | 1.51 | 135 | 12.6 pp | 0.83 | 1.53 |
| spreads (cover chance) | 452 | 10.8 pp | 1.03 | 1.49 | 88 | 6.6 pp | 0.87 | 1.47 |

Proven: the rail's home-win chance (h2h rows) moves 2.6 pp (men) and 3.8 pp (women) between reads, SD of a difference, which is about what 200 runs give (SE 1.8 pp per read, so 2.5 pp for a difference). The margin and total means move about 1 and 1.5 points between reads.
The over and cover chances on totals and spread rows swing 7-13 pp because they depend on where the book line sits relative to our mean; a one-point move in the line or mean moves that chance by several pp. That is not a sim-noise problem and has no connection to the home-win number.
Not proven: whether the margin and total noise of about 1-1.5 points per pair is draw noise (expected 1.0-1.5 for 200 runs) or includes real change in state; the home-win figure agrees with draw noise, so there is no sign of a second source.

## Recommendation
- Live home-win chance (rail): no smoothing needed on this evidence; round to a whole percent.
- Live margin and total: show whole points; do not call a move under 1.5 points a change.
- Field trap for anyone pairing or averaging ledger rows: `model_home_win_prob` is the over chance on totals rows and the cover chance on spread rows. Filter on `market == "h2h"` before treating it as a win chance.
- 400 runs would cut draw noise by 30%; 1000 by 55%. Cost not measured for college.
