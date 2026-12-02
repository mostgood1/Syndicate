# Layer 2 Games Rail monitor — Tue 12-01 (day 17)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close writes the DAILY SUMMARY here.

## DAILY SUMMARY -- Tue 12-01 (day 17), closed 1:23 AM CST 12-02

The Windows task took **46 readings**, from 10:03 AM to 1:03 AM CST, all OK, including the last 90 min of the slate.

POP_START is 16:00Z. Every final in the by-date view carried its score (NBA 8, NCAAB 52, NHL 9, WNCAAB 16, soccer 73; one
NCAAB game cancelled, 5 soccer postponed), so the grade needed no patch. Flags are graded on their first sighting
(`C:\tmp\railmon\grade_2026-12-01_out.json`): **523 unique, 522 graded**, 1 with no probability.

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 522 | 68 | 260-260-2 | **0.500** | 0.479 | [-0.034, +0.071] |
| P3 first reading: yes | 100 | 40 | 46-54 | 0.460 | 0.475 | [-0.094, +0.068] |
| P4 fair < 0.40 | 58 | 14 | 14-44 | 0.241 | 0.223 | [-0.090, +0.087] |
| P5 NCAAB full totals | 108 | 49 | 51-56 | 0.477 | 0.503 | [-0.112, +0.058] |
| sport: NBA | 145 | 8 | 56-89 | 0.386 | 0.404 | [-0.143, +0.087] |
| sport: NCAAB | 364 | 51 | 195-168-1 | 0.537 | 0.508 | [-0.029, +0.090] |
| sport: NHL | 7 | 6 | 4-3 | 0.571 | 0.486 | [-0.206, +0.350] |
| sport: WNCAAB | 4 | 2 | 4-0 | 1.000 | 0.492 | -- |
| sport: soccer | 2 | 1 | 1-0-1 | 1.000 | 0.495 | -- |

**The flags did not clear 0** (522 flags in 68 games; 11-30 had 219 in 27). They were above fair on the point,
+2.1 pp. The model's mean p was 0.581 against a 0.500 hit, ~8 pp over-confident on its own side (11-30: ~9 pp; #847).
Across the 13 graded days 11-19..12-01, the CI clears 0 above on 4 days and the flags are above fair on the point on 12.

- **Spreads were the strong market:** full-game 68-53 (0.562 vs 0.454, CI [+0.025, +0.189]) and segment 39-29 (0.574 vs
  0.444, CI [+0.019, +0.233]); NCAAB full-game spreads 54-32 (0.628 vs 0.502, CI [+0.019, +0.227]).
- **Overs were the weak side:** totals overs 46-78 (0.371 vs 0.475, CI [-0.202, -0.012]); unders 93-87 (0.517 vs 0.493).
  NCAAB full-game overs 10-20 (CI [-0.299, -0.017]), and the flagged NCAAB lines went over 47 of 108.
- **NBA** (8 games) was below fair: calibrated totals 31-52 (0.373 vs 0.442, CI [-0.185, +0.025]); full-game spreads
  9-18 (0.333 vs 0.292); the tail (fair < 0.40) 5-17 against a fair 0.112.
- About 35 slices are graded each night, so two or three clearing 0 at 90% is what chance alone gives. None of these is
  a finding on one day; they feed the running per-market tables on the page.

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 46 readings; 0 skew-consistent; 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 52 publications, median **299 s**, max **740 s** (6:49-7:02 PM), 2 over 600 s, 0 over 1,800 s (`p2_boardpub.py`) | **MET** |
| P3 | first-reading flags at or below fair | 0.460 vs 0.475, CI [-0.094, +0.068] | **MET** (within noise) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.241 vs 0.223, **+1.8 pp**, 58 flags / 14 games | **MET** (0.2 pp inside) |
| P5 | report NCAAB calibrated live full totals | 108 / 49 games, 0.477 vs 0.503; under 78 (0.532) / over 30 (0.333); the flagged lines went over 47 of 108 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 0 at all 46 readings | **MET** |
| P8 | score floor: 0 college calibrated full totals below the score | 12 of 2,854 rows, in 2 games, all timing (below) | **MET** (the runbook's timing rule) |

**P8's 12 rows are timing, not the floor.** Both games were in the last 30 s of regulation, and each row was priced on a
projection older than the score:
- Duke @ Florida (NCAAB, 10:43 PM, H2 0:28, 71-61 = 132): the chip's own re-sim final total was 131.2, below the score,
  so the re-sim predates it.
- Iowa @ Drake (WNCAAB, 7:43 PM, Q4 0:19, 94-59 = 153): the chip's final total was 154.0, above the score; the rail rows
  (151.0 and 152.4) were priced on an older projection.
- 0 live orders on either game (`live_bets_for.py`).

### Owned readings

- **R-F (#850): not owed.** It was done 11-25 and dropped from the close; its lane `board-split-memory-guard` closed 11-29.
- **#873 (closed 11-30), its open limit:** the 11-30 reading had no judged tick in a European afternoon. 12-01 does not
  fill it: one soccer game was live on the rail (Ipswich Town @ Coventry City, 2:03-3:43 PM). The soccer lens ran 79
  ticks over it, all with `skipped=[]`, and logged 0 `SOCCER_LENS_HOST_RESERVE` lines, so the reserve was never needed
  (read-only, nice 19, `C:\tmp\railmon\r873_tick.txt`). The busy-afternoon case is still untested, by the calendar.
- The rail's NFL display-only spread (lane `live-state-freshness-guard`, loaded 6:50 PM) is owed its reading at the next
  NFL band game; there was no NFL game on 12-01. That reading belongs to its lane.

### What the day found

- **Missed flags: 77** (11-30: 38), **0 real** (CORRECTED 8:15 AM CST 12-02; the first version of this line was wrong):
  - 47 are the rail's stale-state hold doing its job in end games (`live_stale_hold = end_game_state_stale`).
  - The other 30 were rows whose quote was 180-300 s old at the reading. They were not "older rows not yet shown" (26) or
    "4 NBA rows unexplained", as first written. Since 11-30 the page flags a row only up to 180 s (was 300;
    `LIVE_EDGE_MAX_AGE_NOW_SECONDS`, lane live-state-freshness-guard), and the probe still used 300.
  - The probe is fixed on main (2ebd50f09): held rows count as `held`, the age limit is the page's
    180 s, and each reading compares the probe's limits with the served page's. Replayed over the day's 48 readings it
    gives missed 0, held 47, dark 35 (was 5), false 0.
- **Games with no live model: 27** (11-30: 22). 15 of them were `not_in_resim` for one reading each, at tip-off, before
  the first re-sim (17 of 532 live game-readings). 6 were `key_player_out` and 3 NHL intermissions, both by design. The
  rest were one game each: FSU @ Tennessee `pbp_score_mismatch`, Omaha @ Nebraska (WNCAAB)
  `resimmed_model_by_helper_read`, and Central Arkansas @ Kansas St (WNCAAB) `no_margin_anchor`. 0 orientation-reversed (I-29).
- Dark rows 5 (max 3 at 8:03 PM, `board_cadence`). Sweeps 453 launched, 74 refused (16%). The busiest reading was 53 live
  games at 7:23 PM.

### Loads (12-01 slate)

| time | change | betting change | how |
|---|---|---|---|
| 6:50 PM | The rail's spread OURS shows an NFL display-only game's projected margin (lane live-state-freshness-guard; user "load it"); #880's memory code rode along, switched off | no | ff to `7ca98e9e1` + reload-web |

### Open user decisions

- **The 12-08 window:** the LOAD YES ask for items A-Q comes 12-07 2:00 PM CST.
