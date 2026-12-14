# Rail Watch nightly close -- 2026-12-08 (lane layer2-rail-monitor)

Written 2026-12-09 ~10:15 AM CST. Betting change: no. Read-only against the fleet.

## Why late
The 2:40 AM CST `SyndicateRailClose` slot fell inside the 12-09 Windows Update reboot (shutdown 2:29-2:36 AM CST,
fleet back ~7:29 AM CST); nothing reached `close_auto.log`. Fleet ops re-ran it by hand at 7:45 AM CST (13:45Z), all
graded. The coordinator also reported the 12-08 scheduled run ending rc 1. Cause found in the task itself: its
ExecutionTimeLimit is 45 min, while the 12-08 patch retried the finals fetch for up to 2 h, so a long outage killed
the close mid-retry with no FAILED line; and a missed night was never caught up. `close_auto.py` now (backup
`close_auto.py.bak-20261209`): retries for 35 min, then logs `CLOSE FAILED`; every run also closes any of the 3 prior
nights with no grade file; a crash is logged with its traceback; every run ends with an `exit rc=` line. Failure path
tested with a faked clock (8 attempts, clean FAILED). A task-setting change (3 h limit, 9:30 AM catch-up task) was
blocked by auto mode and is no longer needed.

## 12-08 (first sighting, games from 16:00Z, graded on finals)
- 307 flags, 303 graded over 72 games: hit 48.7% vs fair 49.9% (model 58.5%), hit - fair CI90 [-0.071, +0.050];
  Brier model 0.2588 vs fair 0.2479. At fair within noise; the model's 8.6 pp claimed edge did not show.
- P3 first reading: 58 / 33 games, 44.8% vs fair 49.3%, CI90 [-0.162, +0.088] -- below the point, within noise
  (second night below after 12-03 above). No colour change.
- Later sightings: 245 / 71 games, 49.6% vs 50.1%, CI90 [-0.066, +0.059].
- NCAAB full totals (P5): 98 / 42 games, 49.0% vs 50.3%; overs 18 of 45 (40.0%), CI90 [-0.237, +0.052].

## NCAAB live totals green cell (evcheck/green_cell.py, all days to 12-08)
- gap >= 10: n 361 / 253 games / 20 days, hit 58.7% vs fair 50.2%, CI90 [+0.040, +0.134], flat -110 ROI +12.1%.
- gap >= 10 since 12-01: n 85 / 69 games, 52.9%, CI90 [-0.065, +0.119], ROI +1.1% -- still not significant alone;
  the cumulative edge rests on 11-19..11-30. Keep reading; nothing changes.
- gap >= 20: 65 / 48 games, 53.8% on a claimed 76.6% (the 20 pp+ cap stays right).

## Lead closed today
255a0c421 (q2 alt orders "unpriced in the tag"): a checker re-key gap, not a tag defect (leads.md 94c16c90f);
handed to surface-consistency-oversight.
