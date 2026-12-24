# Pre-registered rule: NBA live read-time anchor (SYNDICATE_NBA_LIVE_PRED_ANCHOR), written 2026-12-24 before scoring -- area `nba-games`
Mechanism: per player and stat (points, rebounds, assists, threes) r = clip(pregame_prediction_i / engine_pregame_mean_i, 0.6, 1.6); the live
remainder draws are multiplied by r (rounded). r = 1.0 when engine mean < 1.0 (pts) / < 0.3 (others), engine minutes < 8, or the prediction is missing.
Points prediction = pred_pts * team_target / sum(pred_pts) (the engine's own team-total target). Engine pregame mean from 40 sims of the persisted inputs, cached per game
(worker only). Engine and team totals are untouched. Default OFF.
Is it a betting change? YES: it moves liveProjection and liveModelProbOver, which `live_projection_join` / the board read for edges and picks.
It goes on the 2027-01-05 LOAD YES list; it loads only with Amyn's LOAD YES.
Development: dates < 2026-12-04 (sanity of r only). Hyperparameters above are fixed now.
Test, once, on games 2026-12-24 onward, first-sighting rows (as scripts/nba_live_prop_grade.py), points/rebounds/assists, 95% bootstrap CI clustered by game,
offline from logged ticks with r computed from that day's persisted inputs:
 1. Error vs actual: mean |projection - final| for anchored minus today's. PASS = CI below 0.
 2. Against the book price at that moment: mean |projection - book median line| anchored minus today's. PASS = CI below 0 (gap to the books closes).
 3. Probability Brier vs books (shifted-remainder recompute) is NOT scored offline; needs the flag loaded -> "not yet".
Result is a pass for the display claim only if 1 and 2 pass; "not yet" for the betting claim until 3. Together with the starter fix, read 2027-01-03.
