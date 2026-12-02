# Layer 2 Games Rail monitor — Mon 11-30 (day 16)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close writes the DAILY SUMMARY here.

## DAILY SUMMARY -- Mon 11-30 (day 16), closed 1:24 AM CST 12-01

The Windows task took **46 readings**, from 10:03 AM to 1:03 AM CST, all OK, including the last 90 min of the slate. The
one failed tick in the log (a probe timeout at 1:48 AM CST 11-30) belongs to 11-29's tail.

POP_START is 16:00Z. Every final in the by-date view carried its score (NBA 7, NCAAB 10, NHL 6, WNCAAB 15, soccer 72, and
the NFL week's 16, MNF included), so the grade needed no patch (11-29 did). Flags are graded on their first sighting
(`C:\tmp\railmon\grade_2026-11-30_out.json`): **220 unique, 219 graded**, 1 with no probability.

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 219 | 27 | 96-122-1 | **0.440** | 0.418 | [-0.048, +0.093] |
| P3 first reading: yes | 50 | 17 | 21-29 | 0.420 | 0.415 | [-0.090, +0.155] |
| P4 fair < 0.40 | 73 | 12 | 13-60 | 0.178 | 0.189 | [-0.092, +0.091] |
| P5 NCAAB full totals | 16 | 8 | 5-11 | 0.312 | 0.500 | [-0.351, +0.047] |
| sport: NBA | 156 | 7 | 65-91 | 0.417 | 0.386 | [-0.048, +0.106] |
| sport: NCAAB | 43 | 8 | 17-26 | 0.395 | 0.500 | [-0.185, +0.018] |
| sport: NHL | 7 | 6 | 3-4 | 0.429 | 0.458 | [-0.372, +0.394] |
| sport: WNCAAB | 5 | 3 | 5-0 | 1.000 | 0.469 | -- |
| sport: soccer | 8 | 3 | 6-1-1 | 0.857 | 0.568 | [+0.069, +0.421] |

**The flags did not clear 0** (219 flags in 27 games, a thin Monday; 11-29 had 410 in 79). They were above fair on the
point, +2.2 pp. The model's mean p was 0.530 against a 0.440 hit, ~9 pp over-confident on its own side (11-29: ~4 pp;
#847). Across the 12 graded days 11-19..11-30, the CI clears 0 above on 4 days and the flags are above fair on the point
on 11.

- **NBA** (7 games): calibrated totals 42-42 (0.500 vs 0.409, CI [-0.028, +0.229]); the tail (fair < 0.40) 5-36 against
  a fair 0.133; full-game spreads 9-18 (0.333 vs 0.240).
- **NCAAB** (8 games) was below fair on the point: full totals 5-11 (unders 3-8, overs 2-3), and the flagged lines went
  over 10 of 16.
- **By market:** segment spreads 0.286 vs 0.409 (42, CI [-0.274, +0.020]), the weakest; full-game totals 0.431 vs 0.376
  (58); segment totals 0.551 vs 0.504 (69); full-game spreads 0.368 vs 0.313 (39); moneyline 0.636 vs 0.510 (11).
- Overs 0.536 vs 0.460 (69); unders 0.448 vs 0.428 (58). Soccer 6-1-1 (paper only).

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 46 readings; 0 skew-consistent; 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 54 publications, median **305 s**, max **611 s** (8:30-8:40 PM), 1 over 600 s, 0 over 1,800 s (`p2_boardpub.py`) | **MET** |
| P3 | first-reading flags at or below fair | 0.420 vs 0.415, CI [-0.090, +0.155] | **MET** (within noise) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.178 vs 0.189, **-1.1 pp**, 73 flags / 12 games | **MET** |
| P5 | report NCAAB calibrated live full totals | 16 / 8 games, 0.312 vs 0.500; under 11 (0.273) / over 5 (0.400); the flagged lines went over 10 of 16 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 0 at all 46 readings | **MET** |
| P8 | score floor: 0 college calibrated full totals below the score | 0 of 504 rows | **MET** |

### Owned readings

- **#873's functional reading (owed to this lane by deploys.md "2026-11-30 16:32:46Z"): MET** (deploys.md "2026-12-01 07:24:11Z").
  - Since the load, 80 of 80 judged soccer lens ticks were granted, with 0 `low_headroom` refusals and 0 tracebacks.
    Host MemAvailable at judgement was 2,410-6,215 MB (p50 3,467), never under the 2,348 MB it needs.
  - On the rail: 0 stale soccer lens snapshots and 0 soccer games without a live model at all 46 readings (11-29: stale
    at 7 readings, 1,301-6,709 s).
  - Limit: every judged tick fell 7:34 PM-1:00 AM CST. Monday's European afternoon never pushed the tree over its
    budget, so the kickoff stacking behind 11-29's freeze has not yet run under the reserve.
  - Todo #873 is closed (GOAL MET). Its memory numbers are under #878's owed line for lane fleet-ops-owner.
- **R-F (#850): not taken.** 20 live games at 7:03 PM (28 at 7:23 PM), under its 33, and two drained full down/ups that
  day (10:32 AM and 2:48 PM).
- The carried card's rows (`8691fdc11`) still wait for item O (12-08).

### What the day found

- **#873, #877 and the college end-game gate loaded at 10:32 AM** in lane fleet-ops-owner's drained down/up (user
  "proceed" in the fleet-ops thread), two minutes after this lane re-armed its own 3:30 AM run for the same three items.
  That run (12-01) is now redundant: it stands down at its first check (the #873 env line is present), with no claim, no
  env edit and no restart. See the decision below.
- **Missed flags: 38 at 11 readings** (11-29: 8; before that, 0).
  - 20 are the rail's stale-state hold working as built (`live_stale_hold=end_game_state_stale`, lane
    `live-state-freshness-guard`, a display change since 6:22 PM 11-29): NBA end games, 7:23-9:03 PM.
  - The other 18 were rows absent from the served rail when read, 190-254 s old (soccer in the afternoon, one NHL
    moneyline, one NBA Q4 spread).
  - The probe's `missed` count predates the hold; it should count held rows apart (this lane's probe, follow-up).
  - CORRECTED 8:15 AM CST 12-02: the 18 were not absent rows. At 190-254 s old they were over the page's 180 s limit (since 11-30,
    was 300), which the probe had not picked up. Replayed with the fixed probe (2ebd50f09): missed 0, held 20,
    dark 20 (was 6), false 0.
- **Games with no live model, as unique games: 22** (11-29: 37), by the first reason seen: `no_margin_anchor` 11 (WNCAAB;
  #870 is 12-08 item Q); `resimmed_no_row_model` 3; `in_intermission` 3; `no_plays` 1; `uninformative_probability` 1;
  `pbp_score_mismatch` 1; `on_floor_incomplete` 1; `key_player_out` 1. I-29 reversed: 0.
- **Other readings:** dark rows at most 2 (soccer, `board_cadence`; 11-29: 128); NHL odds child age at most 482 s;
  overlay gaps over 360 s: 0 (max 187 s); false flags 0; sweeps refused 153 of 524 (29%; 11-29: 48%).
- Before the slate: the WSL DNS outage (11:58 PM 11-29 to 9:48 AM CST, fixed by lane fleet-ops-owner) and that morning's
  failed off-disk backup copy (rc 6), both passed to fleet ops on 11-30.

### Loads (11-30 slate; one a betting change)

| time (CST) | load | how |
|---|---|---|
| 10:32 AM | the college end-game freshness gate (BC-081, **betting change yes**, a risk reduction outside a window), the soccer lens reserve (#873), NHL cards game state (#877), the NFL live close anchor in shadow, the rail's NFL display | ff `f72ad57a8` + three env lines + drained full down/up (lane fleet-ops-owner) |
| 2:48 PM | the NHL pages read the scoreboard from a worker-written file (#881) | ff `f57fcd828` + two env lines + drained full down/up |
| 11:03 PM | cheat-sheet rules v9 (#862) | ff `a4df9f09e` + reload-web |

### Open user decisions

- **The 3:30 AM CST run (12-01) is redundant.** The user answered "Keep it" to "Keep the re-armed load at 3:30 AM
  Tuesday?". Everything the run was set up to load already loaded at 10:32 AM 11-30. If it fires, it stops at its first
  check and changes nothing, but it spends a Claude run. Cancel it and its 4:15 AM backup? Asked 1:24 AM CST.
- **The 12-08 window:** the LOAD YES ask for items A-Q comes 12-07 2:00 PM CST.
