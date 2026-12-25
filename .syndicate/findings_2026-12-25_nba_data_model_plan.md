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
