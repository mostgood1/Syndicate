# NBA data-led leg model: plan, written BEFORE the final test is opened (2026-12-25)

Goal: does our own data (no price in the model) give P(player stat clears the MAIN line) better than the no-vig book price, and where?

- Training: ESPN public box scores 2023-24, 2024-25, 2025-26 (`scripts/pull_espn_nba_boxscores.py`), plus this season's recon files up to 2026-11-30.
- Validation (choosing features/params): time-ordered folds inside training; 2026-12-01..2026-12-10 for the picky rule.
- FINAL TEST (opened once): priced sheet rows dated 2026-12-11 .. 2026-12-24 (14 days). Nothing is tuned on them.
- Model: gradient-boosted trees (shallow, early-stopped) and a regularised logistic, on rolling form, minutes/role, starter, rest, home/away, opponent allowed (by stat), team pace, teammates-out (from past box scores, with a leak check), referees, season level. Output = a distribution (mean+spread) -> P(over line).
- Price comparison: Brier/log-loss of ours vs no-vig price on the same rows; then price+ours.
- Leak check: teammates-out from the box score of the SAME game is NOT allowed. Allowed only: who was out in prior games, plus pregame_expected_minutes/starter files (69 days) where timestamped before the quote. Report with and without.
- Sim without the market: report the model with and without the sim projection (sim is 70-95% market-anchored).
- Picky rule (fixed now): legs where |ours - price| >= 0.05 AND the sign agrees across the boosted and logistic models; choose thresholds on the validation window only. Every cut tried is reported.

## Addendum, written before the final test (2026-12-25 ~02:30Z); everything below used only legs dated 2026-11-08 .. 2026-12-10, mean model retrained at each cut (walk-forward)

Cuts tried (all of them): (a) boosted model vs price, choose window 12-01..10: ours Brier .2539 vs price .2454; leaky teammates-out .2536. (b) walk-forward, 31 days, 6,846 half-point legs:
ours .2537 vs price .2458; price + z (our mean - line, in spreads) .2456 (leave-one-block-out) = no gain. (c) z buckets, 7 buckets. (d) z <= -0.3/-0.4/-0.5/-0.7. (e) 8 situations x 2 sides (16 tests).
Why it misses: the model's gap to the line is small next to the noise (|mean - line| ~1.2 pts on points vs RMSE 6.7), and where it disagrees with the line, the line is mostly right.

Hypotheses fixed for the FINAL test (2026-12-11..24, closed):
- H1 (warning flag): legs with z <= -0.5 (our data leans against the side) hit at least 5 points BELOW the no-vig price. Pre-test: n=206, hit .345 vs price .464, date-bootstrap CI [-18.3, -4.8] pts, same sign in all 3 blocks and both sides. The -0.5 cut was picked among 4 (so treat the size as optimistic).
- H2 (over tax): over legs hit about 3 points below the no-vig price, unders at the price. Pre-test: overs .474 vs .504 (n=3,526); unders .503 vs .500.
- H3: no positive situation is claimed. Weakest: overs with key teammate out last game (-4.4, CI [-9.3,-0.3] before 16-test correction), overs after 4+ days rest (-5.7). Corrected for 16 tests, none passes; they stay as a watch list, not rules.
- Not claimed: any edge to the OVER or any leg our model likes more than the price (z > 0.2 buckets: hit .553 vs price .539, n=1,176 = nothing).
