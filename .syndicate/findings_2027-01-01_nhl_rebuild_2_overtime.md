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
