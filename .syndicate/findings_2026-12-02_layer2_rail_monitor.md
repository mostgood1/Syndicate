# Layer 2 Games Rail monitor — Wed 12-02 (day 18)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close writes the DAILY SUMMARY here. This close ran late, at the user's "proceed" on 12-03: the session cron
(b0d262f9) did not fire at 1:17 AM 12-03. It is still listed, next run 1:17 AM 12-04.

## DAILY SUMMARY -- Wed 12-02 (day 18), closed 10:12 AM CST 12-03

The Windows task took **46 readings**, from 10:24 AM to 1:43 AM CST, all OK. The 10:03 AM tick logged nothing, so the
first reading was the 10:24 AM one.

POP_START is 16:00Z. Every final in the by-date view carried its score (NBA 11, NCAAB 63, NHL 3, WNCAAB 65, soccer 86),
so the grade needed no patch. Flags are graded on their first sighting (`C:\tmp\railmon\grade_2026-12-02_out.json`):
**638 unique, 626 graded**, 10 with no probability, 2 with no team match.

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 626 | 98 | 303-320-3 | **0.486** | 0.471 | [-0.021, +0.054] |
| P3 first reading: yes | 113 | 59 | 54-58-1 | 0.482 | 0.478 | [-0.080, +0.085] |
| P4 fair < 0.40 | 89 | 19 | 12-77 | 0.135 | 0.211 | **[-0.127, -0.023]** |
| P5 NCAAB full totals | 122 | 58 | 73-49 | 0.598 | 0.503 | **[+0.009, +0.177]** |
| sport: NBA | 213 | 11 | 79-134 | 0.371 | 0.401 | [-0.099, +0.048] |
| sport: NCAAB | 356 | 63 | 196-160 | 0.551 | 0.506 | **[+0.003, +0.089]** |
| sport: NHL | 4 | 3 | 3-1 | 0.750 | 0.551 | -- |
| sport: WNCAAB | 31 | 11 | 15-16 | 0.484 | 0.511 | [-0.175, +0.119] |
| sport: soccer | 22 | 10 | 10-9-3 | 0.526 | 0.525 | [-0.201, +0.210] |

**The flags did not clear 0** (626 flags in 98 games; 12-01 had 522 in 68). They were above fair on the point, +1.5 pp.
The model's mean p was 0.576 against a 0.486 hit, ~9 pp over-confident on its own side (12-01: ~8 pp; #847).
Across the 14 graded days 11-19..12-02, the flags are above fair on the point on 13 days; the CI clears 0 above on 4 and
below on none.

- **NCAAB was the strong sport:** 196-160 (CI clears 0), and its calibrated full totals 73-49 (0.598 vs 0.503); unders
  59-42, overs 14-7. The flagged lines went over 56 of 122.
- **Long shots lost more than fair said:** fair < 0.40 went 12-77 (0.135 vs a fair 0.211, model 0.365; CI clears 0
  below). NBA's tail was 6-37 (0.140 vs 0.182).
- **Full-game moneylines** went 14-20 (0.412 vs 0.552, CI [-0.259, -0.020]).
- **12-01's strong spreads did not repeat:** full-game spreads 79-102 (0.436 vs 0.456); NBA full spreads 14-36.
- About 35 slices are graded each night, and many are nested (P5, T4, S2 and S3's NCAAB totals are the same 122 flags),
  so two or three clearing 0 at 90% is what chance alone gives. None of these is a finding on one day.

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 46 readings; 0 skew-consistent; 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 35 publications, median **434 s**, max **1,548 s** (9:30-9:56 PM), 8 over 600 s, 0 over 1,800 s (`p2_boardpub.py`) | **MET** |
| P3 | first-reading flags at or below fair | 0.482 vs 0.478, CI [-0.080, +0.085] | **MET** (within noise) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.135 vs 0.211, **-7.6 pp**, 89 flags / 19 games | **MET** |
| P5 | report NCAAB calibrated live full totals | 122 / 58 games, 0.598 vs 0.503; under 101 (0.584) / over 21 (0.667); the flagged lines went over 56 of 122 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 0 at all 46 readings | **MET** |
| P8 | score floor: 0 college calibrated full totals below the score | 0 of 3,511 rows | **MET** |

**P2 was looser than 12-01** (median 299 s, max 740 s), still inside both limits. The evening was busier, and the
board took longer to build. The median of the evening readings' median build times was 244 s (12-01: 193 s), the
longest build 387 s (322 s), host load 5.4 (4.4) and the median live games 40 (31).

### Owned readings

- **The probe fix (2ebd50f09, 12-02 8:15 AM CST), first live day: MET.** Across all 46 readings, missed 0, false 0,
  held 61, and the probe's limits matched the served page's (0 drift). The 61 held rows were in 25 games (NCAAB 50, NBA
  9, WNCAAB 2), all `end_game_state_stale`. Before the fix, 11-30 had 38 missed and 12-01 had 77.
- **#873 (closed 11-30), its open limit:** the reserve had never been judged while soccer kickoffs stacked. 12-02 fills
  most of that. The Premier League evening had 4-9 soccer games live on the rail from 1:43 PM to 4:03 PM. The reserve
  was judged twice inside it, at 2:21 PM (8 live) and 3:06 PM (9 live), and granted both times, with 2,884 and 4,148 MB
  of host memory free (it needs 2,348). Over the slate it was judged 7 times, all granted (2,884-6,785 MB). The soccer
  lens ran 768 ticks between 5 AM 12-02 and 12 AM 12-03, all with `skipped=[]`. A European *afternoon* stack (before
  ~12 PM CST) is still untested (read-only, nice 19, `C:\tmp\railmon\r873_day_1202.txt`).
- The rail's NFL display-only spread (lane `live-state-freshness-guard`) still owes its reading at the next NFL band game;
  there was no NFL game on 12-02. That reading belongs to its lane.
- R-F (#850): not owed.

### What the day found

- **Dark rows: 134** (12-01: 5). Most of the rise is the probe's new limit: on the old 300 s basis there were 20. The peak
  was 81 at 7:23 PM, the day's busiest reading with 87 live games (12-01: 53). The sample's rows were `cadence_edge`: a
  quote 84-100 s old when priced, plus a 112-145 s old price grid, came to more than 180 s.
- **Odds sweeps refused: 293 of 542 launched** by the row sum (12-01: 75 of 465). Every one was `lane_busy`. From the
  log, launches held at about 45 an hour on both evenings, because the lane runs back to back. The extra refusals are
  extra attempts while a sweep runs (22-35 an hour from 12 PM CST, against 2-14 on 12-01), so sweep throughput did not
  fall.
- **Games with no live model: 47** (12-01: 27):
  - `not_in_resim` 11, one reading each at tip-off;
  - `no_margin_anchor` 10, WNCAAB (#870, 12-08 item Q), on a 65-game WNCAAB day (12-01: 16);
  - `resimmed_lane_joined_rows_withheld` 4, `resimmed_model_by_helper_read` 4, `key_player_out` 4,
    `sport_absent_from_helper_read` 3, `resimmed_no_row_model` 3;
  - `regulation_over` 2 and `in_intermission` 2;
  - one each: `no_plays`, `game_not_started`, `pbp_score_mismatch`, `resimmed_few_priced_rows`.
  - 0 orientation-reversed (I-29).

### Loads (12-02 slate)

| time | change | betting change | how |
|---|---|---|---|
| 8:09 AM | Cheat-sheet grading scripts: the ledger grades game-line value bets, and the scorecard grades closing lines (lane cheat-sheet-optimization, #862). Only the scheduled reconcile runs these scripts | no | ff to `5e865ad81` only |
| 11:41 AM | Past-date game chips: later-dated games are no longer frozen pregame (PR #140, lane past-date-chips-later-dated). This lane's probe fix rode along as a script no role runs | no | ff to `190ab973f` + reload-web |

Not loads: the 2:28 PM WSL DNS change (reverted at 2:29 PM, no restart) and the 2:38 AM 12-03 #880 run (aborted,
nothing loaded).

### Open user decisions

- **The 12-08 window:** the LOAD YES ask for items A-Q comes 12-07 2:00 PM CST.
