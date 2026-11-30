# Layer 2 Games Rail monitor — Sun 11-29 (day 15)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close writes the DAILY SUMMARY here.

## DAILY SUMMARY -- Sun 11-29 (day 15), closed 1:28 AM CST 11-30

The Windows task took **42 readings**, from 10:03 AM to 1:03 AM CST. It lost **4**: d4metrics timed out at 12:33, 1:30,
1:54 and 2:10 PM. Fixed at 2:13 PM: the manifest glob is now bounded to the reading window, `9641b468e`. Every tick in
the last 90 min of the slate read normally.

POP_START is 16:00Z. Flags are graded on their first sighting (`C:\tmp\railmon\grade_2026-11-29_out.json`): **419
unique, 410 graded**, 3 with no probability.

**The finals needed a patch** (see "What the day found"). After the 06:00Z roll, the past-date chips view served
11-29's 16 NFL games as pregame with no score, and rebuilt the 10 NBA games inline as final with no score. So the grade
takes NFL and NBA from the 05:43Z reading (worker artifact 05:41:27Z, still dated 11-29): 15 NFL final and 10 NBA final,
with scores (`final_2026-11-29\chips_graded.json`). Without the patch, 174 NBA flags went ungraded.

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 410 | 79 | 215-194-1 | **0.526** | 0.460 | **[+0.015, +0.110]** |
| P3 first reading: yes | 56 | 31 | 29-27 | 0.518 | 0.461 | [-0.054, +0.150] |
| P4 fair < 0.40 | 64 | 15 | 15-49 | 0.234 | 0.211 | [-0.070, +0.132] |
| P5 NCAAB full totals | 81 | 37 | 47-34 | 0.580 | 0.503 | [-0.025, +0.177] |
| sport: NBA | 174 | 10 | 87-86-1 | 0.503 | 0.405 | [+0.027, +0.168] |
| sport: NCAAB | 189 | 44 | 99-90 | 0.524 | 0.501 | [-0.048, +0.096] |
| sport: WNCAAB | 26 | 13 | 14-12 | 0.538 | 0.499 | [-0.088, +0.157] |
| sport: soccer | 18 | 9 | 13-5 | 0.722 | 0.500 | [+0.015, +0.371] |
| sport: NFL | 2 | 2 | 1-1 | 0.500 | 0.488 | -- |
| sport: NHL | 1 | 1 | 1-0 | 1.000 | 0.479 | -- |

**The flags cleared 0 above** (410 flags in 79 games). Across the 11 graded days 11-19..11-29:
- the CI clears 0 above on 4 days (11-22, 11-23, 11-24, 11-29);
- the flags are above fair on the point on 10 days;
- 11-19 was the exception, at 0.503 vs 0.506. Last night's "11th day in a row" was wrong on that day.

The model's mean p was 0.568 against a 0.526 hit, ~4 pp over-confident on its own side (11-28: ~9 pp; #847).

**NBA cleared 0 above** for the first time in the graded NBA days, mostly in its calibrated totals: 58-38 (0.604 vs
0.413, CI [+0.097, +0.275]). Its tail (fair < 0.40) went 3-30 against a fair 0.117. Full-game spreads went 11-23 (0.324
vs 0.328). These are 174 flags in 10 games, so one game moves this a lot.

**Overs cleared 0 above across sports**, as on 11-28: 64-34 (0.653 vs 0.453, CI [+0.111, +0.277]). Unders were 0.562
vs 0.476 (153).

By market:
- full-game totals 0.561 vs 0.458 (155, CI [+0.036, +0.172]);
- segment totals 0.656 vs 0.481 (96, CI [+0.089, +0.246]);
- full-game spreads 0.400 vs 0.439 (95); NCAAB's alone 0.440 vs 0.502 (50);
- segment spreads 0.429 vs 0.454 (50);
- moneyline 0.429 vs 0.511 (14).

Soccer went 13-5 (paper only).

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 42 readings; 1 skew-consistent (R16, Boise St @ North Dakota St u170.5); 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 38 publications, median **385 s**, max **1,346 s** (5:24-5:46 PM), 7 over 600 s, 0 over 1,800 s (`p2_boardpub.py`) | **MET** |
| P3 | first-reading flags at or below fair | 0.518 vs 0.461, CI [-0.054, +0.150] | **MET** (within noise) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.234 vs 0.211, **+2.3 pp**, 64 flags / 15 games, CI [-0.070, +0.132] | **NOT MET on the point by 0.3 pp** (within noise) |
| P5 | report NCAAB calibrated live full totals | 81 / 37 games, 0.580 vs 0.503; under 67 (0.567) / over 14 (0.643); the flagged lines went over 38 of 81 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 1 counted at R12 (3:05 PM): NCAAB full under 160.5, +6.8%, commencing 19:02:44Z, two hours earlier. A live game's row that lacks `is_live` on the shortlist, not a pregame flag | **MET** in substance (the counter's false positive) |
| P8 | score floor: 0 college calibrated full totals below the score | **1 of 1,755** rows, at R18 (5:03 PM): Morehead St @ East Tennessee St over 157.5, the re-sim's total 157.7 < 158 scored, re-sim 803 s old | **NOT MET on the count; timing, not the floor** |

### Owned readings

- **R-F (#850): not taken.** Its qualifier excludes the night: a drained full down/up at 6:54 PM, and 8 live games at
  7 PM CST (it needs >= 33 core live).

### What the day found

- **The past-date chips view is wrong after the roll for NFL and NBA** (lead below, area board; lane
  `past-date-chips-latency`, #871).
  - The full request for 11-29 took **91 s** and read `rebuilt_sports: ["nba"]`. The NBA chips came back final with
    every score null.
  - The NFL-only request (0.3 s, `worker_artifact_past_date`, published 06:20:11Z, 16 stale, 0 rebuilt) served all 16
    NFL chips as pregame with no score.
  - During the day the chips were right: 6 live and 5 final at 2:12 PM, 15 final at 11:43 PM. The first build after
    the roll resets the NFL week's chips for 11-30, and the past-date view serves that build for 11-29.
  - Last Sunday (11-22) NFL graded with finals, before #871 loaded.
- **Games with no live model, as unique games: 37** (11-28: 65), by the first reason seen:
  - `resimmed_model_by_helper_read` 7;
  - `game_not_in_progress` 4;
  - `snapshot_stale` 4;
  - `uninformative_probability` 4;
  - `resimmed_few_priced_rows` 3;
  - `key_player_out` 3;
  - `pbp_score_mismatch` 3;
  - `no_margin_anchor` 2 (WNCAAB; #870 is 12-08 item Q);
  - `resimmed_lane_joined_rows_withheld` 2;
  - `resimmed_no_row_model` 2;
  - `orientation_reversed` 1 (I-29: Saint Joseph's @ Illinois, WNCAAB);
  - `no_plays` 1;
  - `not_in_resim` 1.
- **The soccer live lens was stale at 7 readings** (R8-R14, 12:43-2:43 PM; 1,301-6,709 s old, 6-7 matches), on
  live-odds-worker's declared memory budget. #873's host reserve loads in the 3:30 AM CST run (see the decision below).
- **Other readings:**
  - Dark rows: at most **128** (R18, 5:03 PM; the sampled six are MIA @ CLE, NBA, `cadence_edge`). 11-28: 13.
  - NHL odds child age: peaked at 1,448 s.
  - Overlay gaps over 360 s: 12, max 1,492 s.
  - Flags: 0 false. **8 missed**, at 5 readings from 6:43 to 9:43 PM, on rows priced 84-97 s earlier and 238-252 s
    old when read.
  - Sweeps refused: 243 of 510 (48%; 11-28: 70%).

### Loads (11-29 slate; one a betting change)

| time (CST) | load | how |
|---|---|---|
| 2:23 AM | web workers recycle at 1,500 MB (#857) | web env line + drained full down/up |
| 12:24 PM | the live buyer's verdict on every pick surface (#861) | ff `69b899bc4` + reload-web, board-child TERM |
| 12:50-1:03 PM | past-date chips from the worker's artifact (#871) | 3 ffs + reload-web |
| 2:51 PM | cheat-sheet rules v6 + the verdict chip (#862) | ff `fd18080c7` + reload-web |
| 5:12 PM | a live order's submit quote from its own build | ff `6f7066bfc` + live-odds-worker TERM |
| 5:31 PM | cheat-sheet rules v7 (#862) | ff `ac0ef86ea` + reload-web |
| 6:22 PM | the rail's stale-state hold on the green box (display) | ff `aa2b23e76` + reload-web |
| 6:48 PM | cheat-sheet rules v8 (#862) | ff `62cc5ca89` + reload-web |
| 6:54 PM | **NBA live re-sim in 2 worker processes: betting change yes**, a risk reduction outside a window (user "load now - risk reduction") | live-odds-worker env line + ff `349675174` + drained full down/up |

At 9:26 PM the college end-game freshness gate (`75ff08ce2`, betting change yes, a risk reduction) was put on the fleet
checkout by ff only. It is NOT loaded, and any restart of refresh-worker loads it.

### Open user decisions

- **Tonight's 3:30 AM CST run (#873 + #877) and the college end-game gate on disk.**
  - As approved, the run stops at its ride-along check before any claim or env edit. Two of the commits its down/up
    would load are recorded "betting change: yes": the 6:54 PM NBA load, already running on every role, and the
    college gate, on disk and not loaded.
  - The college owner planned for the gate to load at this run. Its fallback is a refresh-worker TERM before Monday's
    first NCAAB tip.
  - Carry the gate in the run, or let the run stop? Asked 1:28 AM CST.
- **The 12-08 window:** the LOAD YES ask for items A-Q comes 12-07 2:00 PM CST. O is widened to
  `ncaab,ncaaf,wncaab` (#874), and Q is #870.
