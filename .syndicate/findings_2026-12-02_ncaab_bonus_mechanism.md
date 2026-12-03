# NCAAB team-foul bonus in the live re-sim -- findings (lane ncaab-bonus-mechanism)

Opened 2026-12-02 on the user's "proceed" (live edge accuracy thread): live NCAAB over flags with 1+ team in the
bonus beat the line by +13.3 pp [+9.1, +17.4] over 429 games (11-17..12-01), +2.8 with nobody in the bonus; WNCAAB
under flags in bonus states +18.8 [+9.8, +27.6] over 93 games (`findings_2026-12-01_live_edge_accuracy.md`).
The pre-registered pass/fail test is in the lane block, written before any run. The 12-02..12-15 R1/R2 population
(`scripts/live_edge_prereg_1202.py`) is not read here.

## What exists

- The engine already has the mechanism (`basketball_engine/engine.py` `bonus_free_throws`,
  `bonus_nonshoot_foul_per_poss`, `bonus_second_half_mult`, the solver term `solver_bonus_trip_share`; built
  2026-10-12, default OFF). NCAAB rules (1-and-1 at 7, double bonus at 10, per half, OT continuing) come from
  `shared/basketball_league_rules.py`.
- It was measured on 10-13 (arm E2, a guessed 0.08 rate x 1.5 in H2, no solver re-fit) and NOT adopted: it lifted
  early totals (tournament tip bias +6.2) for a late gain only marginally above E1 (`docs/ai_context/ncaab_live_tier.md`).
- The fleet's live config (live-odds-worker, read 12-02 15:2xZ): HALF_SPLIT=1, EXACT_TARGET=1, LIVE_MECHANISMS = E1
  end-game fouling + `solver_endgame_pts_per_team` 0.2. No bonus.

## Step 1 -- the rate fit (2026-12-02 15:30-15:35Z, `scripts/fit_ncaab_bonus_rate.py`, 40 games x 20 sims, tip,
end-game fouling on; fleet host, nice 19; output `C:\tmp\cbbowner_bonus\fit_1202.json`)

Targets (2025-26 regular season): H2 - H1 points +7.7 (FT +6.9), FTA 39.9 / game, PF 34.2 / game.

| rate | H2 mult | H2 - H1 | FTA | PF | total - final |
|---|---|---|---|---|---|
| 0 | - | -0.01 | 31.7 | 22.1 | +1.95 |
| 0.06 | 1.0 / 1.3 | +0.21 / -0.25 | 34.6 / 35.2 | 29.8 / 30.8 | -0.03 / -0.48 |
| 0.09 | 1.0 / 1.3 | +0.62 / +0.56 | 37.5 / **39.2** | 33.6 / **35.3** | +0.64 / +0.58 |
| 0.12 | 1.0 / 1.3 | -0.20 / +0.49 | 41.0 / 43.8 | 37.5 / 39.8 | +1.42 / +2.10 |
| 0.15 | 1.0 / 1.3 | -0.78 / +0.56 | 45.3 / 50.0 | 41.3 / 44.4 | +2.50 / +3.85 |

**Reading: the rate can match FTA and PF (0.09 x 1.3 lands within ~1 of both) but NO rate produces the half split:
H2 - H1 stays within +-0.8 of 0 against a real +7.7.** So fitting the rate alone cannot fix what the live flags show.

## Why (engine read, 2026-12-02)

`_bonus_trip` (engine.py ~1603) ENDS the possession: it charges an average possession's clock
(`dur_ = normal(period_left / q_poss, 4)`) and the trip REPLACES the possession's shots. A 1-and-1 at ~72% is worth
~1.24 points and two shots ~1.44 against ~1.0 for a shot possession, so each trip adds only ~0.3-0.4 points net, and
the trips do not create possessions.

The corpus says real bonus free throws are mostly ADDITIVE (3,000 regular-season games, per game, by play type):
second halves have ~1.1 FEWER field-goal attempts (types 558+572+574+437: 60.0 -> 58.9) and ~0.9 fewer turnovers
(598: 13.0 -> 12.1) for ~8.2 MORE FTA (540: 16.1 -> 24.3) and ~4.5 more fouls (519: 15.1 -> 19.6). Possessions
(FGA - OREB + TO + 0.475 FTA) rise only ~1.2 (70.0 -> 71.2). Second-half free throws are added on top of a nearly
unchanged shot volume; the engine instead trades shots for them.

## What the fix needs (not built)

An ENGINE change, in `basketball_engine/engine.py` (area basketball, owner basketball-owner; a loan):
a bonus trip that does not spend a shot possession -- e.g. the trip consumes only the measured clock to the foul and
the offense keeps its normal possession count -- behind its own default-off field, off byte-identical, then the rate
re-fit (FTA, PF and the +7.7 split together), then `solver_bonus_trip_share` re-measured so tip/half totals hold,
then the pre-registered backtest. Mechanism vs estimator: the end-game fouling's `solver_endgame_pts_per_team` and
HALF_SPLIT were absorbing part of this and are re-fit with it.

## Step 2 -- additive trips, rate fit (2026-12-02 15:43-15:49Z, `--additive-clock-s 4`, same 40 games x 20 sims)

| rate | H2 mult | H2 - H1 | FTA | PF | total - final |
|---|---|---|---|---|---|
| 0.06 | 1.0 / 1.3 / 1.6 | +0.01 / +0.27 / +1.20 | 34.8 / 35.4 / 36.8 | 30.0 / 31.0 / 32.5 | +1.45 / +1.71 / +2.64 |
| 0.09 | 1.0 / 1.3 / 1.6 | -0.02 / **+1.65** / +2.72 | 37.5 / **39.8** / 42.1 | 33.8 / **35.9** / 37.8 | +3.61 / +5.29 / +6.35 |
| 0.12 | 1.0 / 1.3 / 1.6 | -0.57 / +1.30 / +3.67 | 42.3 / 45.5 / 49.2 | 38.5 / 41.0 / 43.6 | +7.09 / +8.96 / +11.32 |

Pick 0.09 x 1.3 (FTA 39.8 vs 39.9, PF 35.9 vs 34.2). Extra points vs no bonus (+1.95 at rate 0): +3.34 a game,
1.67 a team, added to `solver_endgame_pts_per_team` (0.2 -> 1.87) so EXACT_TARGET subtracts them before solving.

## Step 3 -- the pre-registered backtest (2026-12-02 15:50-17:59Z, `scripts/ncaab_live_resim_backtest.py`,
--regular-sample 300 --sims 100 --half-split --exact-target; 618 games each, same seeds; reports
`C:\tmp\cbbowner_bonus\bt_A.json` / `bt_B.json`; comparison `C:\tmp\cbbowner_bonus\compare.py`)

A = the fleet's live config. B = A + bonus 0.09 x 1.3, additive 4 s, solver_endgame_pts_per_team 1.87.
Paired B - A, 95% CI (negative = B better); bias = model total - final.

| phase, checkpoint | n | abs total | abs margin | ML Brier | total bias A / B |
|---|---|---|---|---|---|
| regular tip | 214 | +0.51 +-0.45 | -0.05 +-0.30 | +0.0002 +-0.008 | +2.16 / +4.54 |
| regular half | 214 | +0.31 +-0.34 | +0.04 +-0.22 | +0.0037 +-0.007 | +0.18 / +2.20 |
| regular H2 10:00 | 214 | -0.09 +-0.42 | +0.13 +-0.21 | +0.0004 +-0.007 | -1.88 / +0.95 |
| regular H2 5:00 | 214 | -0.09 +-0.28 | -0.01 +-0.13 | +0.0018 +-0.005 | -2.34 / -0.50 |
| regular H2 2:00 | 214 | -0.05 +-0.16 | -0.02 +-0.08 | +0.0009 +-0.003 | -2.22 / -1.32 |
| tourn tip | 404 | **+0.77 +-0.31** | -0.28 +-0.21 | -0.0032 +-0.006 | +5.01 / +7.36 |
| tourn half | 404 | **+0.62 +-0.25** | -0.02 +-0.15 | -0.0018 +-0.005 | +1.83 / +3.86 |
| tourn H2 10:00 | 404 | +0.16 +-0.26 | -0.00 +-0.14 | +0.0015 +-0.004 | -1.41 / +0.82 |
| tourn H2 5:00 | 404 | -0.04 +-0.18 | -0.06 +-0.09 | -0.0027 +-0.004 | -2.10 / -0.46 |
| tourn H2 2:00 | 404 | -0.04 +-0.10 | -0.03 +-0.05 | +0.0015 +-0.003 | -2.34 / -1.59 |

**VERDICT (pre-registered rule): FAIL.** H2 5:00 / 2:00 abs total error is not CI-below 0 (regular -0.09 +-0.28,
-0.05 +-0.16), and tournament tip / half are CI-above +0.10 (+0.77 +-0.31, +0.62 +-0.25). Margin and Brier: no
checkpoint CI-worse. Reading: the bonus moves the late BIAS the right way (regular -2.3 -> -0.5 at 5:00) but not the
late ERROR, and the solver term was too small (tip bias +2.4 higher: the extra points are ~2x the pregame-run estimate).
Not loaded, not queued. The engine field stays on main default off (inert).

## Step 4 -- round 2, pre-registered in the lane block before it ran (2026-12-02 21:56-23:30Z; A2 = live config,
B2 = B with solver_endgame_pts_per_team 3.05; 618 games, same seeds; team fouls now on each checkpoint;
`C:\tmp\cbbowner_bonus\bt_A2.json(l)` / `bt_B2.json(l)`, `compare2.py`)

All checkpoints, B2 - A2, 95% CI: regular tip +0.05 +-0.35, half +0.08 +-0.26, H2 10:00 -0.11 +-0.34, 5:00 -0.10
+-0.23, 2:00 -0.12 +-0.13; tournaments tip -0.04 +-0.22, half +0.21 +-0.18, 10:00 +0.16 +-0.21, 5:00 -0.09 +-0.16,
2:00 +0.01 +-0.10. Margin and Brier: no checkpoint CI-worse.

BONUS SUBSET (either team >= 7 team fouls in the half), abs total B2 - A2: regular 10:00 -0.36 +-0.74 (n 70),
5:00 -0.15 +-0.27 (173), 2:00 -0.12 +-0.14 (205); tournaments 10:00 +0.20 +-0.60 (98), 5:00 -0.11 +-0.19 (297),
2:00 -0.00 +-0.10 (363). Margin / Brier: none CI-worse.

**VERDICT (round-2 rule): FAIL** on criterion (1): neither regular-season bonus-subset late checkpoint is CI-below 0
(2:00 upper bound +0.02). Criteria (2)-(4) hold: the solver fix removed round 1's tip/half damage (tournament half
+0.21, lower bound +0.03, not above +0.10). The effect is the right sign and small (~0.1 point of total error)
against noise of the same size on this corpus. Two pre-registered rounds failed; the track stops. The engine field
`bonus_trip_additive_clock_s` stays on main default off (inert). Nothing loaded or queued.
