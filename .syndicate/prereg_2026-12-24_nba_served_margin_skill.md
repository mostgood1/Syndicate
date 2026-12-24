# Pre-registered rule: where the served NBA margin's 0.19 blend weight comes from, and whether it is real -- written 2026-12-24 before the decomposition is run
Observed (not yet decomposed): over 508 games 10-03..12-23 the served smart-sim margin earns a blend weight of 0.187 [-0.022, +0.385] beyond the pregame consensus line.
Candidates for what carries it, per game, from smart_sim_<date>_<H>_<A>.json: (a) late line move = consensus line (game_odds) minus the line the sim anchored to
(`market_anchor.market_spread`; the sim's market_line_as_of tells how old it was), (b) injuries_out (home - away), (c) b2b (home - away), (d) the raw model margin minus the line
(`model_margin_raw`; small weight 1-margin_w), (e) any remainder of served - line.
FIT: October + November (games 10-03..11-30). OLS of (actual margin - consensus line) on the candidates; keep a candidate only if its 95% bootstrap CI (by game) excludes 0.
CHECK: December 12-01..12-23, coefficients FROZEN from the fit, no refit. PASS = mean |actual - (line + fitted adjustment)| minus mean |actual - line| has a 95% CI by game entirely below 0.
And the same for the Brier of home win via logistic(margin/6.5) with the adjusted margin vs the consensus moneyline. Both must pass to call it skill; one only = "suggestive".
If (a) alone carries it, it is a TIMING artifact (the sim's line was stale versus the consensus), not model skill, and the result says so.
Games from 12-24 on are NOT used (left for the 01-03 test).
