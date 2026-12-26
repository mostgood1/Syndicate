# Men's NCAAB 5:00-left floor read, rules B1 and B2 (2025-26 ESPN play-by-play, 6,269 games; basketball owner; read only, betting change no)

Registered in `prereg_2026-12-26_ncaab_totals_timing.md` (amendment 1) before this ran. Script `scripts/ncaab_late_game_floor.py`. Q1 only ("is it true on the floor"): no prices here.
Spot = last play before 5:00 left in the second half. "Clock alone" = the game's own points per second since tip x seconds left. Regulation points only (326 of 6,269 games went to OT; their OT points are not counted).
Intervals: game-clustered bootstrap, 2,000 draws.

```
games with a 5:00 spot: 6269; reached OT: 326
ALL                                games  6269  actual  21.88  clock-only  18.77  diff  +3.11 [+2.96, +3.28]  pts/min  4.25
-- margin bands
margin 0-2                         games   860  actual  21.36  clock-only  18.29  diff  +3.07 [+2.65, +3.51]  pts/min  4.14
margin 3-5                         games   999  actual  21.94  clock-only  18.42  diff  +3.53 [+3.13, +3.94]  pts/min  4.25
margin 6-9                         games  1087  actual  23.32  clock-only  18.29  diff  +5.04 [+4.63, +5.45]  pts/min  4.53
margin 10-14                       games  1059  actual  23.32  clock-only  18.62  diff  +4.70 [+4.27, +5.12]  pts/min  4.53
margin 15-19                       games   752  actual  21.46  clock-only  18.83  diff  +2.63 [+2.10, +3.15]  pts/min  4.17
margin 20-99                       games  1512  actual  20.31  clock-only  19.69  diff  +0.62 [+0.35, +0.90]  pts/min  3.95
-- blowout cut-off rule: smallest M in (12,15,18,20) with next-5:00 pts/min >=15% below all-game average 4.249 (limit 3.611)
  M=12: games 2850 pts/min 4.109 no
  M=15: games 2264 pts/min 4.022 no
  M=18: games 1785 pts/min 3.976 no
  M=20: games 1512 pts/min 3.951 no
CHOSEN M: None
-- close (<=5) by bonus state (7+ team fouls in the half = bonus, 10+ = double)
close, neither in bonus            games   451  actual  20.70  clock-only  17.81  diff  +2.88 [+2.28, +3.48]  pts/min  4.01
close, one team in bonus           games   751  actual  21.42  clock-only  18.35  diff  +3.08 [+2.61, +3.53]  pts/min  4.15
close, both in bonus               games   657  actual  22.63  clock-only  18.75  diff  +3.88 [+3.39, +4.38]  pts/min  4.39
close, a team in double bonus      games   429  actual  22.66  clock-only  18.98  diff  +3.68 [+3.03, +4.29]  pts/min  4.39
-- same, all margins
bonus neither                      games  1474  actual  20.92  clock-only  18.20  diff  +2.72 [+2.36, +3.08]  pts/min  4.06
bonus one                          games  2543  actual  21.62  clock-only  18.78  diff  +2.84 [+2.59, +3.11]  pts/min  4.20
bonus both                         games  2252  actual  22.81  clock-only  19.13  diff  +3.68 [+3.38, +3.97]  pts/min  4.43
```

## What it says
- **Every kind of game scores MORE than the clock alone says in the last 5:00** (all games +3.1 points over 6,269): fouling, free throws and the clock stopping lift late scoring. The baseline is biased low, so "above clock-only" is not an edge by itself.
- **B1 (blowout under): not supported by the pre-registered rule.** No cut-off in {12,15,18,20} had the next 5:00 scoring 15% below the all-game average (the best, margin 20+, is 7% below: 3.95 vs 4.25 points per minute). Under the rule written first, B1 stops here. Relative to the other margins, though, 20+ games score about 2.5 to 4 points less than games decided by 6 to 14 (+0.6 vs +4.7 to +5.0 over the clock). That is a real difference on the floor; whether the book already knows it is Q2.
- **B2 (close-game over): partly.** Games decided by 5 or less score +3.1 to +3.5 over the clock, which is about the all-game figure (+3.1), not above it. The extra is in games decided by 6 to 14 (+4.7 to +5.0). Within close games, teams in the bonus matter: both teams in the bonus +3.9 [+3.4, +4.4] over 657 games, against +2.9 [+2.3, +3.5] over 451 games with neither. That supports "esp with teams in the bonus", about one point.
- Not yet done: both teams' free-throw %, trailing-team fouling habit, and Q2 (real DraftKings price after the vig).

## B2 add-on: free-throw shooting and the trailing team's fouling (scripts/ncaab_late_game_floor_ft.py)
```
close games with both teams' prior FT%: 1720 of 1859
median of the two teams' mean FT%: 0.718
close, FT% below median            games   860  actual  21.36  clock-only  17.98  diff  +3.39 [+2.95, +3.82]  pts/min  4.14
close, FT% at/above median         games   860  actual  21.94  clock-only  18.69  diff  +3.25 [+2.81, +3.69]  pts/min  4.25
-- trailing team's fouls in the 3:00 before the spot (spot at 5:00: clock 300..480)
close, trailing 0-1 fouls          games   951  actual  21.26  clock-only  18.20  diff  +3.06 [+2.68, +3.44]  pts/min  4.12
margin 6-14, trailing 0-1 fouls    games  1211  actual  23.09  clock-only  18.38  diff  +4.71 [+4.31, +5.09]  pts/min  4.48
close, trailing 2+ fouls           games   732  actual  22.20  clock-only  18.57  diff  +3.64 [+3.14, +4.10]  pts/min  4.30
margin 6-14, trailing 2+ fouls     games   935  actual  23.63  clock-only  18.54  diff  +5.09 [+4.62, +5.53]  pts/min  4.59
```
- Free-throw shooting does not matter: close games with weaker free-throw teams +3.4 [+3.0, +3.8] (860 games) vs stronger +3.3 [+2.8, +3.7] (860). FT% is walk-forward (each team's earlier games only).
- The trailing team's fouling matters a little: 2+ fouls by the trailing team in the 3:00 before the spot, +3.6 [+3.1, +4.1] (732 games) vs 0-1 fouls +3.1 [+2.7, +3.4] (951). About half a point; the intervals overlap, so this is suggestive, not shown.
- Same direction in games decided by 6 to 14 (+5.1 vs +4.7). Q2 (is it in the price) is still to do.
