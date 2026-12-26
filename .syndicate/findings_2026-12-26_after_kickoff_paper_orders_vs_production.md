# After-kickoff paper orders (tier A/B/C, since 10-03) vs what production uses (2026-12-26, Grading)

Input: the betting-accounts key file (25,594 de-duplicated orders after kickoff; A 14,949 / B 3,814 / C 6,831). Read-only; nothing refit or published.
`execution_ledger.archived_orders` keeps the last copy per order identity, so the fitters de-duplicate the event log already (checked in code).

1. **Production's fitted probabilities.** The only order-fitted profile on the fleet is `data/calibration/staked_probability_profile.json` (fitted 2026-10-22 21:45Z on the ledger): ONE cell, `ncaaf|spreads|full|regular`, beta 0 = market only.
   Re-running the registered fit on the archive's paper portfolio-book rows up to that time: with tier A, 890 rows, held-out Brier 0.2500 vs raw model 0.2683; without tier A, 785 rows, 0.2514 vs 0.2744. beta 0 / market-only in both. **No fitted probability moves; no stake changes.**
   (My row counts differ from the profile's 759: live rows sit in Redis and the fleet fitter keys on phase; the verdict is the same either way. Without the portfolio-book filter all three ncaaf cells read market-only with and without tier A.)
   `mlb_source/calibration/probability_calibration.json` is fitted on a 07-16..08-21 backfill, not on orders: unaffected. No other sport has a fitted profile.
2. **Suggested picks** are priced from the board's fee-net EV, not from orders: unaffected.
3. **Cell colours** (my 01-05 grades, strict live cells) read the live-gameline ledger, the quote log and ESPN finals: unaffected.
4. **Where tier A does flow into a money path (open, not measured):** `live_cell_gate` re-arms a tripped live cell on its PAPER TWIN, and `live_cell_scorecard` puts a paper row submitted at or after `commence_time` into the `in_game` phase, so tier A rows are in_game paper-twin evidence.
   Only matters if `SYNDICATE_LIVE_CELL_GATE=on` and a cell is tripped. Neither the env nor the gate state (Redis) is readable from my side: execution/fleet owner to read both.
   `min_ev_tuner` is in shadow mode (0 moves), so it changes no money; its proposals should still be rerun without tier A before it is ever set to apply.
5. Scripts: `scripts/evaluation_feeds/profit_tests/tierA_staked_refit.py`, `after_kickoff_orders.py`.
