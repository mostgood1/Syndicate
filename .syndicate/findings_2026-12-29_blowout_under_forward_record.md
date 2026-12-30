# Men's college blowout-under, forward record, 2026-12-29 (US game date)

Rule (coordinator, 2026-12-29): second half, lead 20+, 3:00 to 6:00 left, live total line minus current score at least 4.2 points per minute left, under price -125 or better, line under 60 s old. Group: 30+ lead or 20-29 lead. One record per game, at the qualifying book (Fanatics first if it qualifies, otherwise the best qualifying other book). Flat stake of 1 unit per game, at the logged price. Watcher: `scripts/basketball_hunt/blowout_watch.py`; raw log `~/basketball_lookups/blowout_triggers.jsonl` (laptop). Betting change: no. This is a log, not a test pass: no pass mark was registered before the night.

Caveats: the watcher counted any book for the gap; three of the other-book wins were the only book 2-6 points above the rest (BetMGM outliers); many wins were by under 3 points; ESPN clock trails the screen by 20-60 s; a watcher bug after midnight UTC (wrong quote file) was fixed at about 6:24 PM CT, and restarts reset its memory so Florida fired twice (counted once).

## Fanatics qualifies (fresh, price -125 or better, gap met)

| Game | Group | Under line | Price | Final total | Result | Return (1 unit) |
|---|---|---|---|---|---|---|
| Rutgers-Delaware State | 30+ | 155.5 | -110 | 155 | W | +0.909 |
| Illinois-Seattle U | 20-29 | 177.5 | -110 | 175 | W | +0.909 |
| Evansville-Illinois State | 20-29 | 141.5 | -120 | 141 | W | +0.833 |
| Arkansas-UT Rio Grande Valley | 20-29 | 151.5 | -120 | 151 | W | +0.833 |
| Vanderbilt-Alcorn State | 30+ | 170.5 | -110 | 177 | L | -1.000 |
| Texas A&M-Prairie View | 30+ | 196.5 | -115 | 190 | W | +0.870 |
| Murray State-UIC | 30+ | 173.5 | -110 | 166 | W | +0.909 |

Fanatics: 6-1, +5.26 units on 7 (+75%).

## Fanatics did not qualify, another book did

| Game | Group | Book | Under line | Price | Final | Result | Return |
|---|---|---|---|---|---|---|---|
| Harvard-Bryant | 20-29 | BetMGM | 130.5 | -125 | 126 | W | +0.800 |
| Houston-Texas A&M CC | 30+ | BetMGM | 153.5 | -115 | 153 | W | +0.870 |
| Cincinnati-Bethune-Cookman | 30+ | BetMGM | 154.5 | -118 | 153 | W | +0.847 |
| Florida-LIU | 30+ | BetMGM | 126.5 | -125 | 125 | W | +0.800 |
| South Carolina-SC State | 20-29 | DraftKings | 164.5 | -109 | 162 | W | +0.917 |
| Baylor-Mississippi Valley St | 30+ | BetMGM | 164.5 | -125 | 161 | W | +0.800 |
| Minnesota-UTSA | 30+ | BetMGM | 151.5 | -110 | 147 | W | +0.909 |
| Kansas-LSU New Orleans | 30+ | BetMGM | 150.5 | -125 | 151 | L | -1.000 |
| Northwestern-Chicago State | 20-29 | BetMGM | 161.5 | -125 | 145 | W | +0.800 |
| Texas-East Texas A&M | 20-29 | BetMGM | 175.5 | -115 | 163 | W | +0.870 |
| Iowa State-New Hampshire | 30+ | BetMGM | 140.5 | -118 | 138 | W | +0.847 |
| Michigan State-Penn | 30+ | FanDuel | 178.5 | -114 | 175 | W | +0.877 |
| Oklahoma State-Houston Christian | 30+ | BetRivers | 136.5 | -122 | 139 | L | -1.000 |
| Arizona State-Southern Illinois | 20-29 | FanDuel | 171.5 | -112 | 163 | W | +0.893 |
| UC Irvine-Fresno State | 30+ | FanDuel | 151.5 | -106 | 142 | W | +0.943 |
| Nevada-South Dakota State | 20-29 | BetMGM | 152.5 | -115 | 150 | W | +0.870 |

Other books: 14-2, +12.04 units on 16 (+75%). Together 20-3, +17.3 units on 23 (+75%).

## Not counted
- "Check screen" (60-90 s old line, other books agree): Georgia-North Florida 30+, 174.5 -110 Fanatics (75 s), final 167, W.
- Clock stalled (not triggers): Bowling Green-Aquinas (final 156), Le Moyne-SUNY ESF, Central Connecticut-Elms, Nicholls-College of Biblical Studies.
- No qualifying book: Kansas State-Omaha (final 135, would have won), Iowa-South Dakota (final 117, would have won), Utah State-Pacific (final 134, would have lost).
- Earlier, not in the rule: Ole Miss-Jackson State W6 under (12-28, Fanatics 141.5, loss).

Final: no 20+ lead reached the window after Nevada (UCLA, Utah, LMU, San Francisco, Saint Mary's and Alabama all stayed under a 20-point lead). Table closed 2026-12-30 ~05:10Z.
