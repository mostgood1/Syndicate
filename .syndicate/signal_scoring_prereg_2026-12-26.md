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

## Amendment A2 (2026-12-26 ~04:35Z): NBA LIVE props and live game lines. Committed BEFORE the full run; only a one-day row-count debug run (no outcomes read) was done.
Coordinator relay 04:16Z: "go: build the live NBA join and its registered test on the 283 games, props and game lines reported separately." Script `scripts/signal_score_test_nba_live.py`.
- **Join:** quote ledger `~/ledgers/nba_q` (11-06..12-23) -> ESPN play-by-play `~/ledgers/nba_espn` (wall-clock per play) via the box score game id (date + both teams); final stats from `~/espn_nba_box`. A game needs >= 200 plays.
- **Decision points:** 7 per game, at 6, 12, 18, 24, 30, 36 and 42 elapsed game minutes. T_dec = wall time of the first play at or after the checkpoint. State must be within 4 minutes of the checkpoint.
- **Leak guards:** signals use ONLY plays with wall time <= T_dec - 60 s (our feed delay allowance; the swings thread is measuring the real one, a re-run with its number is owed). The market prior uses quotes captured <= T_dec and no more than 120 s old, needing >= 2 two-sided books. The money result prices at the FIRST DraftKings, Fanatics or FanDuel quote AFTER T_dec (within 150 s) on the same market, player and line; none = no bet. One line per market and player per checkpoint: the main one (fair nearest 0.5). One bet per game x player x market (the earliest qualifying checkpoint).
- **Held out:** fit on slate dates before 2026-12-01, test from 2026-12-01, no refit. Fewer than 1,000 fit or test rows = UNREADABLE for that population.
- **Props signals (price-free):** projected final (stat so far + pregame per-minute rate x remaining expected minutes, from the player's last-10 box scores) minus the line; fouls so far; blowout risk (|margin| / (minutes left + 6)); hot/cold (points so far vs expected); on the floor now; minutes played / expected minutes; game pace vs 4.6 points per minute. "Who is off the floor" = the on-floor flag from substitution plays (starters from the box score). **Not available and NOT included:** touches (no tracking data), a separate rotation-change signal (only the on-floor flag), sharp line moves (they are a price signal and, under Amyn's rule, belong only to the second score; a variant with them is a later, separate try).
- **Game-line signals:** totals: scoring pace vs the live line, fouls, blowout, 3-point shooting luck (3PM - 0.36 x 3PA, both teams), time left; spreads/moneyline: margin vs line scaled by time left, foul difference, blowout, 3-point luck difference, time left. Home side is the positive side for spreads and moneyline, over for totals.
- **Predictors, Result 1 and Result 2:** exactly as A1 (market only; signals only; market + signals; tercile hit rate; game-clustered intervals, cluster = game; tier = chance >= market + 0.02 AND >= 3 of the families (props: state, fouls, script, shooting) agree AND honest edge >= 0 at the next DK/Fanatics/FanDuel quote). PASS rules as A1. Each population (props, game lines) reported separately. Earlier tests found foul trouble priced in and blowouts thin: they are included for the chance score and NOT counted as new edge finds.
- **Counted tries:** 2 populations x 3 predictors x 1 tier rule x 7 checkpoints reported (checkpoint cuts are descriptive); this is the second family of tries on this question after A1 (NBA pregame props); the pregame version with sims, minutes projection, teammates out and injury status is a third, still unrun.

## Amendment A3 (2026-12-26 ~04:40Z): NBA PREGAME props, second version with what was SAVED before tip. Counts as a second try on pregame props (A1 is the first). Registered before the injury and sim data are joined to any outcome.
Coordinator relay 04:16Z asked for sims' projections, minutes projection, teammates out, injury status and matchup, using only values saved before tip and dropping any that were not.
- **Saved before tip, used:** (a) the sim's probability for the side (`mp`, `opportunity_population`, the last pregame sighting at least 10 minutes before tip, as a log-odds gap to the market: `sim_gap = logit(mp_over) - logit(fair_over)`); the sim's skill status (`ss`, `vc`) is carried as a flag; (b) own injury status at tip from the collector's event log (`data/news/nba/injuries/<date>.jsonl`, `captured_at` <= tip - 10 min; Questionable/Day-To-Day/Doubtful = flag; Out = excluded); (c) teammates out at tip: the sum of the teammates' last-10 average minutes for those whose status is Out, divided by 48; (d) matchup from box scores before the date: opponent last-10 points allowed vs league mean, and the game's pace (both teams' last-10 total points) vs league mean.
- **Dropped, not saved before tip:** the minutes projection (the scouting notes compute it at page-read time; no artifact with a timestamp exists; the as-of signal tables `nba_source/signals/2026-27` hold only minutes trend and rest, which the first test already used). Said plainly: the minutes projection is NOT in this version.
- **Population and split:** exactly A1's lines (11-06..12-23 quote ledger, last quote 10-360 min before tip, >= 2 two-sided books), restricted to lines with a sim probability; fit before 12-01, test from 12-01. Coverage of the sim on the A1 lines is reported. A1's predictors are re-scored on the SAME restricted lines for a fair comparison.
- **Predictors:** market only; signals only (A1 box-score signals + the new ones, no price); market + A1 signals; market + A1 signals + the new ones. Ridge lambda 10, market logit as the offset. Metrics, intervals, tier rule and pass rules exactly as A1. Tries counted: 4 predictors x 5 market groups; this is try 2 on pregame props.
- Script: `scripts/signal_score_test_nba_pregame_v2.py`.

## Amendment A3.1 (2026-12-26 ~04:50Z; BEFORE A3 is run; the pregame v2 script has not been executed on any line)
Coordinator relay 04:28Z: the missing-data thread's dated tables (`~/funnel_tables`, builders in PR 485) are available; "use the injury table in the pregame version if it hasn't run yet". It has not run, so this is part of A3, not a new try.
- **Added input, saved before tip:** referee crew (`nba_pregame_info_2026_27.csv`, columns `ref_*` captured before tip) with each referee's past tendencies from `nba_referee_games_2023_24_to_now.csv.gz` as of the game date (games before that date only; >= 10 prior games per referee; crew mean of total free-throw attempts and total points, minus the league mean, /10). Two new features: `ref_fta`, `ref_pts`, in a new family `officials`. Games without a crew are dropped and the coverage is reported.
- **Injury cross-check, not a feature:** my minute-weighted teammates-out and own-status values come from the collector's event log (`news/nba/injuries`). The coordinator's table gives the team-level out/doubtful counts at tip. I report how often the two agree on the out count per team-game on the test dates; I do NOT swap the source after seeing results. If they disagree on more than 20% of team-games, the write-up says the injury input is unreliable.
- **Not used:** the table's closing total and spread. They are the market's own numbers (price) and so cannot earn points in the price-free score; the market's chance already contains them.

## A4 (registered 2026-12-26, before any minutes file is read): do projected minutes add to the market for NBA pregame props?
Source of the idea: the missing-data thread found `cards_sim_detail` files for 77 dates (10-03..12-25); 75 were last written before 12:00Z on game day (exclude 11-10 and 11-30). The stamp is the last write, so nothing later can be in the file. Each holds `min_mean` for about 120 players.

**Inputs.** Only `min_mean` per player-date, from files whose last write is before 12:00Z on game day. One derived feature, fixed now: `dmin = min_mean - mean(player's minutes in his last 10 games before the date, from the box scores)`, and the same divided by that mean (`rmin`). Players with fewer than 5 prior games are dropped. Nothing else is added or tuned. The A1/A3 market-logit offset and first-test signals stay as in A3.

**Population and split.** Same NBA pregame prop lines as A3, restricted to the 75 dates. Fit before 2026-12-01, test from 2026-12-01 (unchanged). Prices are used only as the market offset, never as points.

**Models, all ridge logistic with the A3 penalty (not tuned):** market only; market + first-test signals (A3); that plus `dmin`, `rmin`.

**Measure.** Log-loss gain of the third model over the second on test games, game-clustered bootstrap, 2,000 draws. Same table of tercile hit-rate gap. Tier ROI is only read if at least 300 picks on 75 games, else UNREADABLE.

**Guard against a lucky pass (this is the fourth try on the same games).**
1. One feature pair, fixed before reading the data; no variants.
2. Raised bar: the lower bound of a 98.75% interval (5% split across the four tries, A1, A2, A3, A4) must be above 0, not 95%.
3. Placebo: repeat the test 200 times with `min_mean` shuffled among players within the same date. The real gain must beat the 95th percentile of the placebo gains.
4. Result is split into fit-half and test-half dates and the gain must have the same sign in each half of the test period (first and second half by date).
5. Coefficient must have the expected sign (more projected minutes than recently played raises the over chance for counting stats, lowers the under).
6. A pass is only a CANDIDATE. It gets frozen (model file plus rule, as for the live-props tier) and registered as a forward test on games after 12-26. It is not used for any stage until the forward test passes.
7. A fail is reported as final for this feature; no second variant on these games.

Betting change: no (analysis only).
