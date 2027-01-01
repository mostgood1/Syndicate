# NHL flat-number fix: plan (written 2027-01-01 before any fit is run)

Finding to explain: our raw win chance is too flat against the close (gap ~ -30 points per 1.0 of close probability; 89% of 2.5-point gaps are on the underdog).

**Source lever (a hockey reason, tried first):** `ProjectionProfile.regression = 0.25` in `hockeysim/projection.py` shrinks each team's attack and defense multipliers 25% toward the league mean. Loosening it stretches team strength before the sim. Grid: 0.25 (today), 0.20, 0.15, 0.10, 0.05, 0.00. Not tried now: the goalie factor (second lever), the in-season prior weight W=10, and the log-odds stretch (fallback, only if the source lever cannot reach the flatness).

**Method.** Clean raw numbers (ratings through the day before each game, as in `scripts/nhl_leak_ratings_check.py`), 459 games 2026-10-07..2026-12-13; 12-14 on never read. FIT window 2026-10-07..2026-11-15, TEST window 2026-11-16..2026-12-13. Fitted to RESULTS only (log loss of the raw win chance), never to the market spread. For each value of the lever each game's lambdas are rescaled by the ratio of the projected lambdas under that regression to those under 0.25, then the raw sim is re-run, switches off.
- Choose: the grid value with the lowest FIT log loss.
- **Pass mark, fixed now:** on TEST the chosen value has a lower raw Brier than 0.25 (point estimate) AND the totals do not get worse: over/under log loss at the served line no more than 0.002 worse and mean-total bias no more than 0.05 goals larger in size. Then it is a candidate fifth switch (default off). If it fails, the switch is not built from this lever and the result is recorded.
- Reported either way: Brier against the close, mean gap slope against the close (flatness), 2.5-point gap count.
- Not added to the 01-04 holdout unless built, fitted and registered before that read.

## RESULT (2027-01-01, `scripts/nhl_regression_fit.py`, clean raw numbers, switches off)
FIT 269 games (10-07..11-15), TEST 190 (11-16..12-13). Raw log loss falls at every step as the regression loosens; FIT lowest at the grid EDGE 0.0: 0.25 -> 0.65918, 0.20 -> 0.6584, 0.15 -> 0.65742, 0.10 -> 0.65653, 0.05 -> 0.6556, 0.0 -> 0.6546. TEST Brier 0.25 -> 0.23562, 0.0 -> 0.23234 (close 0.23001): chosen minus 0.25 = -0.00328 [-0.00613, -0.00014]. **Pre-registered mark passed.** Totals on TEST: over/under log loss 0.69583 -> 0.69622 (+0.0004, limit 0.002), mean-total bias -0.112 -> -0.085 (smaller), so not worse. Flatness against the close (all 459): gap slope -33.1 -> -13.3 points per 1.0 of close probability; the count of 2.5-point gaps does not fall (276 -> 292) because the gaps now cut both ways.
Limits, said plainly: the best value is at the edge of the grid, so the true best may be a negative regression (a stretch beyond the raw ratios); I did not chase it (not pre-registered). The test ran with the package OFF; the package also narrows the flatness, so the two together may overshoot. 190 test games have an interval of about +-0.003.
Built as the fifth switch `SYNDICATE_NHL_STRENGTH_STRETCH` (default off; game lines only, via `_apply_scoreadj_xg`; props and the shared default profile are untouched; if a game has no score-adjusted ratings the switch does nothing for it).

### Registration for the 01-04 holdout (before 12-14 on is opened)
The holdout is read in four cells, all on ratings rebuilt through the day before: off, package (three switches), stretch alone, package + stretch. Stretch mark: Brier lower than without (point estimate) and the totals no worse (over/under log loss within +0.002, mean-total bias not larger in size by more than 0.05), reported separately from the package mark. Package mark unchanged.
