# Why men's NCAAB live totals price nothing (G1 silent since 12-17): intended gate, caused by a pooled calibration (2026-12-26, ncaab-games owner; read-only, betting change no)

**Verdict: the gate is correct and intended; the zero is a consequence of fitting one pooled c, not a code fault. A narrower calibration would price second-half totals on fresh state. Nothing loaded.**

Evidence (code + served files, fleet read-only; ledger 12-22/23: 35,685 NCAAB full-totals rows unpriceable, 35,041 of them `prob_interval_swamps_edge`, 14 priceable):
- `total_prob_calibration_2027_asof_20261222.json` (ncaab, level zero, phase live): **c = 0.197, var_c = 0.011845 (sd 0.109)**, 866 games, walk-forward Brier calibrated 0.23917 vs market 0.23980 vs raw 0.25135.
- `TotalCalibration.std_err` (`college_basketball/total_prob_calibration.py:129`): for a large disagreement x the fit term is slope * |x| * sd_c while the edge is slope * c * |x|, so `edge / std_err` tends to **c / sd_c = 1.81** here. The gate withholds when |edge| < 2 * std_err, so NO row can clear it (the sim term only lowers the ratio further). c fell 0.30 (11-25) -> 0.20 (12-22), which is exactly the 12-13..12-17 collapse in the 12-19 table.
- The calibration is not wrong on average: the model adds little beyond the market overall (Brier gain over the market 0.0006), so "price almost nothing" is a fair summary of the pooled rows.

**But the pool hides where the model does add information** (my own fit, same form y ~ sigmoid(logit(p_mkt) + c * (logit(p_model) - logit(p_mkt))), level zero, game-weighted, 159,570 live totals rows / 527 games 12-08..12-21, finals from ESPN, 95% by game bootstrap; script `.syndicate/research_2026-12-26_ncaab_total_c_by_stratum.py`):

| stratum | c | 95% CI |
|---|---|---|
| all rows | 0.135 | [0.03, 0.25] |
| state age <= 120 s | 0.240 | [0.12, 0.37] |
| state age > 120 s | 0.033 | [-0.08, 0.15] |
| state age <= 60 s | 0.319 | [0.17, 0.49] |
| first half | -0.037 | [-0.22, 0.16] |
| second half | 0.262 | [0.16, 0.38] |
| **second half and state age <= 120 s** | **0.392** | **[0.26, 0.50]** |
| first half and state age <= 120 s | 0.019 | [-0.20, 0.27] |

So the first-half c is about 0 whatever the data age (the owner's 12-19 note, reproduced), the second half on fresh state is 0.39 with a ratio c / sd well above 2, and stale state dilutes everything. This is the same state-age effect as S2 and the same late-game strength as rule R1 (men's late totals).

**Fix (describe only; a betting change, so default off and the 2027-01-05 window with Amyn's LOAD YES):** fit and serve c per half (phase `live_h2`; first half stays unpriced, which the data supports) and fit it on rows with state age <= 120 s, pricing only rows that fresh; keep var_c from the clustered fit. Pre-register a walk-forward Brier test (calibrated vs market, second half fresh, by date) and the R1 forward read (2027-01-12) before any load. The Hessian sd (0.13) is about twice the game-bootstrap sd (0.06), so the gate is conservative; do not loosen the 2-sigma rule, change the stratum.
