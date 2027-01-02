# NFL live receptions at halftime vs the in-play market (2026-12-23, nfl-props-owner)

Read-only. Betting change: no. Nothing loaded. Script: `C:\SyndicateProd\research\nfl_liveprops\grade_live_rec.py`
(same method as `fit2.py`: R0 = actual + pregame close x remaining fraction, against the in-play median line at the
halftime window, kickoff+100..125 min).

## Why this could be graded now
The `player_box_final` archive had no receptions. PR 353's `scripts/backfill_nfl_stat_box_archives.py` re-read all 273
archived finals from ESPN (273 written, 0 unread, one GET each at a 1.5 s pause, into a scratch root on this PC) and
the quote log already carries receptions lines (`quotes_compact.json`: 2,280 receptions keys).

## Population
- Captures: the frozen old-fleet copy of `live_prop_capture` (21,266 rows, to 12-22 08:38Z); laptop captures after
  that and the 11-01..11-03 files the read-only login cannot open are NOT in it.
- Halftime states with a pregame close, an in-play quote and a final: **1,214 states / 114 games**.
- Dropped: no pregame close 7,688, no in-play quote 154, no final 33.

## Result
- MAE of R0 minus market: **+0.230 receptions [+0.182, +0.279]** (game-clustered bootstrap, 2,000 draws; positive =
  the market is closer). The market beats the rescale, as it did for yards.
- When R0 disagrees with the in-play line by >= 1 reception: its side hit **56.1% (n 264)**. Binomial 95% roughly
  [50, 62]: not distinguishable from a coin, and it points the opposite way to the MAE. One look, not pre-registered.
- Over the in-play line hits 44.4%; mean(final - live) +0.14: the right skew is priced, as for yards.

## Decision
No live receptions display or sim cell. The next test, if anyone wants one, is a registered one: a side rule
fixed BEFORE the read, graded on weeks 17-18 and the playoffs from the live archive, not this sample.
