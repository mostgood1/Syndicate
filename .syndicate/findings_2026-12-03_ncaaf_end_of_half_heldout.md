# NCAAF end-of-half switches: re-fit and a fresh held-out (todo #808, NCAAF arm)

Lane `ncaaf-end-of-half-heldout` (area football, child of `football-owner`), session 537a24f9. Started on the
user's standing instruction of 2026-12-03 ("when idle, pick the next optimization or useful new item and start on
it"). Research only. Nothing here changes the fleet; a ship would be a profile change and a betting change, for a
window and the user's own yes.

## PRE-REGISTRATION — written 2026-12-03 11:15 AM CST (17:15Z), on main `0e255fa82`, BEFORE any 2026 week 9+ NCAAF game, line or result is pulled or read, and before any re-fit sim run

### Why this, now

- NFL runs #808's end-of-half switches since 2026-11-17 (profile `nfl-808-v3h0.03-t0.825`). NCAAF runs none of
  them: `findings_2026-11-15_football_end_of_half_fix.md` left it OFF because NCAAF 2025 and 2026 were spent as
  held-out (calibration lane), so "switching it on needs its own held-out design".
- That design is now possible. The calibration lane read NCAAF 2026 **weeks 1-8 only** (the 10-27 v4.1 read,
  `findings_2026-10-06_football_scenario_calibration.md`, "plays wk1-8", "`/lines` wk1-8"). **Weeks 9-14 have
  never been read by any pregame-engine candidate.**
  - Other uses of those weeks, stated so nobody mistakes them for this read: #835/#852 live total checks on the
    11-21 and 11-28 slates and the #882 live edge tracker grade LIVE in-game states on a different engine path
    (`ncaaf/live_resim.py` widths). Neither chose anything tested here.
- The defect is the same shape as NFL's, on production's own engine (2024 FBS-vs-FBS, every 4th game, 164 x 100
  seeds, descriptive, from the 11-15 lane): `off` q2 13.78 vs the league's 16.23, Q2 last-120 s 2.86 points vs
  5.27; `full3` fixes Q2 (16.23, 5.32) but Q4 stays high (15.49 vs 13.83) and the total rises 51.33 -> 54.54
  without NCAAF's own level re-fit.

### League targets (measured before this registration, `C:\tmp\ncaaf_eoh_heldout\league_ci.py`)

CFBD drives 2023-25, FBS-vs-FBS (both conferences set), 2,627 games; points placed at each drive's end clock;
game bootstrap 2000 reps, seed 3. Mean [95% CI]:

| target | league |
|---|---|
| q1 | 11.37 [11.08, 11.67] |
| q2 | 16.23 [15.86, 16.58] |
| q3 | 11.65 [11.34, 11.96] |
| q4 | 13.83 [13.43, 14.24] |
| Q2 last-120 s points | 5.27 [5.07, 5.47] |
| Q2 last-120 s snaps | 10.59 [10.43, 10.76] (11-15 lane, same rule) |
| Q4 last-120 s points | 3.07 [2.85, 3.30] |
| H1 / H2 | 27.60 / 25.48 |

### Arms (FIT: the 11-15 lane's NCAAF task list, 2024 FBS-vs-FBS REG, every 4th game, 164 games x 100 seeds, same seeds every arm)

- `off`: production (`ncaaf-goal-line-refit-1`, `touchdown_weight_multiplier` 0.55, `home_field_bonus` 0.0).
- `full3`: the seven #808 switches ON (`halftime_kickoff`, `q2_urgency_ignores_score`, `end_of_half_clock`,
  `end_of_half_kneel_out`, `end_of_half_clock_by_need`, `q4_kick_waits`, `kneel_out_q4_only`), as NFL ships.
- `c3h<h>_t<t>`: `full3` + `home_field_bonus` h + `touchdown_weight_multiplier` t.
- Code: `origin/main` at this commit (worktree `C:\tmp\syndicate-sessions\ncaaf-end-of-half-heldout`); production's
  NCAAF `build_projection` via `football_scenario_rates._ncaaf_init`; `PYTHONHASHSEED=0`; Idle priority.

### Re-fit (pre-registered grid; nothing outside it without an amendment written first)

- **R1, home edge, `home_field_bonus`** {0.0, 0.03, 0.06, 0.09} at t 0.55. Pick the value whose FIT mean home
  margin is closest to `off`'s (+1.58 on these games and seeds). Edge rule: if 0.09 is closest, extend to 0.12,
  0.15.
- **R2a, level, `touchdown_weight_multiplier`** {0.55, 0.53, 0.51, 0.49, 0.47, 0.45} at R1's value. Minimise
  Q = sum over q1..q4 of ((sim - league) / se)^2, se = CI half-width / 1.96. Edge rule: if 0.45 wins, extend to
  0.43, 0.41.
- **R2b** +-0.01 around R2a's choice; the final pick minimises Q over R2a and R2b. Ties within 0.25 of Q: the value
  closer to 0.55.
- **R3** one R1 pass at R2's value if the margin moved > 0.15 from `off`'s. Stop there.

### FIT gates, at the re-fitted candidate (all must pass)

- **G1:** each quarter inside the league CI above.
- **G2:** Q2 last-120 s points in [5.07, 5.47].
- **G3:** Q2 last-120 s snaps in [10.43, 10.76] (non-penalty steps starting <= 120 s in Q2, as the 11-15 lane).
- **G4:** H1 > H2.
- **G5:** Q4 last-120 s points in [2.85, 3.30].
- Reported, not gating: regulation total, mean margin, Q4 last-120 s snaps (league 7.25).
- **Caveat, binding:** `full3` was designed on NFL, and its NCAAF numbers were seen descriptively on these same
  2024 games on 11-15. G1-G5 are necessary conditions, not an independent test. **The held-out is the test.**

### Held-out (read ONCE, only if G1-G5 all pass, and only after the user's yes to spend it)

- **Set:** NCAAF 2026 REG weeks 9-14, FBS-vs-FBS, completed, with a close. Week 15 (championship weekend,
  neutral sites) and the postseason are excluded. Pulled into a private root under `C:\tmp\ncaaf_eoh_heldout\`
  only after this registration is on main.
- **Close:** CFBD `/lines` for the game; provider order consensus, DraftKings, ESPN Bet, Bovada, first present.
  Home expected margin = -spread; total = overUnder. A game with no provider is dropped and counted.
- **Ratings:** the generator's own as-of in-season blend (`ncaaf_tasks`, NCAAF_WEEKS), exactly as production
  builds week N from games before week N.
- **Arms:** `off` vs the FIT candidate, 1000 seeds a game, same seeds, paired by game.
- **Gates** (11-15 v1 rule, `hold.py`): HB-ML home-win Brier (ties dropped); HB-TOT Brier of P(total > close),
  per-seed totals shifted by the generator's own `total_mean - mean(totals)`, a seed on the line counts half, games
  on the line dropped; HB-SPR Brier of P(home margin > -close spread), same push rule. **Each PASSES unless the
  candidate is SHOWN worse: CI lower bound > 0 or point > +0.003** (game bootstrap, 2000 reps, seed 3).
- Reported, not gating: margin / total MAE vs result; |sim - close| for margin and total; the same three Briers on
  the closing line itself as a reference.
- **Prediction (before any run):** FIT passes G1, G2, G4; G3 and G5 are the gates at risk (P(all five) ~0.45),
  because TD multiplier moves every quarter and Q4's excess is a shape problem. If the held-out is read: all three
  HB deltas inside +-0.004, total closer to the close.

### Decision rule

- FIT fails any gate: nothing ships, the held-out stays UNREAD, written up here.
- Held-out read, all three pass: the candidate's values go to the user as a betting change for a window; the
  freeze after 12-08 makes it a freeze exception or a 2027 load, the user's call.
- Any HB gate fails: nothing ships; no other candidate is read on this set.

## FIT RESULTS — arms run 2026-12-03 11:30 AM - 2:09 PM CST (file mtimes; paused ~12:30-1:20 PM CST for the host memory squeeze at 4 workers, resumed at 2), written 2:15 PM CST

### Verdict: FAIL on FIT (G1-q3, G1-q4, G5). Nothing ships. The NCAAF 2026 weeks 9-14 held-out stays UNREAD.

Harness `C:\tmp\ncaaf_eoh_heldout\` (`fit_ncaaf.py`, `eoh.py`, `analyze.py`, per-arm `ncaaf_<arm>.jsonl`), code at
`9587282a7`, 164 games x 100 seeds, same seeds every arm. The 2024 PPA cache was rebuilt from CFBD (14 calls; the
11-15 cache went with `C:\tmp\football_scenarios`).

| arm | q1 | q2 | q3 | q4 | H1 / H2 | total | margin | Q2w pts / snaps | Q4w pts | Q |
|---|---|---|---|---|---|---|---|---|---|---|
| league (CI) | 11.37 [11.08, 11.67] | 16.23 [15.86, 16.58] | 11.65 [11.34, 11.96] | 13.83 [13.43, 14.24] | 27.60 / 25.48 | | | 5.27 / 10.59 | 3.07 [2.85, 3.30] | |
| `off` | 11.36 | 13.71 | 11.67 | 14.39 | 25.08 / 26.06 | 51.25 | +1.698 | 2.80 / 6.33 | 2.45 | 194.9 |
| `full3` (h0, t.55) | 11.36 | 16.21 | 11.36 | 15.48 | 27.58 / 26.84 | 54.53 | +0.859 | 5.30 / 10.44 | 3.46 | 66.9 |
| R1 h0.03 t.55 | 11.51 | 16.37 | 11.39 | 15.58 | 27.87 / 26.97 | 54.96 | +1.523 | 5.34 / 10.44 | 3.48 | 76.2 |
| R1 h0.06 t.55 | 11.67 | 16.50 | 11.51 | 15.80 | 28.17 / 27.31 | 55.60 | +2.237 | 5.34 / 10.45 | 3.50 | 98.2 |
| R1 h0.09 t.55 | 11.81 | 16.69 | 11.71 | 15.96 | 28.50 / 27.67 | 56.29 | +2.970 | 5.38 / 10.51 | 3.55 | 120.9 |
| R2 h0.03 t.53 / .51 / .49 / .47 / .45 / .43 / .41 | 11.47-11.14 | 16.35-16.01 | 11.36-11.13 | 15.54-15.28 | | 54.83-53.67 | +1.53..+1.66 | 5.28-5.35 / 10.43-10.46 | 3.41-3.47 | 72.8, 67.3, 63.6, 63.6, 62.6, 65.8, 63.6 |
| R2b h0.03 t.44 | 11.21 | 16.13 | 11.17 | 15.31 | 27.34 / 26.48 | 53.94 | +1.624 | 5.34 / 10.45 | 3.43 | 61.9 |
| **candidate h0.03 t.46** | 11.27 | 16.22 | **11.20** | **15.34** | 27.49 / 26.54 | 54.14 | +1.590 | 5.35 / 10.45 | **3.41** | 61.8 |

- **R1:** 0.03 (margin +1.523, 0.175 from `off`'s +1.698; 0.06 is 0.54 away). **R2a:** 0.45 minimised Q at the grid
  edge, so the registered extension ran (0.43 65.8, 0.41 63.6); the minimum stayed 0.45. **R2b:** 0.44 61.9, 0.46
  61.8; within 0.25 of each other, so the tie rule takes 0.46 (closer to 0.55). **R3:** not triggered (margin moved
  0.11 < 0.15).
- **Gates at the candidate:** G1 q1 PASS, q2 PASS, **q3 FAIL (11.20 < 11.34)**, **q4 FAIL (15.34 > 14.24)**; G2 PASS
  (5.35); G3 PASS (10.45); G4 PASS (27.49 > 26.54); **G5 FAIL (3.41 > 3.30)**.
- **The prediction** (G3 and G5 at risk, P(all) ~0.45): G5 failed as predicted, G3 passed, and G1-q4 / q3 also
  failed, which was not predicted.

### What it shows

- The Q2 half of #808 works for NCAAF exactly as for NFL: Q2 16.22 (league 16.23), its last 120 s 5.35 points and
  10.45 snaps, H1 > H2 (production has H2 > H1).
- **The level lever has almost no reach on Q4.** `touchdown_weight_multiplier` 0.55 -> 0.41 moves the total only
  54.96 -> 53.67 and Q4 15.58 -> 15.28. Q4 sits 1.1-1.5 points above the league's upper bound at every grid point,
  and Q3 falls out of its CI before Q4 gets anywhere near.
- Production's Q4 is already high (14.39 vs [13.43, 14.24]); the switches add about +1.0 more (Q4 window +1.0
  points, snaps 4.53 -> 7.47 vs the league's 7.25). So NCAAF has a Q4 excess of its own, which a
  scoring-level lever cannot fix. A shape mechanism is needed (NFL's v2/v3 hit the same wall: leaders scoring in Q4).

### Not done, and what a v2 would need (the user's call; nothing here is pre-registered)

- Record the leader / trailer split for NCAAF's Q4 window (the NCAAF task output lacks the `late4_lead/trail`
  fields `Acc` already keeps) and compare with CFBD, to see whether NCAAF's Q4 excess is leaders scoring, as NFL's was.
- College clock rules differ from the NFL table (no two-minute warning; clock stops after first downs only in the
  last two minutes of each half since 2023). Check `end_of_half_clock`'s NCAAF table against CFBD's Q4 snap pace.
- The held-out (NCAAF 2026 weeks 9-14) remains clean for whatever v2 is built.

## Q4 DIAGNOSTIC — 2026-12-03 ~2:45 PM CST (read-only, after the FIT FAIL, not pre-registered)

`C:\tmp\ncaaf_eoh_heldout\diag_q4.py`: points on drives that END in Q4, by the offense's score diff at drive start
and the drive's start clock (a drive starting in Q3 counts as 15:00). League: CFBD drives 2023-25 FBS-vs-FBS, 2,629
games. Sim: the 164 FIT games x 50 seeds, `off` and the FIT candidate (`c3h0.03_t0.46`). Points a game, league /
off / candidate:

| offense diff | 15:00-8:01 | 8:00-2:01 | last 2:00 | drives |
|---|---|---|---|---|
| trailing 15+ | 1.73 / 1.32 / 1.40 | 0.90 / 1.11 / 1.06 | 0.10 / 0.23 / 0.37 | 1.51 / 1.48 / 1.64 |
| trailing 9-14 | 0.97 / 0.88 / 0.91 | 0.49 / 0.54 / 0.54 | 0.05 / 0.08 / 0.17 | 0.64 / 0.68 / 0.74 |
| trailing 1-8 | 1.30 / 1.28 / 1.19 | 0.82 / 0.71 / 0.76 | 0.28 / 0.14 / 0.19 | 1.00 / 0.95 / 0.98 |
| tied | 0.43 / 0.48 / 0.42 | 0.18 / 0.22 / 0.25 | 0.11 / 0.07 / 0.08 | 0.29 / 0.36 / 0.33 |
| leading 1-8 | 1.45 / 1.39 / 1.32 | **0.40 / 0.67 / 0.80** | 0.09 / 0.04 / 0.06 | 0.99 / 1.00 / 1.02 |
| leading 9-14 | 0.98 / 1.06 / 1.06 | **0.40 / 0.53 / 0.61** | 0.02 / 0.03 / 0.04 | 0.63 / 0.68 / 0.73 |
| leading 15+ | 2.39 / 2.06 / 2.18 | **0.71 / 1.44 / 1.62** | 0.04 / 0.07 / 0.18 | 1.38 / 1.37 / 1.49 |
| **Q4 total** | 9.24 / 8.47 / 8.49 | 3.90 / 5.21 / 5.64 | 0.68 / 0.66 / 1.08 | 6.45 / 6.52 / 6.93 |

**Reading.**
- **NCAAF's Q4 excess is LEADERS scoring from 8:00 to 2:00**, as NFL's was in the last 2:00: leaders 1.51 points a
  game in the league, 2.64 in production, 3.03 at the candidate. Leaders up 15+ alone score 0.71 in the league and
  1.44 / 1.62 in the sim. Real leaders burn the clock (and play backups) from mid-Q4; the sim's leaders keep scoring.
- Early Q4 (15:00-8:01) is the other way: the sim scores 8.47 / 8.49 against 9.24. Production's Q4 total being
  close (14.34 vs 13.82) partly comes from these two errors cancelling.
- The switches add +0.4 in the last 2:00 (0.66 -> 1.08 vs 0.68), almost all from TRAILING teams' end-game
  scoring (trailing 15+ 0.37 vs 0.10). The NFL kneel/clock-by-need logic lets trailers in hopeless college games
  keep driving.
- Caveat: #852 (11-28 slate, live) found real NCAAF blowouts that did NOT slow down, so a v2 leader mechanism must be
  fitted on this table (pregame, 2023-25) and checked against #852's live evidence, not assumed.

**What a v2 would be (the user's call):** a college Q4 leader clock-burn from 8:00 (run-heavy play mix and no
hurry for a team up 9+), plus a hopeless-deficit cut on the end-game drill for teams trailing 15+, re-fitted to the
cells above, then the same FIT gates and the still-unread 2026 wk9-14 held-out. A ship would be for 2027 or a
freeze exception.

## V2 PRE-REGISTRATION (lane `ncaaf-q4-leader-grind`) — written 2026-12-03 ~3:05 PM CST, BEFORE any v2 code or v2 run

User's standing instruction 2026-12-03 ("pick the next optimization ... and start on it"); the held-out read still
needs the user's own yes. Built default OFF; a ship is a betting change for a window (2027 or a freeze exception).

**The change (one mechanism, plus an existing switch).**
- NEW `CalibrationProfile.q4_leader_grind_seconds: int | None = None` and `q4_leader_grind_min_lead: int = 9`.
  None = OFF, byte-identical. ON: in regulation Q4, with `seconds_remaining <= S` and offense lead `>= L`, a state
  `classify_urgency` would otherwise call `neutral_offense` becomes `four_minute_offense` (its existing play mix and
  clock: `clock_base` 0.26, gain +0.08). Preservation, two-minute and trailing states keep precedence; the existing
  four-minute rule (120 < s <= 240, lead > 0) is unchanged.
- EXISTING `trailing_concede_deficit` (#859): a Q4 trailer down C+ plays neutral (no hurry). It targets the last-2:00
  trailer cells (trailing 15+ 0.37 vs the league's 0.10).

**Base:** the FIT candidate `c3h0.03_t0.46` (full3 + hfb 0.03 + TD mult 0.46). Same 164 games x 100 seeds, same seeds.

**Arms M (8):** S in {360, 480} x L in {9, 15} x C in {None, 25}.
- **Pick:** the arm minimising Q (q1..q4, as R2). Ties within 0.25 of Q: the smaller change (S 360 before 480, L 15
  before 9, C None before 25).
- **R2':** `touchdown_weight_multiplier` {0.46, 0.50, 0.55} at the pick, minimise Q, ties to 0.46.
- **R1':** if the pick's margin is > 0.15 from `off`'s +1.698, one pass of hfb {0.0, 0.03, 0.06}, closest margin.
- **Gates:** G1-G5 exactly as v1 of this file. Reported: the Q4 cell table (DIAGNOSTIC layout) at the pick.
- **Held-out:** NCAAF 2026 wk9-14 as registered above, read ONCE only if G1-G5 pass AND the user says yes.
- **Prediction:** leaders' 8:00-2:01 points fall from 3.03 toward ~2.0 (not to 1.51); Q4 ~14.6; P(all gates) ~0.3.
  If the leader cells stay > 2x the league's at every arm, the rival H-RATE (#859: the per-play rate, backups) is
  favoured and the mode is not the lever.
- **Tests before any FIT read:** OFF byte-identical (sha256 of `to_dict()` seeds 1..20, NCAAF pregame default profile,
  digest taken before the edit); ON != OFF on the same seeds; `classify_urgency` unit cases.
