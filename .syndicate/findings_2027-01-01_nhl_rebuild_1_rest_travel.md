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
