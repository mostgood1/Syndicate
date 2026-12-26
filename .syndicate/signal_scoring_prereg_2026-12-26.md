# Registered test: does the signal score rank bets by hit rate, and does the top tier pay? (written 2026-12-26 before any score is computed; NOT RUN until the coordinator replies on the design)

Two results, kept apart. Nothing below is changed after a number is seen; amendments are dated and committed before the result they touch.

**Population and split.** Pregame Suggested picks first seen from 2026-10-14 (graded from `suggested_set_state.json`), then the same for each of the four models as data allows. Fit on picks whose game started BEFORE 2026-12-01; test on games from 2026-12-01 on; no refit on the test side. Start with the model and sport with the most graded history (NBA pregame props, count printed first); the other cells follow.

**Signals tried.** Only signals with a recorded as-of value for the pick: sim and skill fields, scouting notes where stamped, availability flags, live state where recorded. Price, consensus gap, book, fee and time to start are excluded from points (Amyn's rule). Every signal x cell x model combination tried is counted in `tries.json` and Holm-adjusted; the number goes in the write-up.

**Result 1: does the score rank by hit rate?** On the test games: calibration slope and intercept of P(right); log loss of P(right) against the prior (fair probability, used as prior only); hit rate of top vs bottom tercile by P(right), difference with a game-clustered 95% interval. PASS = log loss improvement lower bound > 0 AND top-tercile hit rate above bottom-tercile with the interval above 0, in at least half of the cells that have >= 150 test picks.

**Result 2: does the top tier pay?** Place-tier picks (>= 3 families, mix record rule) at the DraftKings/Fanatics price the pick would have been taken at, net of fee: ROI and game-clustered 95% interval, n picks, n games. PASS = ROI lower bound > 0 with >= 100 picks on >= 30 games. If fewer picks reach the tier, the result is UNREADABLE and says so (not a pass).

**What counts as nothing.** If neither passes, the write-up says "no signal improves the chance beyond the market prior at these sample sizes" and the funnel ships as a labelled shadow with Place This Bet empty.

**Read:** after the coordinator's reply; run at low priority after 09:00Z.

## Amendment A1 (2026-12-26 ~04:40Z, committed BEFORE the script is run on the test side; no outcome from this data has been read)

Coordinator replied "go ahead with the registered test on NBA pregame props" (relay 04:08Z; light, under 1.2 GB).
- **Population:** the local quote ledger `~/ledgers/nba_q/q_<date>.jsonl.gz` (11-06..12-23), NBA player props, two-sided over/under markets (points, rebounds, assists, threes, PR, PA, RA, PRA). One line = (event, market, player, line). Quote = last capture 10 to 360 minutes before tip, per book. Fair = median over books of the proportional de-vig, needing >= 2 two-sided books. Outcomes from `~/espn_nba_box` (pushes void). Needs >= 8 prior games for the player.
- **Split:** fit on slate dates before 2026-12-01, test from 2026-12-01, no refit. Fewer than 500 fit or test lines = UNREADABLE.
- **Signals (as-of, from earlier box scores only):** form (last-10 mean vs line, last-5 vs last-10, season vs line), minutes (last-5 vs last-10 minutes), situation (back-to-back, rest days, home), role (starter share). The line number is the question asked, not a price; no price, book or time-to-start enters the signals-only score.
- **Three predictors, reported side by side:** market only (the fair); signals only (ridge logistic, lambda 10, no price input); market + signals (same ridge with the market's logit as a fixed offset). "Likely to be right" for a bet is the predicted probability of its side.
- **Result 1 metrics (test only):** log loss of each; gain of market+signals over market with a game-clustered 95% interval (1,000 bootstrap draws); top-tercile minus bottom-tercile hit rate by confidence for each predictor, clustered; per market group (points, rebounds, assists, threes, combos) where >= 150 test lines, Holm over the 5 groups. Tries counted: 3 predictors x 5 groups x 1 tier rule.
- **Result 1 PASS:** market+signals log-loss gain lower bound > 0 AND top-tercile hit rate above bottom with the interval above 0 (for the market+signals predictor). "Signals only beats market" is reported separately as its own question.
- **Result 2 (changed from the earlier text, because the mix record cannot be learned on a few weeks):** Place tier = the pick's side has market+signals chance at least 0.02 above the market's AND at least 3 of the 4 families (form, minutes, situation, role) push toward the side AND the honest edge (PR 413 shift A=-0.0319, B=0.0418) at the best of the DraftKings and Fanatics quotes in the ledger is >= 0. The "mix has a graded winning record" condition is DROPPED for this run and said so. Report picks, games, ROI per unit at that price, game-clustered 95% interval. PASS = lower bound > 0 with >= 100 picks on >= 30 games; fewer = UNREADABLE.
- Script: `scripts/signal_score_test_nba_props.py` (committed with this amendment).
