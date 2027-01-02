# NHL hockey package for the 01-05 window (three switches, all OFF)

Lane `nhl-live-period-state`. Betting change: **yes, when turned on** (it changes our served win chance and so which bets clear our bar). Nothing is loaded by this PR: all three switches default off and the served number is byte-identical with them off (`tests/test_nhl_package_switches.py`).

## What Amyn is asked to decide
A typed LOAD YES or NO for the package in the 01-05 window (2027-01-05 08:00Z-13:00Z), or for any of the three on their own. Each is a separate env key, so each can also be loaded alone.

## The three switches, in plain words
1. **Back-to-back terms** (`SYNDICATE_NHL_REST_B2B_TERMS`). A club that played yesterday scores about a third of a goal less against a rested opponent; the home club's tired version is worth -0.32 goals of margin, the away club's +0.33 to the home side. Taken from 5,720 games over five seasons. Who played yesterday is read from yesterday's predictions file, so a postponed game would be misread as played (rare). Travel, time zone, three-in-four and rest-day gap did not show a clear effect, so they are not in.
2. **Tie rate** (`SYNDICATE_NHL_TIE_RATE_MULTISEASON`). Our model sends 25.5% of 2026-27 games to extra time; five seasons say 22.3% (2025-26 alone was 24.9%, 2026-27 so far 21.1%). The switch moves the model's regulation-tie weight from 0.7539 to 0.47, which gives a model rate of 22.3%. It lowers totals by about 0.006 goals and moves win chance by 0.06 points on average.
3. **Overtime winner** (`SYNDICATE_NHL_OT_WINNER_STRENGTH`). Today extra time is a coin flip. In 853 real 3-on-3 overtimes the stronger side wins more often (slope +0.479 per goal of strength, home edge +0.162 logit); shootouts (about a third of extra time) are a coin flip. The switch uses the served goal margin as strength, with the shootout share held at 50%. About +1 point on a moderate favourite's moneyline.

## Combined test on the 459 games (2026-10-07..2026-12-13; 12-14 onward never read)
Method: rebuild each game's un-anchored goal rates from the saved row so the switches-off run reproduces the saved raw number (max miss 0.6 points), then run the producer's own `predict_game` with the switches off and on, same seed. Script `scripts/nhl_package_combined_test.py`. Coefficients were fit on 2021-22..2025-26 (overtime on <= 2025-26), so 2026-27 is out of sample. No pass mark was written for the combined test in advance; the pre-registered per-part results below still stand and are the honest ones.

- **Win chance, our raw number:** average +1.0 points toward the home side (home win chance 51.9% -> 52.9%; the close averages 53.2%, actual 50.8%). 120 of 459 games move 2 points or more, 263 move 1 point or more. Back-to-back alone: 73 games, all 2 points or more, none smaller. Overtime winner alone: 42 games at 2+. Tie rate alone: none.
- **Brier vs results (raw):** off 0.2313, all three 0.2288, close 0.2281. Change vs off -0.0025 [-0.0045, -0.0003]; vs the close +0.0007 [-0.0028, +0.0041] (cannot tell apart from the close). Each alone vs off: back-to-back -0.0008 [-0.0023, +0.0007] (cannot tell, as in Stage C), tie -0.0004 [-0.0006, -0.0002], overtime winner -0.0014 [-0.0024, -0.0004]. Back-to-back games only (94): -0.0059 [-0.0152, +0.0034].
- **Served number (35% blended to the book):** 131 of 459 games move 2+ points, mean +0.85. Brier vs results is NOT reported: the saved rows carry late odds, so anything blended with them looks better than the close by construction.
- **Totals:** the package moves the model's mean total by -0.007 goals (6.202 -> 6.195; actual 6.355, bias -0.15 [-0.36, +0.06] either way). Over/under log loss 0.6959 -> 0.6969 (no change). The package is a win-chance change, not a totals change.
- **Today (2027-01-01, 5 games):** 1 of 5 moves 2+ points: Minnesota at Pittsburgh, Pittsburgh on a back-to-back, served Pittsburgh win chance 39.5% -> 34.9%. The other four move under 1 point.

## Way back
Unset the env keys (they are read each build; an env change needs the fleet's drained restart, so say which keys in `deploys.md`), then the next build returns the saved number. Revert rule: read at 150 back-to-back games or 2027-03-01. Turn the back-to-back terms off if Brier on back-to-back games is not better than without; turn the tie rate and overtime winner off if overall Brier vs results is worse than off. Log each load with `betting_change.py add --kind yes`.

## Not in the package
Empty-net goals (test not done), top skaters out, backup goalies (wait for the goalie log, ~02-10).

## Which games each part was fitted on (added 2027-01-01, coordinator request)
None of the 459 test games (2026-10-07..2026-12-13, all 2026-27) was used to fit anything that sets a number in the package.
- Back-to-back terms: 5,720 games, 2021-22..2025-26 (Stage A-extended, `coefA5.json`), all earlier than 2026-10-07.
- Overtime winner (+0.162 intercept, +0.479 slope): the 853 real 3-on-3 overtimes in those same five seasons.
- Tie rate: the 22.3% target is the five-season extra-time rate, 2021-22..2025-26. The weight 0.47 was then chosen by matching the MODEL's tie rate on 120 model runs from November 2026 slates to that target. That step uses the model's own ties, not any game result, so no 2026-27 outcome went in.
- Not a fit: the 35% market blend and the 0.9398 scale are the existing production values.
A caveat that still stands: the 459 were looked at by me for the separate rest Stage B/C tests, and the package's three parts were chosen after those looks. The frozen constants did not change because of them.

## Pass mark for the whole package, written 2027-01-01 before the 12-14 holdout is read
Read once, Monday 2027-01-04 evening, on every graded game from 2026-12-14 on: **PASS if raw Brier with all three switches on is lower than with them off (point estimate) and the upper end of its 95% paired-bootstrap interval is below +0.001, and raw Brier with all on is no more than 0.003 worse than the close; otherwise NOT PASSED and the package is not offered as a load.** Raw (un-blended) numbers only, same method as `scripts/nhl_package_combined_test.py`. The result is reported whichever way it goes.

### Change to the pass mark, 2027-01-01 (coordinator's power check), final
Per-game SD of the paired Brier difference is about 0.023 (from the 459-game interval). With about 140 graded games by Monday the interval is about +-0.0038 wide on each side. If the package truly helps by 0.0025, the mark above passes about 44% of the time (about 27% if the true gain is 0.0015), which is too low to mean anything. **The mark is replaced by:** the package is STOPPED only on a clear sign of harm, meaning the lower end of the 95% paired-bootstrap interval for (all on minus off) raw Brier is above 0, or all-on is worse than the close by more than 0.006. Anything else goes to Amyn as it stands, with the five-season case, the 459-game result, the holdout number and its interval stated plainly, including that the holdout is too small to confirm a gain. Not changed again.

## Leak check on the numbers above (2027-01-01, coordinator/Evaluation question)
Every Brier in this note is the RAW model (`p_home_ml_raw`) from the last write of each date's `predictions_<date>.csv` (written about 05:50Z the next day, after the games) against the last pre-puck-drop no-vig Fanatics/DraftKings close. The 35% blended `p_home_ml` is NOT graded anywhere here: its odds can be in-play (Evaluation measured 0.2035 on 255 games against a 0.2255 close, too good to be real). Check of the raw number against first-write rows (`predictions_<date>.period_freeze.csv`, 12-08..12-13, 43 graded games): final vs first-write raw differ by 1.17 points on average (max 3.66), the difference has no link to the result (correlation -0.06), Brier first-write 0.2324 vs final 0.2332. No sign of outcome leakage in raw; the test is small. The holdout read uses raw from the same files and repeats this comparison on the new dates. Proper fix: `SYNDICATE_NHL_PREDICTIONS_HISTORY` on (fleet env change, Amyn's yes).

## CORRECTION: ratings leak (2027-01-01, `scripts/nhl_leak_ratings_check.py`)
`refresh_inseason_team_xg` rebuilds `team_xg_<season>.csv` and `team_xg_scoreadj_<season>.csv` from EVERY finished game up to the run time; no cutoff by slate date. A late rewrite of day D's predictions can therefore include day D's own game in both clubs' ratings. Whether the saved final files did is NOT verified. Worst case, rebuilt from cached play-by-play (ratings through D vs through D-1, saved lambdas rescaled by the projection ratio, raw sim re-run), 459 games: raw Brier off 0.2313 (leaky) vs 0.2343 (clean); package 0.2288 vs 0.2321; close 0.2281. Leak effect -0.0031 [-0.0038,-0.0023], correlation with result +0.35. Clean: package vs off -0.0023 [-0.0043,-0.0001] (holds); package vs close +0.0040 [+0.0006,+0.0073]; clean raw vs close +0.0063 [+0.0022,+0.0102]. So the package helps over off, but neither beats the close. Earlier statements above that raw is "clean" or that the package reaches the close are superseded by this section. The holdout read uses ratings through D-1.

### Registration change, 2027-01-01 18:40Z (before anything from 12-14 on is opened)
The holdout pass mark above is unchanged, but it is graded on raw numbers rebuilt with team ratings through the day BEFORE each game (`scripts/nhl_leak_ratings_check.py` method: cached play-by-play, saved lambdas rescaled by the clean/leaky projection ratio), not on the saved files as written. Guard added, default off: `SYNDICATE_NHL_XG_STRICT_CUTOFF` makes `refresh_inseason_team_xg` use only games dated before today's ET date. The evening file bets are made from is built before the games and is unaffected; the guard is for clean records.

## Why we like the underdog, and what the package does about it (2027-01-01, 459 games through 12-13; clean raw ratings, raw vs close)
- Gaps of 2.5 points or more: 276 of 459 games. 89% of them (247) are on the UNDERDOG side (we say 44.9%, market 38.9%, result 34.4%); the 29 on favorites: we 57.8%, market 53.9%, won 55.2%. Home-side picks 33%, away 67%.
- Regressing the gap (raw minus close, points) on the close: slope -30 points per 1.0 of close probability. Our raw number is too FLAT: the favorite is 3 points too low at a 60% close, the underdog 3 points too high at 40%. That, not any single input, produces most of the big gaps.
- Back-to-back explains the smaller part: gap +4.1 points when the home club is on one, -3.4 when the away club is. (Goalie and recent-form inputs are not stamped per game in the files I can read, so they are not separated here.)
- Package (all three on): mean gap -1.51 -> -0.49; games with a 2.5-point gap 276 -> 247; the big gaps shrink from 5.8 to 4.3 points on average and 219 of 276 shrink. It reduces the disagreement but leaves the underdog lean. A flatness fix (a stretch of the model's log-odds toward the market-implied spread) is the next candidate, not built.
