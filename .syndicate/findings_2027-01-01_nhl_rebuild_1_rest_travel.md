# NHL rebuild step 1: back-to-backs, rest and travel — pre-registered plan

Written 2027-01-01 ~18:20Z, before any result. Lane `nhl-live-period-state`. Coordinator 17:35Z: start with rest/travel and overtime, fit on 2025-26, check on 2026-27 through 12-13, 12-14 holdout stays closed, everything switched off, one result at a time.
Today: no rest, back-to-back or travel input anywhere in the NHL game-line features (code read 2027-01-01).

## Question
Does a rest / back-to-back / travel term add anything to our RAW model (no market anchoring: `p_home_ml_raw`), measured against real results and next to the market's own error, and does it still add anything once the closing line is known?

## Features (all known before puck drop, from the schedule)
home_b2b, away_b2b (played the previous calendar night); home_3in4, away_3in4 (third game in 4 nights); rest_diff (days since last game, away minus home, capped at 4); travel: great-circle miles from the previous game's arena to this arena for each club (0 for a club still at home) and time-zone hours crossed; first game of the season excluded. Arena coordinates and zones are a fixed 32-row table, frozen in the script.

## Data and windows
- Schedule, scores and who won (shootout included) for every regular-season game 2025-10-07..2026-12-13 from the league's public score feed; home/away from it. The 12-14 onward games are not pulled.
- FIT: 2025-26 (1,312 games). CHECK: 2026-27 2026-10-07..2026-12-13 (about 500 games). The fit never sees 2026-27.
- Model side: `p_home_ml_raw` from the fleet `predictions_<date>.csv` (last write of the day; the history file is default-off and short) for 2026-27 only. Closing line: the fleet quote log's last pre-puck-drop Fanatics/DraftKings h2h, no-vig. 2025-26 has no recorded closing line in hand, so the FIT stage cannot use the market.

## Stages and pass marks (frozen)
**Stage A, does rest matter at all (FIT 2025-26, no model, no market):** logistic home win on team strength (season-to-date goal difference per game shrunk n/(n+20) toward last season's final, home minus away) plus the rest features. Report each coefficient with a game-bootstrap CI95 and the implied points of win probability.
**Stage B, does our raw model miss it (CHECK 2026-27):** regress logit(raw) - logit(close) on rest_diff and the b2b terms. If the market prices rest and we do not, this gap correlates with rest.
**Stage C, does adding it help (CHECK 2026-27):** p_new = expit(logit(raw) + b . x) with b FROZEN from Stage A (never refit on 2026-27). d = Brier(p_new) - Brier(raw) on real results, and the same d against the close: Brier(p_new) - Brier(close).
**PASS (proposes a load, switched off):** Stage A has the rest-differential or b2b coefficient with CI95 excluding 0 AND Stage C has d vs raw < 0 with CI95 upper bound < 0. "Adds something once you know the line": additionally the gap Brier(p_new) - Brier(close) is closer to 0 than Brier(raw) - Brier(close) with a CI95 that excludes the old gap, else reported as "helps our number, not beyond the market".
**Power warning, stated before the run:** a 2-point b2b effect needs thousands of games to see in one season (1,312 games give about a 0.14 logit standard error on a feature present in about 15% of games). A "cannot tell" is the expected outcome; that is a result, not a failure of the test. Goal margin is reported as a second, more powerful outcome (mean goal difference vs rest state).
**Switched off, no bet effect:** nothing here changes a served number. A pass would be proposed as a default-off input to the game-line projection.

## Stage A result `[2027-01-01; FIT 2025-26 only, 2026-27 not read]`
Scripts `scripts/nhl_rest_travel_features.py`, `scripts/nhl_rest_travel_stage_a.py`. Deviation from the plan, stated: strength is season-to-date goal difference per game shrunk n/(n+20) toward 0 (not toward last season's final: 2024-25 games are not in hand), and a game needs both clubs at >= 10 games played, so 1,145 of 1,312 games are used. Home win rate 52.05%. Prevalence: home b2b 12.7%, away b2b 20.8%, home 3-in-4 20.9%, away 23.8%.

| term | logit | CI95 | goal margin | CI95 |
|---|---|---|---|---|
| strength diff (per goal/game) | +0.486 | 0.246 .. 0.740 | +0.878 | 0.563 .. 1.189 |
| home back-to-back | +0.232 | -0.227 .. 0.712 | +0.046 | -0.534 .. 0.640 |
| away back-to-back | +0.091 | -0.329 .. 0.512 | +0.165 | -0.374 .. 0.704 |
| home 3-in-4 | +0.033 | -0.288 .. 0.348 | +0.009 | -0.394 .. 0.386 |
| away 3-in-4 | +0.077 | -0.257 .. 0.419 | +0.101 | -0.335 .. 0.582 |
| rest diff (away rested more, days) | -0.142 | -0.333 .. +0.054 | -0.070 | -0.309 .. +0.173 |
| travel diff (1000 mi) | +0.084 | -0.208 .. 0.384 | +0.097 | -0.262 .. 0.467 |
| time-zone diff | -0.106 | -0.336 .. 0.123 | -0.053 | -0.343 .. +0.203 |

**Stage A does not pass**: no rest, back-to-back or travel term has a CI95 excluding 0, and both back-to-back terms have the WRONG sign (a tired home or away club does no worse). Only the rest-difference sign is the expected one. The CIs are wide (about +-0.45 logit, +-11 points of win probability on a back-to-back term): **a season of games cannot see a 2-3 point effect, so this is "cannot tell", not "no effect"**. Stages B and C were NOT run: the plan freezes Stage A's coefficients into Stage C, and a set of noise coefficients would only add noise to our number. Nothing was changed or proposed. What would decide it: 3-4 more seasons of schedule (the public feed allows pulling 2021-22..2024-25 for Stage A in minutes; strength from each season's own start), which is the cheap next step if it is wanted.

## Stage A-extended (pre-registered before running, 2027-01-01): more seasons for power
Same specification, frozen as above, fit on regular seasons 2021-22 through 2025-26 (each season's strength restarts at 0 with the same n/(n+20) shrink and >= 10 games; the league feed's `gameType == 2`; 2020-21 skipped). Pass mark unchanged: a rest-difference or back-to-back coefficient with CI95 excluding 0 AND the expected sign (a tired club does worse). Anything else = "cannot tell / no detectable effect at this size". 2026-27 stays unread until a PASS, then Stages B and C run as written.
