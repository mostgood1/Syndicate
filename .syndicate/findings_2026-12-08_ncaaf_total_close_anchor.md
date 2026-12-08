# NCAAF pregame total anchor to the close — build + first paired backtest (2026-12-08, lane `ncaaf-total-close-anchor`)

Ask: Amyn 12-08 7:52 AM CST, "Make sure ALL owners are working on something to optimize or improve their area"
(relayed by the coordinator). Follows `findings_2026-12-04_ncaaf_totals_accuracy.md`, which named this as the
next NCAAF totals step: the sim's total disagrees with the market with no information (w* ~0) and compresses
toward the league, so every segment and prop drawn from the same game starts from the wrong level.

## What was built (default OFF)
- `syndicate/features/ncaaf/total_anchor.py`: `SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR` = alpha in [0, 1]; absent,
  empty, garbage or 0 = off. After `shrink_rating_level`, one common shift is added to BOTH offense ratings
  (margin input untouched) so the sim's mean total moves alpha of the way to the market total. The shift is
  SOLVED: a 60-seed pilot at s=0 and one secant step on the same seeds, clamped to +/-0.6.
- Engine sensitivity measured first (60 seeds, neutral ratings): s -0.5/-0.25/0/+0.25/+0.5 -> total
  30.1/40.3/49.8/63.2/75.0, ~45 points per unit near 0, convex.
- Production market source: the board's own merged line index (`cards._smartsim2_standalone_market_lines`,
  OddsAPI quote log with CFBD fill), read in `main()` ONLY when the anchor is on.
- Cost when on: 120 pilot sims per game on top of 300 (+40% generator CPU).
- Tests `tests/test_ncaaf_total_anchor.py` (9 + parametrised): off byte-identical with any market total passed;
  REACHABILITY on != off; alpha 0.5 lands half way; no market total -> no pilot; clamp; within-noise; flat engine.

## Paired backtest (L25: 2025 FBS-vs-FBS weeks 3-15, as-of blend ratings, CFBD close, shipped profile)
`scripts/backtest_ncaaf_lines_props.py sim --arm L25 --sample-every 2 --tag a0` vs `--tag a1 --close-anchor 1`,
300 seeds, same games, work dir `C:\tmp\ncaaf_anchor` (grader `grade.py`). 325 paired games, all with a close.
Calibration profile is in-sample for 2025 (stated in the harness). Game-bootstrap 95% CI on anchor - off:

| metric | off | anchor | diff | 95% CI |
|---|---|---|---|---|
| full total MAE | 12.80 | 12.35 | -0.45 | [-1.18, +0.27] |
| margin MAE | 12.60 | 12.58 | -0.02 | [-0.13, +0.10] |
| full Brier at the close line | 0.2679 | 0.2625 | -0.0055 | [-0.028, +0.018] |
| full log score (box-smoothed) | -4.252 | -4.185 | +0.067 | [-0.011, +0.151] |
| Q1 / Q2 / Q3 / Q4 total MAE | | | -0.16 / -0.00 / -0.01 / -0.17 | Q1 [-0.35, +0.03], Q4 [-0.38, +0.05] |
| H1 / H2 total MAE | 9.08 / 8.70 | 8.83 / 8.34 | -0.25 / -0.36 | H2 [-0.76, +0.03] |
| H1 / H2 log score | | | +0.045 / +0.041 | [-0.011, +0.107] / [-0.011, +0.095] |

Sim total minus close: off mean -1.23, mean |gap| 5.64; anchor mean -0.99, mean |gap| 1.89 (the one-secant
solve leaves ~2 points: pilot noise plus convexity, and a small consistent undershoot).

## Second half (odd game ids, 319 games) and pooled (644), 2026-12-08 ~12:40 PM CST
Same harness, `--sample-offset 1` tags b0/b1. The odd half REPLICATES and is stronger: full MAE -1.12 [-1.89, -0.31],
full Brier at the close -0.032 [-0.056, -0.007], H1 MAE -0.50 [-0.89, -0.09], H2 MAE -0.51 [-0.92, -0.09], Q1 -0.32,
Q4 -0.25; margin MAE -0.003 [-0.12, +0.11].

POOLED, 644 paired games (every 2025 FBS-vs-FBS week 3-15 game with an as-of rating pair and a close):
| metric | off | anchor | diff | 95% CI |
|---|---|---|---|---|
| full total MAE | 13.21 | 12.43 | -0.78 | [-1.30, -0.24] |
| margin MAE | 12.82 | 12.81 | -0.01 | [-0.09, +0.07] |
| full Brier at the close line | 0.2788 | 0.2603 | -0.0185 | [-0.0359, -0.0024] |
| full log score | -4.281 | -4.182 | +0.099 | [+0.040, +0.160] |
| Q1 / Q2 / Q3 / Q4 MAE | | | -0.24 / -0.04 / -0.03 / -0.21 | Q1 [-0.37, -0.12], Q4 [-0.36, -0.05]; Q2, Q3 cross 0 |
| H1 / H2 MAE | 9.16 / 8.47 | 8.78 / 8.03 | -0.37 / -0.43 | [-0.66, -0.10] / [-0.71, -0.17] |
| H1 / H2 log score | | | +0.061 / +0.042 | [+0.017, +0.107] / [+0.007, +0.078] |
Sim total minus close: off -1.10 (mean |gap| 5.79), anchor -0.91 (1.80).

## Verdict
PASSES the lane's falsification test on 644 games: the segment totals the board prices (H1, H2, Q1, Q4) and the full
total get better with game-clustered CIs wholly on the good side, and the margin is unchanged. Q2/Q3 do not move (the
#808 clock work is their lever). Caveats: the calibration profile is in-sample for 2025 (both arms alike); the full
total "beating" the sim is the close itself, so the gain that matters is what the segments inherit. The 2026 forward
read is the bowls. Queue: land default-off; propose `SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR=1` on refresh-worker for the
12-22 betting-change window (it moves pregame totals and segment prices: a BETTING change, needs LOAD YES). Cost on:
+40% NCAAF generator CPU (120 pilot sims per game). Betting change no until loaded.
