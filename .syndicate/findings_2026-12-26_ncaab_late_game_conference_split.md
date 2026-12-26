# Men's NCAAB 5:00-left floor read split by conference / non-conference / conference tournament (amendment 5; 2025-26 corpus; read only, betting change no)

Script scripts/ncaab_late_game_floor_conf.py. CONF = regular-season conference game, NONCONF = regular non-conference, CONFT = conference tournament; postseason excluded. Descriptive floor read, no prices.
```
games with a spot: 6164 {'CONF': 3357, 'NONCONF': 2508, 'CONFT': 299} (postseason excluded)
-- close (<=5)
  CONF                             games  1186  actual  21.69  clock-only  18.33  diff  +3.35 [+2.97, +3.73]  pts/min  4.20
  NONCONF                          games   526  actual  21.75  clock-only  18.56  diff  +3.19 [+2.65, +3.72]  pts/min  4.22
  CONFT                            games   114  actual  21.31  clock-only  17.71  diff  +3.59 [+2.56, +4.66]  pts/min  4.14
-- close, both in bonus
  CONF                             games   427  actual  22.71  clock-only  18.78  diff  +3.93 [+3.32, +4.56]  pts/min  4.40
  NONCONF                          games   189  actual  22.67  clock-only  18.73  diff  +3.93 [+3.03, +4.79]  pts/min  4.39
  CONFT                            games    31  actual  21.68  clock-only  18.64  diff  +3.04 [+1.39, +4.75]  pts/min  4.20
-- close, not both in bonus
  CONF                             games   759  actual  21.11  clock-only  18.09  diff  +3.03 [+2.56, +3.48]  pts/min  4.09
  NONCONF                          games   337  actual  21.23  clock-only  18.46  diff  +2.77 [+2.14, +3.40]  pts/min  4.12
  CONFT                            games    83  actual  21.17  clock-only  17.37  diff  +3.80 [+2.50, +5.15]  pts/min  4.12
-- margin 6-14
  CONF                             games  1303  actual  23.37  clock-only  18.46  diff  +4.92 [+4.56, +5.28]  pts/min  4.53
  NONCONF                          games   683  actual  22.94  clock-only  18.51  diff  +4.43 [+3.94, +4.98]  pts/min  4.46
  CONFT                            games   119  actual  24.95  clock-only  18.02  diff  +6.93 [+5.55, +8.38]  pts/min  4.84
-- margin 20+
  CONF                             games   449  actual  20.09  clock-only  19.08  diff  +1.01 [+0.51, +1.49]  pts/min  3.90
  NONCONF                          games  1020  actual  20.45  clock-only  19.98  diff  +0.48 [+0.13, +0.81]  pts/min  3.98
  CONFT                            games    25  actual  19.52  clock-only  18.26  diff  +1.26 [-1.69, +4.45]  pts/min  3.82
-- all
  CONF                             games  3357  actual  22.08  clock-only  18.54  diff  +3.54 [+3.32, +3.76]  pts/min  4.28
  NONCONF                          games  2508  actual  21.53  clock-only  19.17  diff  +2.36 [+2.10, +2.60]  pts/min  4.18
  CONFT                            games   299  actual  22.89  clock-only  17.92  diff  +4.97 [+4.17, +5.82]  pts/min  4.45
```

## What it says
- Close games (margin <= 5) behave the same in conference and non-conference play: +3.35 [+2.97, +3.73] over 1,186 CONF games, +3.19 [+2.65, +3.72] over 526 NONCONF. With both teams in the bonus both are +3.93.
- Blowouts (20+) score a little more in conference play (+1.0 [+0.5, +1.5], 449 games) than in non-conference play (+0.5 [+0.1, +0.8], 1,020 games): half a point, and most 20+ games are non-conference, which is where the priced 12-08..12-21 set lives.
- Conference-tournament games are the outlier: games decided by 6 to 14 score +6.9 [+5.6, +8.4] over the clock (119 games) against +4.9 in the regular season. Small sample, and they are not in any priced window yet.
- Overall: CONF +3.5, NONCONF +2.4, CONFT +5.0. The gap is mostly mix (non-conference games are more often lopsided).

## How many conference games the forward window will give (last season's calendar, 12-08..12-21: 14% conference; 12-27..01-11: 88%; 01-12..01-25: 99%)
At the rate seen in 12-08..12-21 (about 42% of games get a priced 5:00 spot) that is roughly 19 CONF priced spots a day from 12-27. By 01-11 (16 days): about 300 CONF spots, so about 90 close, 70 at 20+, 110 at 6-14, and about 30 close with both in the bonus (not enough: that cell needs until about 01-26 for 60).
