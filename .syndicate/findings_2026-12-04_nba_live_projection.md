# NBA live projection — findings (lane nba-live-projection, 2026-12-04)

User 2026-12-04 05:42Z: "Yes we need to get NBA live fixed so don't show green until we fix it ... Accurate projections
that create the lean to a side or over/under." Betting change: the code lands default-OFF; loading is a betting change.

## Data (read-only)
Fleet NBA live ledgers 11-17..12-02 (15 dates), priced full-game rows, one sampled state per game x market x line x 1/48
of regulation: 263,375 states, 117 games, all graded on ESPN finals (`states.py`, scripts and outputs in
`.syndicate/research/2026-12-04_nba_live_projection/`). Every row: sims_run = 100; prob_scale 1.57 (spreads, anchored)
and 2.16 (totals), applied to alt lines too.

## Three faults
1. **#780's k tempers ALT lines toward 50%.** Fair 0-20% band: totals_alt hit 4.1%, fair 10.2%, served 27.9%, unscaled
   sim 11.5%; LL served-fair +0.178, unscaled-fair +0.015. Same shape on spreads_alt and the 80-100% band. k was fitted
   on main lines (fair ~50%) where it does help (served beats unscaled there).
2. **Totals over-project remaining points**: model/actual remaining points 1.043 early, 1.048 mid, 1.075 late
   (line/actual 1.015-1.028). Model minus final total by date was +8..+20 before 11-23, -5..+5 after (#834 loaded 11-24).
3. **The sim mean carries little beyond the market before Q4**: slope of (final-line) on (sim mean-line) spreads
   -0.02 / -0.03 / 0.29 / 0.37, totals 0.02 / 0.09 / 0.26 / 0.15 (early/mid/late/close; bootstrap CIs in `an.txt`).
   Best probit blend weight on the model is 0.00-0.05 early and mid in every market.
Also: the sim's state lags the record by median 74 s (p90 200 s); 42% of main-spread rows are 4+ points behind the
scoreboard. Effect on LL is modest (+0.007 at lag 0 vs +0.02-0.03 lagged).

## Fix (default off): `syndicate/features/nba/live_projection.py`, switch `SYNDICATE_NBA_LIVE_PROJECTION=on`
market mean m = main line + sd(t)·Φ⁻¹(fair at main); μ = m + w(phase)·(sim mean − m); every line of the family, main and
alt, P = 1 − Φ((L − μ)/sd(t)). Tables fitted 11-17..11-26: w margin .05/.25/.20/.30, total 0/0/0/.20; sd by twelfth of
regulation. w = 0 cells are withheld `nba_projection_market_only` (no sim lean, no rail colour).

## Backtest, TEST 11-27..12-02 (LL minus fair; negative = better than the market; game bootstrap 95% CI)
| market | phase | served | projection | CI |
|---|---|---|---|---|
| spreads | early/mid/late/close | +.024/+.064/+.021/-.008 | -.002/+.013/-.020/-.084 | close [-.134,-.043] |
| spreads_alt | early/mid/late/close | +.111/+.105/+.063/+.053 | -.010/-.012/-.021/-.082 | mid [-.023,-.001] |
| totals | early/mid/late/close | -.014/-.032/-.023/-.026 | +.004/-.000/-.019/-.070 | (w=0 before close) |
| totals_alt | early/mid/late/close | +.109/+.105/+.099/+.073 | -.006/-.014/-.026/-.080 | late [-.035,-.016] |
Caveats: (a) LL vs the no-vig fair is not ROI vs the price; (b) w=0 already beats the alt fairs, i.e. part of the gain is
the alt ladder disagreeing with the main line, not the sim; (c) main totals: served (k=2.16) beats the projection
early-late — the projection withholds there instead of claiming a lean; (d) 6 test dates.

## Owed
Forward grade 12-04 onward with the frozen tables (`bt.py`'s scorer on new dates, no refit), per the rail owner's pass
test (served beats market per gap band) before NBA gets rail colour back. Load only in a betting-change window on
Amyn's LOAD YES.

## READING 2026-12-05 ~9:30 AM CST — the last 10% of regulation against EXECUTABLE prices (read-only, edge hunt)
Population: priced states at >= 90% of regulation, 11-17..12-02. Bet the projection's side where |projection - fair| >= 3 pp,
1 unit flat, at the best price across books from the fleet's own `nba_source/tracking/book_quotes/<date>.jsonl.gz`.
CIs are a game bootstrap (`close_px*.py`).
- **Loose rule** (each book's latest quote within 90 s before the state): ROI +25% [+18, +34], 7,018 bets, 101 games. This
  is NOT credible: it picks stale books after a score.
- **Strict rule** (quote <= 30 s old AND updated after the sim's state time): ROI +14.1% [+3.1, +28.1], 1,435 bets,
  95 games.
  - Test 11-27..12-02: +9.8% [+0.7, +21.7], 36 games. Train: +17.1% [-0.3, +38.0].
  - Main spreads: test +15.7% [-0.4, +30.9], train +18.3%.
  - Alt spreads: test +21.1% [+7.9, +36.3].
  - Totals: test +2.7%, CI spans 0.
  - Fair EV of the same bets is -6.6%: the market fair says they lose, but they won.
- **Not proven:**
  1. Whether a book accepts a bet at a logged late-game price; suspensions are invisible in the log.
  2. Bets per game are many and correlated (~15 per game).
  3. 36 test games.
- **Status:** a candidate, not an edge. Owed: a pre-registered forward grade on 12-04+ games using the same strict rule,
  after the Dec 7 AA grade. Nothing is coloured or loaded on this reading.

## PRE-REGISTRATION 2026-12-05 ~9:50 AM CST — forward grade of the last-10% NBA candidate (written before any 12-04+ game is read)
- **Grader:** `research/2026-12-04_nba_live_projection/close_px2.py` (git blob 6c132d0ad080), unchanged. Run it on states
  sampled by `states.py` for games 2026-12-04..2026-12-13 only; the train/test split is ignored.
- **Rule** (unchanged): frozen live_projection tables; prog >= 0.90; |projection - fair| >= 3 pp; best book price whose
  quote is <= 30 s old and updated after the sim's state time; 1 unit flat; game bootstrap of 1,000.
- **Read:** on or after 12-14. If fewer than 40 graded games, extend by whole days until there are 40.
- **PASS:** ALL-market ROI 95% CI lower bound > 0 AND point ROI > +3%. Spreads (main + alt pooled) are reported, not gated.
- **FAIL:** CI lower bound <= 0. Then the cell is dropped from rail-colour candidacy, with no re-slicing.
- **Betting change:** no (read-only). Any rail colour that follows is the live-rail owner's call, plus Amyn's yes.

## LEAD 2026-12-05 ~7:20 PM CST — NBA totals: does a pace fix give the sim a weight? (read-only, `tot_debias.py`)
Scaling the sim's REMAINING points by r, then refitting w per phase. Fit 11-17..11-26, test 11-27..12-02, main + alt totals.
- Best train fit: r 0.75-0.85 with w 0.1-0.2 in every phase. Test LL minus fair improves over the frozen table (r = 1):
  - early: -0.0133 vs -0.0049
  - mid: -0.0211 vs -0.0129
  - late: -0.0325 vs -0.0248
  - close: -0.0826 vs -0.0781
- r ran down to the grid edge, and r trades off against w. That pattern is consistent with the league-wide UNDER lean in
  this window (final minus line -1.3..-2.6 on main totals), not with the sim knowing something.
- **NOT built:** the gain is about 0.005-0.008 LL per row, and the confound would teach the projection a month's under
  lean. Revisit once December games give a second window. If r stays below 0.9 when the line's own bias is near 0, build
  it as a default-off r in `live_projection` (betting change).
