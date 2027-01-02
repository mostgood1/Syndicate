# NHL rebuild step 2: overtime — pre-registered plan

Written 2027-01-01 ~18:50Z, before any result. Lane `nhl-live-period-state`. Coordinator 17:35Z and 17:55Z. 12-14 onward stays closed.
Today (code read): a regulation tie is created by re-weighting the Poisson tie mass by one constant (`tie_weight` 0.7539, fitted to the 2025-26 league tie rate 24.65%), and the tie goes to overtime with the HOME club winning with probability 0.5 (`ot_home_win_prob`), the settled total getting +1 (overtime goal or the shootout credit).

## Questions
1. Tie rate: does the chance a game goes past regulation vary with how many goals are expected and with how mismatched the clubs are, more or less than the model's fixed multiplier says?
2. Overtime winner: who wins overtime/shootout by strength, and how much does the home club win (the model says exactly 0.5)?

## Data (public score feed, regular season, overtime/shootout flag, final score)
FIT 2021-22..2025-26 (5,720 games with both clubs >= 10 games played, same filter as rest step). CHECK 2026-27 2026-10-07..12-13 (459 games with our numbers; the games file has 478). Strength = season-to-date goal difference per game shrunk n/(n+20) (home minus away), pace = average of the two clubs' season-to-date total goals per game. No closing totals exist for old seasons, so pace stands in for the total; CHECK repeats the tie test against the model's own `model_total` and `p_home_ml_raw` (predictions files, last write).

## Tests and pass marks (frozen)
T1 (tie rate): logistic of "went past regulation" on pace (per goal above 6.2) and |strength diff| (per goal/game), game-bootstrap CI95. Compare with the same slopes from the model's own tie formula evaluated at the lambdas implied by (pace, strength), p_tie = (1+w)T/(1+wT) with w = 0.7539 and T the Poisson-difference tie probability. **Model needs changing** if an actual slope has CI95 excluding 0 AND excluding the model's slope. Otherwise "no detectable miss".
T2 (overtime winner): among overtime/shootout games, logistic of home win on strength diff. Report the intercept (home edge in extra time) and the slope with CI95. **Model needs changing** if the strength slope has CI95 excluding 0 (the model says 0), or if the intercept's CI95 excludes 0 (the model says even). Also split overtime-decided from shootout-decided games.
CHECK stage: apply the fitted intercept and slope to the 2026-27 overtime games and compare log loss with 0.5.
Power: about 1,400 overtime/shootout games in FIT; a slope of 0.1 goal/game in strength terms is resolvable only if it is >= ~0.4 logit per goal of strength, stated before the run.
Display/served effect if it fails: none (switched off, analysis only).

## Result `[2027-01-01; FIT 2021-22..2025-26 (5,720 games), CHECK 2026-27 to 12-13 (361 games with both clubs >= 10 games); 12-14 onward unread]`
Script `scripts/nhl_overtime_test.py`. The model's tie curve is its formula (1+w)T/(1+wT), w = 0.7539, T the Poisson-difference tie probability at lambdas from pace and strength (margin = 1.014 x strength diff + 0.2 home edge; my reading of `tie_weight`, not a run of the simulator).

**T1, how often a game goes past regulation.** Overtime-or-shootout rate by season: 2021-22 22.0%, 2022-23 23.0%, 2023-24 20.7%, 2024-25 20.7%, **2025-26 24.9%** (the year `tie_weight` was fitted to: 24.65%), 2026-27 to 12-13 **21.1%** (530 games). Five-season rate 22.3%. The model's average is 24.9%. About a standard error is 1.1 points a season, so 2025-26 sits roughly three standard errors above the other four.
| | actual (CI95) | model slope |
|---|---|---|
| per goal of pace above 6.2 | +0.053 (-0.151, +0.239) | -0.097 |
| per goal/game of mismatch | **-0.224 (-0.400, -0.069)** | -0.123 |
Closer clubs do go to overtime more (the actual mismatch slope excludes 0), and the model's own curve is tilted the same way; the model's slopes sit inside the actual intervals. **By the pre-registered rule, no detectable miss in the shape (pace, mismatch). The miss is the LEVEL:** the fixed multiplier is tuned to the most extreme recent season, 2.6 points above the five-season rate and 3.8 above 2026-27 so far. Effect if it is too high: the model sends about 2-3% of games to overtime that the league does not, pulling every moneyline toward 50% and adding 0.02-0.03 goals to every settled total.

**T2, who wins overtime.** Overtime/shootout games only (FIT 1,278):
| | games | home win | intercept (home edge, logit) | strength slope per goal/game |
|---|---|---|---|---|
| all extra time | 1,278 | 52.4% | +0.103 (-0.004, +0.215) | **+0.269 (+0.092, +0.445)** |
| overtime (3-on-3) | 853 | **53.8%** | **+0.162 (+0.028, +0.291)** | **+0.479 (+0.266, +0.714)** |
| shootout | 425 | 49.7% | -0.019 (-0.235, +0.173) | -0.150 (-0.468, +0.158) |
**By the pre-registered rule the model needs changing on overtime:** both the strength slope and the home edge in real 3-on-3 overtime exclude 0 (the model says flat 50%). The better club wins overtime more, and the home club has a small edge (about +4 points). A shootout is a coin flip (no strength effect, no home edge). CHECK (2026-27, 70 extra-time games, 42 overtime): log loss 0.6971 fitted vs 0.6931 flat, so it cannot confirm at that size (nothing to confirm or refute with 42 games). **Size of the fix on a moneyline:** about +1 point for a moderate favourite (0.5 goal/game stronger): overtime is about 15% of games and a tilt of 0.24 logit (6 points) applies inside it; a few tenths of a point for the home edge.

**Proposed (switched off, not built):** (a) set the tie multiplier from the multi-season rate (22.3%) or an average of the last three seasons instead of 2025-26 alone; (b) make `ot_home_win_prob` depend on strength in overtime (slope 0.48 per goal/game of strength, home edge +0.16 logit) and stay 0.5 for the shootout share (about a third of extra-time games). Both change the served ML, puck line and totals a little, so both are betting changes for a window. No test of (a) against results is possible beyond the season rates above.
