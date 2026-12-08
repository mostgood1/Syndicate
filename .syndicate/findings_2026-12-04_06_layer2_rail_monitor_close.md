# Rail Watch nightly close: 12-04..12-06 backfill (lane layer2-rail-monitor)

Written 2026-12-07 ~12:45 PM CST. Read-only against the fleet. Betting change: no.

## Why the close stopped after 12-03

The nightly close was a Claude **session cron** (b0d262f9, `47 0 * * *`). A session cron lives only as long as its
session; when the session ended the cron went with it, and 12-04, 12-05 and 12-06 were never graded. Nothing on the
fleet was wrong. The readings (`C:\SyndicateProd\railmon\readings\flags.jsonl`) kept flowing from the Windows task
`SyndicateRailWatch`; only the grading step was missing.

## Fix

- `C:\SyndicateProd\railmon\close_auto.py` (repo copy `scripts/rail_monitor/close_auto.py`) does the scripted part of
  the close: finals by date (`game-chips?date=D`), `grade_day.py --pop-start <D>T16:00`, `dash\perf_build.py`, a
  render-only Rail Watch tick. Log: `close_auto.log`.
- Windows task **`SyndicateRailClose`**, daily 2:40 AM CST, start-when-available, 45-min limit, user Amyn interactive
  (same principal as `SyndicateRailWatch`). First run 12-08 2:40 AM CST (closes 12-07).
- `grade_day.py` bug found by the backfill: flags were bounded below (`read_at >= D 06:00Z`) but not above, so a close
  run days late counted the LATER days' flags as `no_chip`. 12-04's first run: 1,092 of 1,384 skipped, and all 1,092
  were first sighted 12-05 (479), 12-06 (500) or 12-07 (113); zero were 12-04 flags. Added `DAY_END` (D+1 06:00Z).
  A same-night close was unaffected (no later flags exist yet), so the 11-15..12-03 grades stand.

## Graded (first sighting on D, games commencing >= D 16:00Z)

| day | flags | graded | games | hit | book fair | Brier model / fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|---|
| 12-04 | 211 | 209 | 33 | 54.1% | 48.5% | 0.2441 / 0.2423 | [0.000, +0.116] |
| 12-05 | 789 | 769 | 154 | 53.7% | 49.7% | 0.2417 / 0.2395 | [+0.006, +0.072] |
| 12-06 | 383 | 369 | 81 | 54.6% | 47.9% | 0.2352 / 0.2355 | [+0.015, +0.120] |

Skips after the fix: 12-04 no_prob 1, team_unmatched 1; 12-05 no_prob 8, team_unmatched 1; 12-06 no_prob 7,
team_unmatched 1, not_final 0 (the 383 vs 369 gap is those plus pushes counted as graded).

Read with care: hit rate beats book fair on all three days, but Brier model is worse than or equal to Brier fair on
all three. The flags pick the right side more often than the price says, while the model's stated probability is
over-confident. That is a selection signal, not a calibrated probability; it is not ROI.

By cell (decided flags; small n, one day each):
- **Totals, full game** beat fair all three days (12-05 CI [+0.005, +0.111], 12-06 [+0.024, +0.179]); Brier model
  below fair on 12-05 and 12-06. This is the cell the green list already rests on.
- **Totals, segment** beat fair 12-04 ([+0.035, +0.234]) and 12-06 ([+0.010, +0.177]).
- **Spreads, segment** LOST on 12-06: 26 graded over 7 games, hit 26.9% vs fair 46.7%, CI [-0.357, -0.035], Brier
  0.313 vs 0.254. 12-04 and 12-05 were also below fair (CIs straddle 0). Three days in the same direction: watch it
  at the next closes before any colour change; it is not green today.
- **Spreads, full game:** at fair, Brier model worse all three days. Consistent with spreads staying un-green until a
  corrected regrade.
- **NHL:** below fair all three days on tiny n (2 / 9 / 3).
- **NCAAB:** 12-04 [+0.010, +0.139], 12-06 [+0.013, +0.179]; 12-05 (607 flags, 113 games) at fair.

## Rail Watch page

After the backfill the page's "Graded on finals" tiles show 12-04 (112-95), 12-05 (408-352) and 12-06 (201-167), and
the all-days tile runs 2026-11-15 to 2026-12-07.

## NCAAB live totals green cell vs evaluation's EV-overstatement finding (12-07 ~1:15 PM CST)

Evaluation (findings s20, main 5b49c457f) finds NCAAB live totals claim +19% EV against -2% realised over 9,002
rows. The rail's flags are a different population: FIRST SIGHTING per line only, graded on finals 11-19..12-06
(`scripts/rail_monitor/green_cell_ev_check.py`; full-game only, the segment rows came back empty in this join).

| NCAAB live totals, full | n | games | hit | model p | fair | hit - fair CI90 | claimed EV @fair | realised @fair |
|---|---|---|---|---|---|---|---|---|
| all flags | 1,837 | 754 | 55.3% | 57.7% | 50.2% | [+0.027, +0.075] | +15.1% | +10.2% |
| gap >= 10pp (green gate) | 346 | 242 | 59.0% | 66.0% | 50.2% | [+0.040, +0.136] | +31.4% | +17.4% |
| gap >= 20pp | 63 | 46 | 54.0% | 76.7% | 50.1% | [-0.085, +0.171] | +53.2% | +7.9% |
| gap >= 10pp, 12-01..12-06 | 70 | 58 | 52.9% | 63.4% | 50.4% | [-0.076, +0.129] | +25.6% | +4.8% |

Reading: both are true. First sightings beat the de-vigged price (the green gate holds over 18 days), but the
claimed edge is about twice the realised one at >=10pp and about seven times at >=20pp; the gap stops buying hit
rate past ~20pp. Evaluation's every-row population is dominated by repeat rows later in the game, where a lagging
fair inflates the gap. Since 12-01 the cell is not significant on its own (n 70). "Realised @fair" is before vig.
