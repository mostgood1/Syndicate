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
Pairs of consecutive ticks of the same game with the same score and period and 0 to 75 seconds of game clock between them. `scripts/basketball_hunt/college_live_tick_noise.py`. Spread (SD) of the difference between the two reads:

| time left | men n | margin | total | home win | women n | margin | total | home win |
|---|---|---|---|---|---|---|---|---|
| over 30 min | 69 | 1.47 | 1.97 | 10.1 pp | 0 | | | |
| 20-30 min | 82 | 1.41 | 1.52 | 14.4 pp | 17 | 1.33 | 1.76 | 14.0 pp |
| 10-20 min | 246 | 0.71 | 1.07 | 15.4 pp | 5 | too few | | |
| 3-10 min | 71 | 0.62 | 1.50 | 12.1 pp | 60 | 0.82 | 1.31 | 11.0 pp |
| under 3 min | 29 | 0.70 | 1.74 | 11.5 pp | 71 | 0.49 | 1.54 | 17.6 pp |

Proven: two live reads with no score change differ by about 0.5-1.5 points in margin, 1-2 points in total, and 10-15 percentage points in home win chance (SD). The ledger's own `prob_std_err` is about 1.8 pp, so draw noise alone would give about 2.5 pp for a difference of two reads. The win-chance gap is 4-6 times that.

Not proven: why. The clock moves up to 75 s between the two reads and the win chance is steeper late, so part of the gap is real change in the game state (possession, fouls, time). I did not separate that from re-seeding. Treat the 10-15 pp as an upper bound on noise and the draw-only 2.5 pp as the lower bound.

## Recommendation
- Live margin and total: show whole points (round to 1 point or nearest 0.5). A one-decimal live number implies precision the reads do not have.
- Live win chance: round to whole percent at most and do not flag a move under 5 pp as a change; smoothing (average of the last 2-3 reads) is worth a trial but would change what the rail shows, so it needs Amyn's call and is not made here.
- 400 runs would cut draw noise by 30%; 1000 by 55%. Cost is not measured for college (NBA timing in the 100-run write-up does not carry over).
