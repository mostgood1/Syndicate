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
