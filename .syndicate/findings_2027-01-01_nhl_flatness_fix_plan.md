# NHL flat-number fix: plan (written 2027-01-01 before any fit is run)

Finding to explain: our raw win chance is too flat against the close (gap ~ -30 points per 1.0 of close probability; 89% of 2.5-point gaps are on the underdog).

**Source lever (a hockey reason, tried first):** `ProjectionProfile.regression = 0.25` in `hockeysim/projection.py` shrinks each team's attack and defense multipliers 25% toward the league mean. Loosening it stretches team strength before the sim. Grid: 0.25 (today), 0.20, 0.15, 0.10, 0.05, 0.00. Not tried now: the goalie factor (second lever), the in-season prior weight W=10, and the log-odds stretch (fallback, only if the source lever cannot reach the flatness).

**Method.** Clean raw numbers (ratings through the day before each game, as in `scripts/nhl_leak_ratings_check.py`), 459 games 2026-10-07..2026-12-13; 12-14 on never read. FIT window 2026-10-07..2026-11-15, TEST window 2026-11-16..2026-12-13. Fitted to RESULTS only (log loss of the raw win chance), never to the market spread. For each value of the lever each game's lambdas are rescaled by the ratio of the projected lambdas under that regression to those under 0.25, then the raw sim is re-run, switches off.
- Choose: the grid value with the lowest FIT log loss.
- **Pass mark, fixed now:** on TEST the chosen value has a lower raw Brier than 0.25 (point estimate) AND the totals do not get worse: over/under log loss at the served line no more than 0.002 worse and mean-total bias no more than 0.05 goals larger in size. Then it is a candidate fifth switch (default off). If it fails, the switch is not built from this lever and the result is recorded.
- Reported either way: Brier against the close, mean gap slope against the close (flatness), 2.5-point gap count.
- Not added to the 01-04 holdout unless built, fitted and registered before that read.
