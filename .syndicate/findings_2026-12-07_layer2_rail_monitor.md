# Rail Watch nightly close -- 2026-12-07 (lane layer2-rail-monitor)

Written 2026-12-08 ~4:30 AM CST. Betting change: no. Read-only against the fleet.

## Why late
The scheduled close (`SyndicateRailClose`, 2:40 AM CST) exited 1 with nothing logged: it fetched
`/api/board/game-chips` while the 12-08 window batch's drained full down/up had web down (deploys.md
2026-12-08 08:39:54Z). Re-run by hand 10:24Z, all graded. `C:\SyndicateProd\railmon\close_auto.py` now retries
the finals fetch every 5 min for up to 2 h and logs each miss (backup close_auto.py.bak-20261208), so a window
restart no longer kills the close silently.

## 12-07 (first sighting, games from 16:00Z, graded on finals)
- 205 flags, 204 graded over 26 games: hit 49.0% vs fair 45.5% (model 57.4%), hit - fair CI90 [-0.055, +0.129];
  Brier model 0.2338 vs fair 0.2356. At fair within noise; one quiet Monday night.
- P3 first reading: 30 flags / 14 games, hit 30.0% vs fair 45.8%, CI90 [-0.263, -0.015] -- BELOW fair tonight
  (12-03 was above, upward). Two nights in opposite directions: no colour change, keep reading.
- Later sightings: 174 / 26 games, 52.3% vs 45.4%, CI90 [-0.031, +0.170].

## NCAAB live totals green cell (evcheck/green_cell.py, all days to 12-07)
- gap >= 10: n 350 / 244 games / 19 days, hit 58.9% vs fair 50.2%, CI90 [+0.041, +0.135], flat -110 ROI +12.4%.
- gap >= 10 since 12-01: n 74 / 60 games, 52.7%, CI90 [-0.077, +0.120], ROI +0.6% -- not significant on its own.
- gap >= 20: 64 / 47 games, 54.7% on a claimed 76.6% (the 20 pp+ cap stays right).
