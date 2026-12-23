# NCAAF Anytime TD model vs the book: PRE-REGISTRATION (written before any outcome is read)

Lane: ncaaf-props-owner, 2026-12-23. Read-only study. Holds PR 352 (default-off ATD on the board) until read.

## Question
Does `prop_model.anytime_td_probability(as_of_week=W)` beat the book's price on this season's stored NCAAF Anytime TD quotes?

## Population
- ATD rows (market "Anytime TD") in laptop `ncaaf_source/data/processed/oddsapi_player_props_2026_wkN.csv`, N = every week present, games with `game_time` before 2026-12-23T00:00Z.
- Game week = N from the file name (never inferred from the outcome file).
- Model: as-of week N (games in weeks < N only; prior-season fallback as shipped), MIN_PRIOR_GAMES 3 else the row is dropped from the model comparison (counted).
- Outcome: `anytime_td` > 0 for the same normalised name in week N of the player game-stats snapshot. Name matching 2+ rows in week N = ambiguous, dropped. No row in week N = void (primary; DNP or no stat line). Sensitivity: no row = loss.
- Unit: one (player, game). Price per unit: per-book implied prob averaged across books (probabilities, never medians of prices); best price = highest American price across books.
- Limitation, stated up front: the CSV holds ONE snapshot per week with no capture time, so some quotes may be post-kickoff. Not separable; any win here is read with that in mind.

## Removing the margin from a one-sided price
No opposing side exists, so the margin cannot be read off the quote. Rule: scale k = (mean outcome rate) / (mean consensus implied prob) fitted on the FIT weeks only (weeks <= median week); fair_market = min(0.99, k * consensus implied) on TEST weeks. This calibrates the market's average margin to outcomes, so it is the market at its most flattering; the raw implied is also reported. Fit and test never share a game.

## Metrics (TEST weeks), game-clustered bootstrap 95% CI, 2,000 reps
1. Brier: model, raw implied, scaled market, league base rate (fit rate). Primary = model minus scaled market, paired.
2. Flat 1u at best price on rows where model prob > raw consensus implied; ROI with voids refunded. By edge band (0-3, 3-6, 6+ pp) and price band (< +300, +300..+600, > +600).
3. Calibration of model by decile-ish bins (4 bins).

## Decision rule (fixed now)
- PR 352 is eligible for the 01-05 list only if Brier(model) - Brier(scaled market) has CI upper < 0 on TEST AND no-row-as-loss sensitivity keeps the sign.
- If the CI straddles 0: model is no better than the market; do not rank on it; per-cell (price band) results are leads only.
- If model is worse: recommend not loading; ATD stays unmodelled on the board.
- No market-wide drop is made from this study; per-cell results stand on their own.

## ADDENDUM A (written 2026-12-23 before any outcome was read): what the laptop lets me read
- The weekly `oddsapi_player_props_2026_wkN.csv` files and every book-quote shard before 2026-12-06 are permission-denied to the read-only user (only files written after the laptop move are readable). Readable ATD shards: `book_quotes/2026-12-16, 18, 19, 21.jsonl.gz` (pre-existing 12-02..12-12 denied). These carry `captured_at`, so quotes can be restricted to PRE-KICKOFF captures.
- So the interim population is the 9 bowl games 12-16..12-21 (Fresno St/South Alabama, UConn/FAU, Cincinnati/Alabama, Indiana/BYU, Iowa/Tennessee, Boise St/Texas, Texas Tech/Miami, App St/MTSU, W Michigan/Texas State). Underpowered by design: any CI straddling 0 reads "no verdict", not "no edge".
- Changes to the rules above: (1) quote = each book's LAST capture with captured_at < commence_time; (2) as-of week = 16 for all bowls (stats snapshot weeks 1..15); (3) outcomes come from ESPN game summaries (rushing + receiving TDs, plus returns where listed; passing TDs excluded), because the snapshot ends at week 15; a player on a roster in the summary with no TD = 0, a player absent from the summary = void; (4) fit/test split is by kickoff order (first 4 games fit k, last 5 test) because there are no weeks; the scaling rule is otherwise unchanged.
- The full-season version needs the pre-12-06 shards (`ncaaf_source/tracking/book_quotes/2026-10-01..2026-12-12*.jsonl.gz`) and the NCAAF reconcile parts, exported by fleet ops; the decision rule is the same.
