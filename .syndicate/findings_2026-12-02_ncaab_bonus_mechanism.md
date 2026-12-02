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
