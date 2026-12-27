# Pre-registration H2F: men's college live totals, second half, fresh state, own calibration (written 2026-12-26 before any H2F flag or return was computed; ncaab-games owner; betting change no, default off, nothing loaded)

**Origin.** `findings_2026-12-26_ncaab_live_totals_not_priceable.md`: c by stratum on 12-08..12-21 (second half and state age <= 120 s: c 0.39 [0.26, 0.50]; first half about 0). Those dates are DEVELOPMENT ONLY and cannot pass this rule.

## Rule
- **Rows:** men's NCAAB full-game `totals` ledger rows, `state_period` 2 (second half), not overtime, state age (`recorded_at` - `live_state_as_of`) <= 120 s, `quote_age_seconds` <= 30 s, line, `market_fair_prob`, `model_home_win_prob_uncalibrated` and `prob_std_err` present.
- **c:** fitted FRESH for each slate day D on the rows of days D-25 .. D-1 that satisfy the row rule, with outcomes (final total vs the row's line, pushes dropped): y ~ sigmoid(logit(p_mkt) + c * (logit(p_raw) - logit(p_mkt))), level a = 0, each game weighted 1/rows, Newton, no clamps; var_c from the inverse Hessian (the served convention). p_cal and its error from `TotalCalibration.apply / std_err` with that c and var_c.
- **Flag:** the first row of a game (by `recorded_at`) with |p_cal - p_mkt| >= 2 * std_err. ONE bet per game. Side: over if p_cal > p_mkt. Nothing else (no gap floor, no period floor).
- **Bet price (the deciding test):** the first DraftKings or Fanatics poll >= 30 s after the flag whose quote was re-recorded within 20 s of the poll, on the flagged side, better of the two books (line, then price); stake 1 unit; return = payout at THEIR price (pushes 0), so the vig is in. Same method as `scripts/evaluation_feeds/strategy_hunt/g1_real_price.py` (PR 467).
- **Statistics:** per game, bootstrap by game, 2,000 draws, seed 20261226, 95% interval. (a) mean return per unit; (b) hit - no-vig chance at the price taken; (c) hit - the ledger's fair at the flag; (d) Brier of p_cal vs p_mkt.
- **PASS** = at least 150 games with a real price AND the lower bound of (a) > 0 AND of (b) > 0. **FAIL** = the upper bound of (a) < 0 with at least 100 games. Otherwise THIN/HOLD.

## Data windows (fixed now)
1. **Development (c found here):** slates 12-08..12-21, walk-forward day by day on consensus fair only (no book prices exist before 12-21: the quote heartbeat starts then). Cannot pass.
2. **Holdout:** slates 12-22 up to the last day with a book_quotes file at the read (12-25 expected): graded once at real prices. Men's TOTALS of 12-22..12-24 were already read by the strategy thread's whole-game G1 replay (PR 467), but not a second-half-only, own-c version; this is disclosed, not hidden. The rows are also inside the R1 window from 12-24 16Z.
3. **Forward:** slates from 2026-12-26; read once on or after **2027-01-12** (with R1/R2), THIN repeats weekly to 02-01.
A PASS makes this a candidate for the 2027-01-05 window list (per-half calibration, default off); it does not load anything.
