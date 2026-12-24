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

## Addendum 2026-12-24 (coordinator request, still before any fresh game is scored): probability vs the live book price is REQUIRED
Score 3 is now scored, offline, by `scripts/score_nba_live_anchor.py` on the same first-sighting rows the window grader dumps (`--dump-rows`):
anchored P(over at line L) = P_logged(over at L') with L' = banked + (L - banked) / r, linear interpolation along the tick's logged ladder of
(line, liveModelProbOver); rows whose L' falls outside the ladder are dropped from BOTH arms. r from that game's persisted inputs
(`live_anchor.compute_ratios`, player/stat; 1.0 where unavailable). Points, rebounds, assists only (the stats with r).
d = Brier(model) - Brier(books' de-vigged median) as in the window grader, per arm; CI by game bootstrap on d_anchored - d_today.
PASS 3 = CI of d_anchored - d_today entirely below 0 AND anchored d not above today's d in the <=30 s quote-age cell.
Whole rule: parts 1, 2 and 3 all pass -> candidate for the LOAD YES list. Any part fails or is unscored -> not listed.
Limit (stated now): the interpolation approximates re-drawing the remainder (ignores integer rounding), so a pass is evidence, and the load-time
measure is the live grader after the flag is on.
